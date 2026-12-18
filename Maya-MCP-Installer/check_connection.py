r"""Read-only check: real MCP stdio handshake with the MayaMCP server, plus Maya command port reachability."""
import asyncio
import importlib.metadata
import json
import os
from pathlib import Path
import socket
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

DEFAULT_COMMAND_PORT = 50007


def app_dir():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'MayaMCP' / 'app'


def maya_port():
    raw = os.environ.get('MAYA_COMMAND_PORT')
    try:
        return int(raw) if raw else DEFAULT_COMMAND_PORT
    except ValueError:
        print(f'WARNING: invalid MAYA_COMMAND_PORT {raw!r}; using {DEFAULT_COMMAND_PORT}.')
        return DEFAULT_COMMAND_PORT


async def handshake():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = app_dir() / 'src' / 'maya_mcp_server.py'
    if not server.is_file():
        raise FileNotFoundError('MayaMCP server not found: ' + str(server))
    params = StdioServerParameters(command=sys.executable, args=[str(server)], env={**os.environ}, cwd=str(server.parent))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            info = getattr(init, 'server_info', None) or getattr(init, 'serverInfo', None)
            name = getattr(info, 'name', '?')
            version = getattr(info, 'version', '?')
            tools = await session.list_tools()
            print(f'MCP handshake OK: {name} {version}; tools: {len(tools.tools)}')
            names = sorted(t.name for t in tools.tools)
            print('Tools:', ', '.join(names))
            return len(tools.tools)


def socket_check():
    port = maya_port()
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=3):
            print(f'Maya command port reachable: localhost:{port}')
            return True
    except OSError as e:
        print(f'Maya command port NOT reachable: localhost:{port} ({e})')
        return False


def main():
    runtime = Path(sys.executable).resolve().parent.parent
    print('Runtime:', runtime)
    try:
        meta = json.loads((app_dir().parent / 'installed.json').read_text(encoding='utf-8'))
        print(f"Installed MayaMCP: ref {meta.get('ref')}, commit {str(meta.get('commit'))[:12]}, source version {meta.get('source_version')}; mcp {importlib.metadata.version('mcp')}")
    except Exception:
        pass
    try:
        asyncio.run(asyncio.wait_for(handshake(), timeout=90))
    except Exception as e:
        print('MCP handshake FAILED:', repr(e))
        return 1
    if socket_check():
        print('SUCCESS: MCP server works and Maya command port is listening. No scene changes were made.')
        return 0
    print('The MCP server itself works, but Maya is not accepting command port connections.')
    print('Open Maya (the userSetup.py hook opens command port 50007 at startup), or run in the Maya Script Editor (Python):')
    print('    import maya.cmds as cmds; cmds.commandPort(name=":50007", sourceType="mel")')
    print('On the first MCP command of a Maya session, click "Allow All" in the Maya security warning; then run this check again.')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
