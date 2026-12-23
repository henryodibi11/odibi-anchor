"""Focused tests for deterministic CLI transport behavior."""
import builtins
import io
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from odibi_anchor import cli
from odibi_anchor._recovery import attach_recovery, dispatcher_operation


def _transport_args(transport):
    if transport != 'mcp':
        return [sys.executable, '-m', 'odibi_anchor.cli', transport]
    pytest.importorskip('mcp')
    return [sys.executable, '-c', '''
import json, sys
from odibi_anchor.mcp_server import anchor_execute
for line in sys.stdin:
    request = json.loads(line)
    print(anchor_execute(request.pop('action'), request, response_version=2, response_detail='full'))
''']


@pytest.mark.parametrize('transport', ['exec', 'batch', 'shell', 'mcp'])
def test_cli_project_binding_beats_remembered_project(tmp_path, transport):
    from odibi_anchor._dispatcher._project import project_action

    home = tmp_path / 'home'
    home.mkdir()
    for name in ('alpha', 'beta'):
        (tmp_path / name).mkdir()
        project_action(home, 'create', name=name, target=tmp_path / name, output_format='dict')
    env = {k: v for k, v in os.environ.items() if not k.startswith('ANCHOR_')}
    env.update(ANCHOR_HOME=str(home), ANCHOR_PROJECT_ID='alpha',
               ANCHOR_PROJECT_ROOT=str(tmp_path / 'alpha'),
               PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    beta = home / 'workspace' / 'projects' / 'beta'
    before = {p: p.read_bytes() for p in beta.rglob('*') if p.is_file()}
    env.update(ANCHOR_TRUST_DOMAIN='personal', ANCHOR_ROLE='owner')
    calls = [{'action': 'orient'}]
    args = _transport_args(transport)
    if transport == 'exec':
        args.append('orient')
    else:
        calls.extend([
            {'action': 'new_session', 'kwargs': {'name': 'routing', 'inline': True}},
            {'action': 'task', 'args': ['Plan change'], 'kwargs': {'goal': 'Record decision', 'mode': 'planning',
             'in_scope': ['One project-local work item'],
             'risk': 'low', 'rigor': 'direct', 'trust_domain': 'personal', 'acceptance_criteria': ['Record saved']}},
            {'action': 'work_item', 'args': ['create'], 'kwargs': {'title': 'Right project', 'outcome': 'Routed'}},
            {'action': 'work_item', 'args': ['approve'], 'kwargs': {'approver': 'owner'}},
        ])
    result = subprocess.run(args, input='' if transport == 'exec' else ''.join(json.dumps(c)+'\n' for c in calls),
                            cwd=tmp_path / 'alpha', env=env, capture_output=True, text=True,
                            encoding='utf-8', timeout=60)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(rows) == len(calls), result.stderr[-600:]
    if transport == 'exec':
        assert result.returncode == 0
    else:
        assert all(r['ok'] for r in rows[:-1]), [r.get('error', {}).get('message') for r in rows]
        assert rows[-1]['error']['error_code'] == 'role_required'
        assert rows[-1]['error']['context']['required_role'] == 'owner'
        assert rows[-2]['result']['qualified_work_item_id'].startswith('alpha:WI-')
        assert len(list((beta.parent / 'alpha' / 'work_items').glob('WI-*.md'))) == 1
    assert before == {p: p.read_bytes() for p in beta.rglob('*') if p.is_file()}
    state = rows[0]['result']['envelope']['state']
    assert state['project'] == 'alpha'
    assert Path(state['target']) == tmp_path / 'alpha'
    assert (home / 'workspace' / '.active_project').read_text().strip() == 'beta'


@pytest.mark.parametrize('transport', ['batch', 'mcp'])
def test_plain_client_rechecks_an_independent_owner_decision(tmp_path, monkeypatch, transport):
    from odibi_anchor._dispatcher._project import project_action
    from odibi_anchor.owner_approval import request_owner_approval
    from tests._dispatcher.test_work_item_planning import call, review

    home, target = tmp_path / 'home', tmp_path / 'alpha'
    home.mkdir()
    target.mkdir()
    project_action(home, 'create', name='alpha', target=target, output_format='dict')
    root = home / 'workspace' / 'projects' / 'alpha'
    item = call(root, 'create', title='Verify counts', outcome='Counts agree')['work_item_id']
    review(root, item, 'problem')
    store = str(tmp_path / 'decisions.sqlite3')
    monkeypatch.setenv('ANCHOR_HUMAN_INPUT_STATE_PATH', store)
    env = {k: v for k, v in os.environ.items() if not k.startswith(('ANCHOR_', 'CW_SLACK_'))}
    env.update(ANCHOR_HOME=str(home), ANCHOR_PROJECT_ID='alpha', ANCHOR_PROJECT_ROOT=str(target),
               ANCHOR_TRUST_DOMAIN='personal', ANCHOR_HUMAN_INPUT_STATE_PATH=store,
               PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    args = _transport_args(transport)

    def ask(**extra):
        calls = [{'action': 'orient'}, {'action': 'new_session', 'kwargs': {'name': 'plan', 'inline': True}},
                 {'action': 'task', 'args': ['Check plan'], 'kwargs': {
                     'goal': 'Review counts', 'mode': 'planning', 'risk': 'low', 'rigor': 'direct',
                     'trust_domain': 'personal', 'in_scope': ['One work item'], 'acceptance_criteria': ['Decision saved']}},
                 {'action': 'work_item', 'args': ['request_plan_approval'], 'kwargs': {
                     'work_items': [item], 'rigor': 'direct', 'readiness_version': 1,
                     'provider': 'chat_in_session', **extra}}]
        result = subprocess.run(args, input=''.join(json.dumps(c)+'\n' for c in calls), cwd=target,
                                env=env, capture_output=True, text=True, encoding='utf-8', timeout=60)
        rows = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(rows) == len(calls) and all(r['ok'] for r in rows[:-1]), [r.get('error') for r in rows]
        return rows[-1]

    first = ask()['result']
    assert first['status'] == 'approval_required' and not first['write_performed']
    assert [op['purpose'] for op in first['next_operations']] == ['check_again']
    assert 'in_session_approval' not in first['next_operations'][0]['operation']
    reply = first['owner_approval']['approval_response']
    assert ask(in_session_approval=reply)['error']['error_code'] == 'role_required'
    assert not call(root, 'show', item)['record']['plan_approvals']
    # The trusted host, never the CLI/MCP client, records the independently observed reply.
    decision = request_owner_approval(operation='work_item.plan_approval', subject=first['subject'],
                                      prompt='Approve these counts', provider='chat_in_session', in_session_approval=reply)
    assert ask()['result']['status'] == 'approved'
    saved, = call(root, 'show', item)['record']['plan_approvals']
    assert saved['authority_ref'] == decision['authority_ref'] and saved['assurance'] == decision['assurance']


def test_direct_route_never_combines_targets_or_accepts_foreign_write(tmp_path, monkeypatch):
    from odibi_anchor._dispatcher._project import project_action
    from odibi_anchor.bootstrap import init

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("ANCHOR_HOME", str(home))
    monkeypatch.setenv("ANCHOR_MEMORY_DB", str(home / "test.db"))
    for name in ("alpha", "beta"):
        (tmp_path / name).mkdir()
        project_action(home, "create", name=name, target=tmp_path / name, output_format="dict")
    anchor, _, _ = init(root=str(tmp_path / "alpha"), output_format="dict")
    assert anchor("orient")["envelope"]["state"]["project"] == "alpha"
    with pytest.raises(RuntimeError, match="write conflicts with bound project"):
        anchor("work_item", "create", project_id="beta", title="wrong project")
    monkeypatch.setenv("ANCHOR_PROJECT_ID", "alpha")
    with pytest.raises(ValueError, match="target"):
        init(root=str(tmp_path / "beta"))
    assert not list((home / "workspace" / "projects").glob("*/work_items/*.md"))


def test_request_maps_json_to_core_dict_and_classifies_errors():
    calls = []

    def dispatch(action, *args, **kwargs):
        calls.append((action, args, kwargs))
        return {"text": "héllo"}

    response, code = cli._request(
        {"action": "help", "kwargs": {"output_format": "json"}}, dispatch, shared=False
    )
    assert code == 0
    assert calls == [("help", (), {"output_format": "dict"})]
    assert response["metadata"]["process_state_shared"] is False
    _, code = cli._request({"action": "missing"}, lambda *_a, **_k: (_ for _ in ()).throw(
        ValueError("Unknown anchor() action: 'missing'.")
    ), shared=True)
    assert code == cli.EXIT_ACTION
    _, code = cli._request({"action": "x"}, lambda *_a, **_k: (_ for _ in ()).throw(
        RuntimeError("BLOCKED: policy denied")
    ), shared=True)
    assert code == cli.EXIT_POLICY
    _, code = cli._request(
        {"action": "x"},
        lambda *_a, **_k: (_ for _ in ()).throw(ValueError("policy BLOCKED: but not runtime")),
        shared=True,
    )
    assert code == cli.EXIT_ACTION


def test_cli_preserves_structured_recovery_metadata():
    def dispatch(*_args, **_kwargs):
        raise attach_recovery(
            ValueError("candidate cannot be withdrawn"),
            error_code="memory_candidate_not_promoted",
            context={"memory_id": "memory-1", "status": "candidate"},
            next_operations=[
                dispatcher_operation(
                    "reject", "memory-1", reason="reject the candidate",
                ),
            ],
        )

    response, code = cli._request({"action": "memory"}, dispatch, shared=False)

    assert code == cli.EXIT_ACTION
    assert response["error"]["error_code"] == "memory_candidate_not_promoted"
    assert response["error"]["next_operation"]["copy_ready"] == (
        "anchor('reject', 'memory-1')"
    )


def test_batch_boots_once_preserves_dispatcher_and_emits_json_lines(monkeypatch, capsys):
    boots = []
    state = []

    def dispatch(action, *args, **kwargs):
        state.append(action)
        return list(state)

    monkeypatch.setattr(cli, "_boot", lambda root: boots.append(root) or dispatch)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO('{"action":"a"}\n{"action":"b"}\n'))
    assert cli.main(["batch"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert boots == [None]
    assert [line["result"] for line in lines] == [["a"], ["a", "b"]]
    assert all(line["metadata"]["process_state_shared"] for line in lines)


def test_exec_warning_json_stdout_input_and_bootstrap_codes(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_boot", lambda root: (lambda action, *args, **kwargs: "ok"))
    assert cli.main(["exec", "help"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["ok"] is True
    assert "do not share session state" in captured.err
    assert cli.main(["exec", "help", "[]"]) == cli.EXIT_INPUT
    monkeypatch.setattr(cli, "_boot", lambda root: (_ for _ in ()).throw(RuntimeError("token=abc")))
    assert cli.main(["help"]) == cli.EXIT_BOOTSTRAP
    assert "abc" not in capsys.readouterr().out


def test_parser_help_documents_discovery_and_state(capsys):
    try:
        cli._parser().parse_args(["exec", "--help"])
    except SystemExit as exc:
        assert exc.code == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "do not share session state" in captured.err
    assert "PowerShell" in captured.err and "--request-file -" in captured.err


@pytest.mark.parametrize("stdin", [True, False])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_exec_request_file(monkeypatch, tmp_path, capsys, stdin, encoding):
    path = tmp_path / "my request.json"
    data = '{"args":["caf\u00e9"],"kwargs":{"count":2}}'.encode(encoding)
    if stdin:
        monkeypatch.setattr(cli.sys, "stdin", io.BytesIO(data))
    else:
        path.write_bytes(data)
    monkeypatch.setattr(cli, "_boot", lambda root: lambda action, *args, **kwargs: [action, args, kwargs])
    assert cli.main(["exec", "x", "--request-file", "-" if stdin else str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == ["x", ["caf\u00e9"], {"count": 2, "output_format": "dict"}]


@pytest.mark.parametrize("data,inline", [
    (None, []), (b"{}", ["{}"]), (b"\xff", []), (b"[]", []), (b'{"action":"x"}', []),
    (b'{"a":1,"a":2}', []), (b"{}" + b" " * cli._MAX_JSON_BYTES, []),
], ids=["missing", "conflict", "encoding", "array", "action", "duplicate", "oversize"])
def test_bad_exec_request_file_before_boot(monkeypatch, tmp_path, capsys, data, inline):
    path = tmp_path / "request.json"
    if data is not None:
        path.write_bytes(data)
    monkeypatch.setattr(cli, "_boot", lambda root: pytest.fail("dispatcher booted"))
    assert cli.main(["exec", "x", *inline, "--request-file", str(path)]) == cli.EXIT_INPUT
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "input"


def test_doctor_and_guidance_commands_do_not_boot_dispatcher(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "_boot", lambda _root: pytest.fail("dispatcher booted"))
    monkeypatch.setattr("odibi_anchor.startup.doctor", lambda: {"kind": "startup_doctor"})
    assert cli.main(["doctor"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["kind"] == "startup_doctor"

    monkeypatch.setattr(
        "odibi_anchor.startup.install_guidance",
        lambda target: {"kind": "guidance_install", "target_root": target},
    )
    assert cli.main(["install-guidance", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["kind"] == "guidance_install"


def test_setup_host_and_portfolio_commands_do_not_boot_dispatcher(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "_boot", lambda _root: pytest.fail("dispatcher booted"))
    monkeypatch.setattr(
        "odibi_anchor.host_setup.setup_host",
        lambda target, *, adapter: {"kind": "host_guidance_setup", "target": target, "adapter": adapter},
    )
    assert cli.main(["setup-host", "databricks", "--target", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["adapter"] == "databricks"

    assert cli.main(["portfolio", "schema"]) == 0
    schema = json.loads(capsys.readouterr().out)["result"]["schema"]
    assert schema["schema_version"] == 1


def test_portfolio_cli_scaffold_validate_resolve(tmp_path, capsys):
    config = tmp_path / "anchor.toml"
    target = tmp_path / "project"
    state = tmp_path / "state"
    target.mkdir()
    state.mkdir()
    args = [
        "portfolio", "scaffold", "--config", str(config), "--host", "local",
        "--adapter", "amp", "--target-root", str(target), "--project", "alpha",
        "--authority", "work", "--local-state-root", str(state),
        "--instruction-root", str(tmp_path),
    ]
    assert cli.main(args) == 0
    scaffold = json.loads(capsys.readouterr().out)["result"]["envelope"]
    assert scaffold["outcome"] == "succeeded"
    assert scaffold["effects"]["verified_readback"] is True
    assert scaffold["effects"]["readback"]["method"] == "portfolio_document_sha256"

    assert cli.main(["portfolio", "validate", "--config", str(config), "--host", "local"]) == 0
    validated = json.loads(capsys.readouterr().out)["result"]
    validation = validated["validation"]
    assert validation["status"] == "valid"
    assert validated["envelope"]["effects"] is None
    assert validated["envelope"]["retry_safety"] == "read_only"
    assert cli.main([
        "portfolio", "resolve", "--config", str(config), "--host", "local", "--project", "alpha"
    ]) == 0
    result = json.loads(capsys.readouterr().out)["result"]
    assert result["binding_inputs"]["project_id"] == "alpha"
    assert len(result["config_sha256"]) == 64


def test_state_cli_snapshots_lists_and_restores_without_boot(tmp_path, monkeypatch, capsys):
    import sqlite3

    monkeypatch.setattr(cli, "_boot", lambda _root: pytest.fail("dispatcher booted"))
    database = tmp_path / "live.db"
    durable = tmp_path / "durable"
    restored = tmp_path / "restored.db"
    artifacts = tmp_path / "projects"
    restored_artifacts = tmp_path / "restored-projects"
    durable.mkdir()
    artifacts.mkdir()
    (artifacts / "record.md").write_text("# Kept\n")
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE facts(value TEXT)")
        connection.execute("INSERT INTO facts VALUES('kept')")

    common = ["--durable-root", str(durable), "--authority", "work"]
    assert cli.main([
        "state", "snapshot", *common, "--database", str(database),
        "--artifacts", str(artifacts),
    ]) == 0
    capsys.readouterr()
    assert cli.main(["state", "list", *common]) == 0
    assert len(json.loads(capsys.readouterr().out)["result"]["snapshots"]) == 1
    assert cli.main([
        "state", "restore", *common, "--database", str(restored),
        "--artifacts", str(restored_artifacts),
    ]) == 0
    envelope = json.loads(capsys.readouterr().out)["result"]["envelope"]
    assert envelope["action"] == "state" and envelope["selector"] == "restore"
    assert envelope["outcome"] == "succeeded"
    assert envelope["effects"]["changed"] is True
    assert envelope["effects"]["verified_readback"] is True
    assert envelope["effects"]["readback"]["method"] == "destination_db_sha256"
    assert envelope["undo"]["status"] == "irreversible"
    with sqlite3.connect(restored) as connection:
        assert connection.execute("SELECT value FROM facts").fetchone() == ("kept",)
    assert (restored_artifacts / "record.md").read_text() == "# Kept\n"

    for command in ("resume", "abandon"):
        assert cli.main([
            "state", command, *common, "--database", str(tmp_path / "other.db"),
            "--artifacts", str(restored_artifacts),
        ]) != 0
        error = json.loads(capsys.readouterr().out)["error"]
        assert error["error_code"] == "restore_destination_conflict"
        assert error["context"]["observed"] == "no_owned_restore_record"
        assert error["envelope"]["outcome"] == "failed"
        assert error["envelope"]["error"]["error_code"] == "restore_destination_conflict"
        assert error["envelope"]["effects"]["changed"] is None
    assert (restored_artifacts / "record.md").read_text() == "# Kept\n"


def test_state_list_cli_selects_databricks_transport(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(cli, "_boot", lambda _root: pytest.fail("dispatcher booted"))
    monkeypatch.setattr(
        "odibi_anchor.durability.list_snapshots",
        lambda **kwargs: calls.append(kwargs) or {"snapshots": []},
    )

    assert cli.main([
        "state", "list", "--durable-root", "/Volumes/catalog/schema/anchor",
        "--authority", "work", "--databricks",
    ]) == 0

    assert calls == [{
        "durable_root": "/Volumes/catalog/schema/anchor",
        "authority_id": "work",
        "databricks": True,
    }]
    assert json.loads(capsys.readouterr().out)["result"] == {"snapshots": []}


def test_invalid_input_is_rejected_before_bootstrap(monkeypatch, capsys):
    boots = []
    monkeypatch.setattr(cli, "_boot", lambda root: boots.append(root))
    assert cli.main(["exec", "x", '{"args":null}']) == cli.EXIT_INPUT
    assert boots == []
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "input"


def test_cli_forces_dict_override_and_contains_noisy_dispatch_stdout(monkeypatch, capsys):
    calls = []

    def dispatch(action, *args, **kwargs):
        print("DISPATCH NOISE")
        calls.append(kwargs)
        return "h\u00e9llo"

    monkeypatch.setattr(cli, "_boot", lambda root: dispatch)
    assert cli.main(["--format", "json", "exec", "x", '{"kwargs":{"output_format":"text"}}']) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["result"] == "h\u00e9llo"
    assert calls == [{"output_format": "dict"}]
    assert "DISPATCH NOISE" in captured.err


def test_bootstrap_error_has_stable_category_and_redacted_separate_type(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_boot", lambda root: (_ for _ in ()).throw(cli.BootstrapError("token=shh")))
    assert cli.main(["help"]) == cli.EXIT_BOOTSTRAP
    error = json.loads(capsys.readouterr().out)["error"]
    assert error == {"category": "bootstrap", "message": "token=<redacted>", "type": "BootstrapError"}


def test_shell_boots_once_and_processes_requests_incrementally(monkeypatch, capsys):
    boots = []
    state = []

    def dispatch(action, *args, **kwargs):
        state.append(action)
        return list(state)

    monkeypatch.setattr(cli, "_boot", lambda root: boots.append(root) or dispatch)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO('{"action":"first"}\nnot-json\n{"action":"second"}\n'))

    assert cli.main(["shell"]) == cli.EXIT_INPUT
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert boots == [None]
    assert records[0]["result"] == ["first"]
    assert records[1]["error"]["type"] == "input"
    assert records[2]["result"] == ["first", "second"]
    assert all(record.get("metadata", {}).get("process_state_shared", True) for record in records)


@pytest.mark.parametrize(
    ("input_text", "failures", "expected_code"),
    [
        ('{"action":"ok"}\n{"action":"policy"}\n', {}, cli.EXIT_POLICY),
        ('not-json\n{"action":"policy"}\n', {}, cli.EXIT_POLICY),
        (
            '{"action":"policy"}\n{"action":"generic"}\n',
            {"generic": RuntimeError("unexpected runtime failure")},
            cli.EXIT_ACTION,
        ),
        (
            '{"action":"policy"}\n{"action":"generic"}\n',
            {"generic": ValueError("unexpected value failure")},
            cli.EXIT_ACTION,
        ),
        (
            '{"action":"oversized-policy"}\n',
            {"oversized-policy": RuntimeError("BLOCKED: " + "x" * cli._MAX_JSON_BYTES)},
            cli.EXIT_ACTION,
        ),
    ],
)
def test_stateful_shell_aggregates_policy_and_worse_failures(
    monkeypatch, capsys, input_text, failures, expected_code
):
    def dispatch(action, *args, **kwargs):
        if action == "policy":
            raise RuntimeError("BLOCKED: source-change task requires a clean initial Git worktree")
        if action in failures:
            raise failures[action]
        return action

    monkeypatch.setattr(cli, "_boot", lambda _root: dispatch)
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(input_text))

    assert cli.main(["shell"]) == expected_code
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert records[-1]["ok"] is False
    if expected_code == cli.EXIT_POLICY:
        assert records[-1]["error"] == {
            "message": "BLOCKED: source-change task requires a clean initial Git worktree",
            "type": "RuntimeError",
        }
    elif "oversized-policy" in input_text:
        assert records[-1]["error"]["type"] == "SerializationError"


def test_stateful_shell_projects_safe_repetition_and_exact_task_threshold(
    monkeypatch, capsys, tmp_path
):
    from odibi_anchor.bootstrap import init

    anchor, _root, _manifest = init(root=str(tmp_path))
    capsys.readouterr()
    monkeypatch.setattr(cli, "_boot", lambda _root: anchor)
    requests = [
        *({"action": action} for action in (
            "status", "memory", "audit_history", "orient", "manifest", "tools",
        ) * 2),
        *({"action": "review"} for _ in range(8)),
    ]
    monkeypatch.setattr(
        cli.sys, "stdin",
        io.StringIO("".join(json.dumps(request) + "\n" for request in requests)),
    )

    assert cli.main(["shell"]) == cli.EXIT_POLICY
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    safe_records, task_records = records[:12], records[12:]
    assert all(record["ok"] is True for record in safe_records)
    assert all("Planning not detected" not in str(record) for record in safe_records)
    assert all(record["ok"] is True for record in task_records[:7])
    assert ["Planning not detected" in str(record) for record in task_records[:7]] == [
        False, False, True, True, True, True, True,
    ]
    assert task_records[7]["ok"] is False
    assert "8 task-required" in task_records[7]["error"]["message"]
    assert all(record["metadata"]["process_state_shared"] is True for record in records)


def test_exec_rejects_duplicate_action_before_bootstrap(monkeypatch, capsys):
    boots = []
    monkeypatch.setattr(cli, "_boot", lambda root: boots.append(root))

    assert cli.main(["exec", "status", '{"action":"help"}']) == cli.EXIT_INPUT
    assert boots == []
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "input"


def test_argument_errors_are_json_and_do_not_boot(monkeypatch, capsys):
    boots = []
    monkeypatch.setattr(cli, "_boot", lambda root: boots.append(root))

    assert cli.main(["unknown-command"]) == cli.EXIT_INPUT
    captured = capsys.readouterr()
    assert json.loads(captured.out)["error"]["type"] == "input"
    assert boots == []


def test_module_help_keeps_stdout_machine_clean():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, ["src", os.environ.get("PYTHONPATH")]))}
    result = subprocess.run(
        [sys.executable, "-m", "odibi_anchor.cli", "--help"],
        cwd=os.path.dirname(os.path.dirname(__file__)), env=env,
        capture_output=True, text=True, encoding="utf-8", check=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert "odibi-anchor" in result.stderr


def test_shell_continues_after_pathological_json(monkeypatch, capsys):
    monkeypatch.setattr(cli, "_boot", lambda root: (lambda action, *args, **kwargs: action))
    deep = '{"action":"x","value":' + "[" * 2_000 + "0" + "]" * 2_000 + "}"
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(deep + '\n{"action":"status"}\n'))

    assert cli.main(["shell"]) == cli.EXIT_INPUT
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert records[0]["error"]["type"] == "input"
    assert records[1]["result"] == "status"


def test_untransportable_results_become_strict_json_action_errors(monkeypatch, capsys):
    results = [math.nan, {1: "one", "two": 2}]
    recursive = []
    recursive.append(recursive)
    results.append(recursive)
    class BrokenString:
        def __str__(self):
            raise RuntimeError("must not escape")

    results.append(BrokenString())
    monkeypatch.setattr(cli, "_boot", lambda root: (lambda action, *args, **kwargs: results.pop(0)))

    for _ in range(4):
        assert cli.main(["exec", "x"]) == cli.EXIT_ACTION
        record = json.loads(capsys.readouterr().out)
        assert record["ok"] is False
        assert record["error"]["type"] == "SerializationError"
        assert record["error"]["message"] == "action result is not strict JSON-serializable"


def test_verify_delivery_routes_before_bootstrap_and_maps_policy_exit(monkeypatch, tmp_path, capsys):
    request = {
        "schema_version": 1,
        "target": {"worktree": str(tmp_path), "artifact_root": str(tmp_path)},
        "intended_pr_paths": [], "requirements": [], "attestations": [], "artifacts": [],
    }
    path = tmp_path / "request.json"
    path.write_text(json.dumps(request), encoding="utf-8")
    monkeypatch.setattr(cli, "_boot", lambda _root: (_ for _ in ()).throw(AssertionError("must not boot")))

    assert cli.main(["verify-delivery", "--request", str(path)]) == cli.EXIT_POLICY
    assert json.loads(capsys.readouterr().out)["scope"] == "local_declared_policy"


def test_verify_delivery_rejects_duplicate_json_without_bootstrap(monkeypatch, tmp_path, capsys):
    path = tmp_path / "request.json"
    path.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
    monkeypatch.setattr(cli, "_boot", lambda _root: (_ for _ in ()).throw(AssertionError("must not boot")))

    assert cli.main(["verify-delivery", "--request", str(path)]) == cli.EXIT_INPUT
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "input"


def test_verify_delivery_never_imports_bootstrap(monkeypatch, tmp_path, capsys):
    request = {"schema_version": 1, "target": {"worktree": str(tmp_path), "artifact_root": str(tmp_path)},
               "intended_pr_paths": [], "requirements": [], "attestations": [], "artifacts": []}
    path = tmp_path / "request.json"
    path.write_text(json.dumps(request), encoding="utf-8")
    imported = builtins.__import__

    def poison(name, *args, **kwargs):
        if name == "odibi_anchor.bootstrap":
            raise AssertionError("bootstrap import is forbidden")
        return imported(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", poison)
    assert cli.main(["verify-delivery", "--request", str(path)]) == cli.EXIT_POLICY
    assert json.loads(capsys.readouterr().out)["scope"] == "local_declared_policy"


def test_verify_delivery_pathological_json_is_input_error(monkeypatch, capsys):
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("[" * 2_000 + "0" + "]" * 2_000))
    assert cli.main(["verify-delivery", "--request", "-"]) == cli.EXIT_INPUT
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "input"


@pytest.mark.parametrize("argv", [["verify-delivery", "--request", "-"], ["exec", "x", "--request-file", "-"]])
def test_bounds_input_before_full_read(monkeypatch, capsys, argv):
    class BoundedInput:
        buffer = None

        def read(self, size):
            assert size == cli._MAX_JSON_BYTES + 1
            return b"x" * size

    stream = BoundedInput()
    stream.buffer = stream
    monkeypatch.setattr(cli.sys, "stdin", stream)
    assert cli.main(argv) == cli.EXIT_INPUT
    assert "exceeds" in json.loads(capsys.readouterr().out)["error"]["message"]


def test_shell_last_generation_pins_workflow_and_preserves_stale_check(monkeypatch, capsys):
    calls = []

    def dispatch(action, command, **kwargs):
        calls.append((action, command, kwargs.get("workflow_id"), kwargs.get("expected_generation")))
        if command == "implemented":
            raise ValueError("stale generation")
        return {"state": {"workflow_id": "a" if action == "workflow" else "b",
                          "generation": 0 if command == "status" else 1}}

    monkeypatch.setattr(cli, "_boot", lambda root: dispatch)
    write = {"action": "workflow", "args": ["implemented"], "expected_generation": "@last"}
    requests = [write, {"action": "workflow", "args": ["status"]}, {"action": "other", "args": ["read"]},
                {**write, "workflow_id": "b"},
                {"action": "workflow", "args": ["accept_plan"], "kwargs": {"workflow_id": "a",
                                                                          "expected_generation": "@last"}},
                write, write]
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("".join(json.dumps(r) + "\n" for r in requests)))
    assert cli.main(["shell"]) == cli.EXIT_ACTION
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows[0]["error"]["type"] == rows[3]["error"]["type"] == "input"
    assert rows[-1]["error"]["message"] == "stale generation"
    assert calls == [("workflow", "status", None, None), ("other", "read", None, None),
                     ("workflow", "accept_plan", "a", 0), ("workflow", "implemented", "a", 1),
                     ("workflow", "implemented", "a", 1)]
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(json.dumps(write)))
    assert cli.main(["shell"]) == cli.EXIT_INPUT
    assert len(calls) == 5


@pytest.mark.parametrize("generation", [0, True, -1, None])
def test_shell_last_does_not_reuse_previous_workflow(monkeypatch, capsys, generation):
    def dispatch(action, workflow_id, **kwargs):
        assert "expected_generation" not in kwargs
        return {"state": {"workflow_id": workflow_id, "generation": 0 if workflow_id == "a" else generation}}

    monkeypatch.setattr(cli, "_boot", lambda root: dispatch)
    requests = [
        {"action": "workflow", "workflow_id": "a"},
        {"action": "workflow", "workflow_id": "b"},
        {"action": "workflow", "workflow_id": "a", "expected_generation": "@last"},
    ]
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("".join(json.dumps(r) + "\n" for r in requests)))
    assert cli.main(["shell"]) == cli.EXIT_INPUT
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert rows[0]["ok"] and rows[1]["ok"] and rows[2]["error"]["type"] == "input"


def test_verify_delivery_maps_success_and_output_failure(monkeypatch, tmp_path, capsys):
    from odibi_anchor import delivery

    path = tmp_path / "request.json"
    path.write_text("{}", encoding="utf-8")

    class Result:
        def to_dict(self):
            return {"eligible_under_declared_policy": True}

    monkeypatch.setattr(delivery, "verify_delivery", lambda _request: Result())
    assert cli.main(["verify-delivery", "--request", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["eligible_under_declared_policy"] is True

    monkeypatch.setattr(delivery, "verify_delivery",
                        lambda _request: (_ for _ in ()).throw(delivery.OutputLimitError("too large")))
    assert cli.main(["verify-delivery", "--request", str(path)]) == cli.EXIT_ACTION
    output = capsys.readouterr().out
    assert len(output.encode("utf-8")) <= cli._MAX_JSON_BYTES
    assert json.loads(output)["error"]["type"] == "OutputLimitError"


def test_ordinary_help_does_not_import_delivery(monkeypatch, capsys):
    imported = builtins.__import__

    def poison(name, *args, **kwargs):
        if name == "odibi_anchor.delivery":
            raise AssertionError("ordinary help must not import delivery")
        return imported(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", poison)
    with pytest.raises(SystemExit) as raised:
        cli.main(["--help"])
    assert raised.value.code == 0
    assert capsys.readouterr().out == ""


def test_transport_overflow_is_always_an_action_error(capsys):
    assert cli._emit("x" * cli._MAX_JSON_BYTES, cli.EXIT_POLICY) == cli.EXIT_ACTION
    assert json.loads(capsys.readouterr().out)["error"]["type"] == "SerializationError"
