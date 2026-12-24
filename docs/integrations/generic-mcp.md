# Test a local MCP server without an agent

MCP lets a client call tools. With **stdio**, the client starts a child process and speaks to it through pipes. There is no port to open, model to select or background service to install. Running the server alone in a terminal can look like a hang because it's waiting for a client.

Finish [Windows](../setup/windows.md) or [Linux and WSL](../setup/linux.md) with the extras, then close other writers. Use the same shell paths from step 5. Start with the disposable project only. The three environment entries below match its prepared defaults. They do **not** read future portfolio changes, load custom policies or replace the managed launcher. For real projects compare the entire private `portfolio resolve` result with the client launch environment, including policy and storage settings. If you can't preserve that route, use the portfolio CLI or a managed host instead.

## Check the complete round trip

Save this as `check_mcp.py` directly under `anchor-demo`, outside `repo`. It uses the virtual environment's parent as the demo base. Start with a clean shell without inherited Anchor settings. Never copy credentials into this file.

```python
import asyncio
import json
import sys
from pathlib import Path
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

base = Path(sys.prefix).parent
repo = (base / 'repo').resolve()

async def check():
    env = {'ANCHOR_HOME': str(base / 'state'), 'ANCHOR_PROJECT_ID': 'example',
           'ANCHOR_PROJECT_ROOT': str(repo)}
    server = StdioTransport(command=sys.executable, args=['-m', 'odibi_anchor.mcp_server'],
                            cwd=str(repo), env=env)
    async with Client(server, timeout=60) as client:
        names = {t.name for t in await client.list_tools()}
        assert {'anchor_execute', 'anchor_help'} <= names, names
        for action, args in [('concurrency', {'command': 'inspect'}), ('orient', {})]:
            reply = await client.call_tool('anchor_execute', {
                'action': action, 'args': json.dumps(args),
                'response_version': 2, 'response_detail': 'full'})
            data = json.loads(reply.content[0].text)
            assert data['ok'], data.get('error', {}).get('type')
            result = data['result']
            if action == 'concurrency':
                route = next(d for d in result['domains'] if d['domain'] == 'route')
                binding = route['binding']
                assert route['status'] == 'exact' and binding['project_id'] == 'example'
                assert Path(binding['target_root']).resolve() == repo
                assert Path(binding['anchor_home']).resolve() == (base / 'state').resolve()
            else:
                assert result['envelope']['state']['project'] == 'example'
                print(len(names), result['kind'], 'example')

asyncio.run(check())
```

PowerShell: `& $python "$base\check_mcp.py"`. Bash: `"$python" "$base/check_mcp.py"`. Expect `6 orientation example` on 0.4.30. Startup messages on stderr are normal. The client closes its child on exit. A missing `fastmcp` means you should check the interpreter and the `mcp` extra. On a route mismatch, stop and [diagnose the binding](../setup/troubleshooting.md).

## Translate that check to your client

Use the same absolute Python executable, two arguments `-m` and `odibi_anchor.mcp_server`, project directory and environment in your client's stdio settings. See [client examples](../getting-started.md#connect-an-agent). In `anchor_execute`, `args` is a JSON-encoded string, unlike CLI shell requests. Inspect the returned `domains` entry named `route`, then `binding.project_id` and `binding.target_root`. A matching answer in chat without a tool call proves nothing. This test doesn't grant reviewer identity, approval authority or automatic enforcement.
