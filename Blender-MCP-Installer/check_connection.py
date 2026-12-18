"""Read-only check: real MCP stdio handshake with the Blender MCP runtime, plus Blender addon socket reachability."""
import asyncio
import os
from pathlib import Path
import socket
import sys
import tomllib

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def blender_address():
    host, port = os.environ.get('BLENDER_HOST'), os.environ.get('BLENDER_PORT')
    home = Path(os.environ.get('CODEX_HOME', str(Path.home() / '.codex')))
    try:
        env = tomllib.loads((home / 'config.toml').read_text(encoding='utf-8-sig')).get('mcp_servers', {}).get('blender', {}).get('env', {})
        host = host or env.get('BLENDER_HOST')
        port = port or env.get('BLENDER_PORT')
    except (OSError, ValueError):
        pass
    host = host or 'localhost'
    try:
        port = int(port) if port else 9876
    except ValueError:
        print(f'WARNING: invalid BLENDER_PORT {port!r}; using 9876.')
        port = 9876
    return host, port


async def handshake():
    params = StdioServerParameters(command=sys.executable, args=['-m', 'blender_mcp'], env={**os.environ})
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
    host, port = blender_address()
    target = '127.0.0.1' if host in ('localhost', '') else host
    try:
        with socket.create_connection((target, port), timeout=3):
            print(f'Blender addon socket reachable: {host}:{port}')
            return True
    except OSError as e:
        print(f'Blender addon socket NOT reachable: {host}:{port} ({e})')
        return False


def main():
    runtime = Path(sys.executable).resolve().parent.parent
    print('Runtime:', runtime)
    try:
        asyncio.run(asyncio.wait_for(handshake(), timeout=90))
    except Exception as e:
        print('MCP handshake FAILED:', repr(e))
        return 1
    if socket_check():
        print('SUCCESS: MCP server works and Blender is listening. No scene changes were made.')
        return 0
    print('The MCP server itself works, but Blender is not accepting connections.')
    print('Open Blender (with the "MCP for Blender" addon enabled), press N in the 3D viewport,')
    print('open the "MCP for Blender" tab and click "Start MCP Server" if it is not running; then run this check again.')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
