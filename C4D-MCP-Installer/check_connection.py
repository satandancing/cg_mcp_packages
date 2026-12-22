r"""Read-only check: HTTP MCP handshake with the built-in Cinema 4D MCP Server. Does not modify the scene."""
import json
import os
from pathlib import Path
import socket
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install  # noqa: E402


def parse_mcp_body(content_type, body):
    text = body.decode('utf-8', errors='replace').strip()
    if not text:
        return None
    if 'text/event-stream' in (content_type or '') or text.startswith('event:') or text.startswith('data:'):
        chunks = []
        for line in text.splitlines():
            if line.startswith('data:'):
                chunks.append(line[5:].strip())
        text = '\n'.join(chunks).strip() or text
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find('{'), text.rfind('}')
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


def mcp_post(url, token, payload, session_id=None, timeout=20):
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json, text/event-stream',
        'Authorization': 'Bearer ' + token,
    }
    if session_id:
        headers['Mcp-Session-Id'] = session_id
    req = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, resp.headers.get('Mcp-Session-Id') or session_id, resp.headers.get('Content-Type', ''), body
    except urllib.error.HTTPError as e:
        body = e.read() if e.fp else b''
        return e.code, session_id, e.headers.get('Content-Type', '') if e.headers else '', body


def handshake(url, token):
    status, session, ctype, body = mcp_post(url, token, {
        'jsonrpc': '2.0',
        'id': 1,
        'method': 'initialize',
        'params': {
            'protocolVersion': '2025-03-26',
            'capabilities': {},
            'clientInfo': {'name': 'c4d-mcp-installer-check', 'version': '1.0'},
        },
    })
    if status == 401:
        raise RuntimeError('Cinema 4D rejected the token (HTTP 401). Run update.bat after Regenerate Token, then restart Codex.')
    if status >= 400:
        raise RuntimeError(f'initialize failed: HTTP {status} {body[:200]!r}')
    init = parse_mcp_body(ctype, body) or {}
    if init.get('error'):
        # retry with the older protocol version used by some MCP servers
        status, session, ctype, body = mcp_post(url, token, {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {
                'protocolVersion': '2024-11-05',
                'capabilities': {},
                'clientInfo': {'name': 'c4d-mcp-installer-check', 'version': '1.0'},
            },
        })
        init = parse_mcp_body(ctype, body) or {}
        if init.get('error'):
            raise RuntimeError('initialize error: ' + json.dumps(init['error'], ensure_ascii=False))
    result = init.get('result') or {}
    info = result.get('serverInfo') or result.get('server_info') or {}
    name = info.get('name', '?')
    version = info.get('version', '?')
    mcp_post(url, token, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, session_id=session)
    status, session, ctype, body = mcp_post(url, token, {
        'jsonrpc': '2.0',
        'id': 2,
        'method': 'tools/list',
        'params': {},
    }, session_id=session)
    if status >= 400:
        raise RuntimeError(f'tools/list failed: HTTP {status}')
    listed = parse_mcp_body(ctype, body) or {}
    if listed.get('error'):
        raise RuntimeError('tools/list error: ' + json.dumps(listed['error'], ensure_ascii=False))
    tools = ((listed.get('result') or {}).get('tools')) or []
    print(f'MCP handshake OK: {name} {version}; tools: {len(tools)}')
    names = sorted(t.get('name', '?') for t in tools)
    if names:
        print('Tools:', ', '.join(names))
    return len(tools)


def socket_check(host, port):
    target = '127.0.0.1' if host in ('localhost', '') else host
    try:
        with socket.create_connection((target, port), timeout=3):
            print(f'Cinema 4D MCP port reachable: {host}:{port}')
            return True
    except OSError as e:
        print(f'Cinema 4D MCP port NOT reachable: {host}:{port} ({e})')
        return False


def main():
    meta = install.read_metadata()
    print('Install record:', install.metadata_path(), '(found)' if meta else '(missing)')
    if not meta:
        print('Cinema 4D MCP is not configured. Run install.bat first.')
        return 3
    token, token_path = install.read_token()
    home = install.codex_home()
    host, port, url = install.configured_endpoint(home)
    url = url or install.endpoint_url(host, port)
    print('Endpoint:', url)
    print('Token:', install.mask_token(token) if token else 'MISSING', 'from', token_path or 'Codex/C4D_MCP_TOKEN')
    if not token:
        # fall back to the copy stored in Codex config
        try:
            import tomllib
            server = tomllib.loads((home / 'config.toml').read_text(encoding='utf-8-sig')).get('mcp_servers', {}).get(install.SERVER_NAME, {})
            header = install.current_auth_header(server) or ''
            if header.lower().startswith('bearer '):
                token = header[7:].strip()
                print('Token: using the copy in Codex config.toml', install.mask_token(token))
        except (OSError, ValueError):
            pass
    if not token:
        print('No MCP token found. Start Cinema 4D once, then run install.bat or update.bat.')
        return 3
    if not socket_check(host, port):
        print('Cinema 4D is not accepting MCP connections.')
        print('Start the full Cinema 4D application, enable Edit > Preferences > MCP > Allow MCP Server,')
        print('then run this check again. Cinema 4D must be open before the MCP client starts.')
        return 2
    try:
        handshake(url, token)
    except Exception as e:
        print('MCP handshake FAILED:', e)
        return 1
    print('SUCCESS: connected to the built-in Cinema 4D MCP Server. No scene changes were made.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
