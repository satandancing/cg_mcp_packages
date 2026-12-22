r"""Read-only check: real MCP stdio handshake with mcp-aftereffects, plus After Effects process/agent status."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import install  # noqa: E402


def encode_message(payload):
    return (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8')


def read_message(stream, timeout):
    deadline = time.time() + timeout
    buf = b''
    while time.time() < deadline:
        chunk = stream.read(1)
        if not chunk:
            if buf:
                break
            time.sleep(0.01)
            continue
        buf += chunk
        if buf.endswith(b'\n'):
            line = buf.strip()
            if not line:
                buf = b''
                continue
            if line.lower().startswith(b'content-length:'):
                headers = line.decode('ascii', errors='replace')
                while True:
                    more = stream.readline()
                    if not more or more in (b'\n', b'\r\n'):
                        break
                    headers += more.decode('ascii', errors='replace')
                length = 0
                for part in headers.splitlines():
                    if part.lower().startswith('content-length:'):
                        length = int(part.split(':', 1)[1].strip())
                body = stream.read(length)
                return json.loads(body.decode('utf-8'))
            return json.loads(line.decode('utf-8'))
    raise TimeoutError('timed out waiting for MCP response')


def handshake(node, script, timeout=90):
    proc = subprocess.Popen(
        [str(node), str(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(script.parent.parent),
        env={**os.environ},
    )
    stderr_chunks = []

    def drain():
        try:
            stderr_chunks.append(proc.stderr.read())
        except Exception:
            pass

    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    try:
        proc.stdin.write(encode_message({
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {
                'protocolVersion': '2024-11-05',
                'capabilities': {},
                'clientInfo': {'name': 'ae-mcp-installer-check', 'version': '1.0'},
            },
        }))
        proc.stdin.flush()
        init = None
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = read_message(proc.stdout, max(1, deadline - time.time()))
            if msg.get('id') == 1:
                init = msg
                break
        if not init:
            raise RuntimeError('no initialize response')
        if init.get('error'):
            raise RuntimeError('initialize error: ' + json.dumps(init['error'], ensure_ascii=False))
        result = init.get('result') or {}
        info = result.get('serverInfo') or result.get('server_info') or {}
        proc.stdin.write(encode_message({'jsonrpc': '2.0', 'method': 'notifications/initialized'}))
        proc.stdin.flush()
        proc.stdin.write(encode_message({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}}))
        proc.stdin.flush()
        listed = None
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = read_message(proc.stdout, max(1, deadline - time.time()))
            if msg.get('id') == 2:
                listed = msg
                break
        if not listed:
            raise RuntimeError('no tools/list response')
        if listed.get('error'):
            raise RuntimeError('tools/list error: ' + json.dumps(listed['error'], ensure_ascii=False))
        tools = ((listed.get('result') or {}).get('tools')) or []
        print(f"MCP handshake OK: {info.get('name', '?')} {info.get('version', '?')}; tools: {len(tools)}")
        names = sorted(t.get('name', '?') for t in tools)
        if names:
            print('Tools:', ', '.join(names))
        return len(tools)
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        proc.kill()
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        err = b''.join(stderr_chunks).decode('utf-8', errors='replace').strip()
        if err:
            print('Server stderr:', err.splitlines()[-1])


def ae_running():
    try:
        out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq AfterFX.exe', '/NH'], capture_output=True,
                             text=True, encoding='oem', errors='replace', timeout=15).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return 'afterfx.exe' in (out or '').lower()


def main():
    runtime = install.runtime_dir()
    print('Runtime:', runtime)
    if not install.server_script().is_file():
        print('After Effects MCP runtime not found. Run install.bat first.')
        return 3
    node, node_ver = install.find_node()
    if not node:
        print('Node.js 24+ was not found.')
        return 3
    print('Node.js:', '.'.join(map(str, node_ver)), node)
    print('Installed mcp-aftereffects:', install.installed_version())
    try:
        handshake(node, install.server_script())
    except Exception as e:
        print('MCP handshake FAILED:', e)
        return 1
    print('\n== After Effects / agent ==')
    running = ae_running()
    print('AfterFX.exe running:', 'yes' if running else 'no')
    stubs = install.agent_stub_paths()
    print('Resident agent:', ', '.join(str(p) for p in stubs) if stubs else 'not installed')
    try:
        install.agent_status(node)
    except Exception as e:
        print('  agent-status skipped:', e)
    if running:
        print('SUCCESS: MCP server works and After Effects is running. No project changes were made.')
        print('If tools still fail, enable Preferences > Scripting & Expressions > "Allow Scripts to Write Files and Access Network".')
        return 0
    print('The MCP server itself works, but After Effects is not running.')
    print('Open After Effects 2024+, enable script file/network access, open a project, then run this check again.')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
