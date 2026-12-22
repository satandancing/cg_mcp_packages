"""Uninstall mcp-aftereffects: resident agent, Codex registration, and the local npm runtime."""
import argparse
import datetime
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import tomllib
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import install  # noqa: E402

STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
SERVER_NAME = install.SERVER_NAME
BEGIN, END = install.BEGIN, install.END


def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-ae-mcp-' + STAMP + '.bak')
        if dry:
            print('  [dry-run] would back up:', path)
        else:
            shutil.copy2(path, copy)
            print('  Backup:', copy)


def write_if_changed(path, text, dry, label):
    raw = path.read_bytes() if path.exists() else None
    old = raw.decode('utf-8-sig') if raw is not None else None
    if old == text:
        print('  OK (unchanged):', label, path)
        return False
    print('  ' + ('[dry-run] would update: ' if dry else 'Update: ') + label, path)
    if not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        backup(path, dry)
        path.write_text(text, encoding='utf-8', newline='')
    return True


def confirm(yes, dry):
    if dry or yes:
        return True
    print('This will remove the After Effects MCP runtime, resident agent, and the Codex aftereffects registration.')
    print('After Effects itself and other MCP servers are kept. Type YES to continue.')
    try:
        answer = input('> ').strip()
    except EOFError:
        answer = ''
    if answer != 'YES':
        print('Cancelled. Nothing was modified.')
        return False
    return True


def remove_codex_server(home, dry):
    target = home / 'config.toml'
    if not target.exists():
        print('  Codex config not found:', target)
    else:
        old = target.read_text(encoding='utf-8-sig')
        data = tomllib.loads(old)
        servers = data.get('mcp_servers', {})
        if SERVER_NAME not in servers:
            print('  OK (already absent): Codex', SERVER_NAME, target)
        else:
            pattern = rf'(?ms)^\[mcp_servers\.{SERVER_NAME}(?:\.[^\]\r\n]+)?\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
            new = re.sub(pattern, '', old)
            new = re.sub(r'\n{3,}', '\n\n', new).rstrip() + '\n'
            parsed = tomllib.loads(new)
            for key, value in data.items():
                if key != 'mcp_servers':
                    assert parsed.get(key) == value, 'unrelated top-level config changed'
            for name, value in servers.items():
                if name != SERVER_NAME:
                    assert parsed.get('mcp_servers', {}).get(name) == value, f'other MCP server changed: {name}'
            assert SERVER_NAME not in parsed.get('mcp_servers', {})
            write_if_changed(target, new, dry, 'Codex config')
    agents = home / 'AGENTS.md'
    if not agents.exists():
        print('  Codex AGENTS.md not found:', agents)
        return
    text = agents.read_text(encoding='utf-8-sig')
    if BEGIN not in text:
        print('  OK (already absent): Codex AGENTS.md rules', agents)
        return
    stripped = re.sub(re.escape(BEGIN) + r'.*?' + re.escape(END), '', text, flags=re.S).rstrip()
    write_if_changed(agents, (stripped + '\n') if stripped else '', dry, 'Codex AGENTS.md rules')


def uninstall_agent(dry):
    stubs = install.agent_stub_paths()
    node, _ver = install.find_node()
    if dry:
        if install.server_script().is_file():
            print('  [dry-run] would run: mcp-aftereffects uninstall-agent')
        for stub in stubs:
            print('  [dry-run] would remove:', stub)
        if not stubs and not install.server_script().is_file():
            print('  Resident agent: not installed')
        return True
    if node and install.server_script().is_file():
        try:
            proc = install.run_cli(node, ['uninstall-agent'], timeout=60)
            text = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
            if text:
                print(text)
            if proc.returncode != 0:
                print('  WARNING: uninstall-agent exited', proc.returncode)
        except (OSError, Exception) as e:
            print('  WARNING: uninstall-agent failed:', e)
    leftover = install.agent_stub_paths()
    ok = True
    for stub in leftover:
        print('  Remove leftover agent stub:', stub)
        try:
            backup(stub, dry)
            stub.unlink()
        except OSError as e:
            print('  WARNING: could not remove', stub, '-', e)
            ok = False
    if not leftover and not stubs:
        print('  Resident agent: not installed')
    return ok


def remove_tree(path, dry, label):
    path = Path(path)
    if not path.exists():
        print('  OK (already absent):', label, path)
        return True
    print('  ' + ('[dry-run] would remove: ' if dry else 'Remove: ') + label, path)
    if dry:
        return True
    try:
        shutil.rmtree(path)
        return True
    except OSError as e:
        print('  WARNING: could not remove', path, '-', e)
        print('           Close After Effects and Codex/MCP clients, then run uninstall.bat again.')
        return False


def uninstall(dry=False):
    print('After Effects profile:', install.ae_profile_root())
    print('\n== Resident agent ==')
    ok = uninstall_agent(dry)
    print('\n== Codex configuration ==')
    remove_codex_server(install.codex_home(), dry)
    print('\n== Runtime ==')
    ok &= remove_tree(install.ae_mcp_root(), dry, 'After Effects MCP runtime')
    return ok


def self_test():
    with tempfile.TemporaryDirectory(prefix='ae-mcp-uninstall-test-') as temp:
        root = Path(temp)
        fake_appdata = root / 'Roaming'
        stub = fake_appdata / 'Adobe' / 'After Effects' / '26.3' / 'Scripts' / 'Startup' / install.AGENT_STUB
        stub.parent.mkdir(parents=True)
        stub.write_text('// stub\n', encoding='utf-8')
        old_appdata = os.environ.get('APPDATA')
        os.environ['APPDATA'] = str(fake_appdata)
        runtime = root / 'AEMCP' / 'runtime'
        runtime.mkdir(parents=True)
        (runtime / 'marker.txt').write_text('runtime\n', encoding='utf-8')
        (root / 'AEMCP' / 'installed.json').write_text('{}\n', encoding='utf-8')
        orig_root = install.ae_mcp_root
        orig_script = install.server_script
        install.ae_mcp_root = lambda: root / 'AEMCP'
        install.server_script = lambda: root / 'missing-index.js'
        try:
            assert install.agent_stub_paths() == [stub]
            codex = root / 'codex'
            codex.mkdir()
            fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                       '[mcp_servers.aftereffects]\ncommand = "C:\\\\node.exe"\nargs = ["index.js"]\n'
                       '[mcp_servers.aftereffects.env]\nAE_MCP_EXE = "C:\\\\AfterFX.exe"\n'
                       '[projects."test"]\ntrust_level = "trusted"\n')
            (codex / 'config.toml').write_text(fixture, encoding='utf-8')
            (codex / 'AGENTS.md').write_text(
                '<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
                '<!-- ae-mcp-installer:start -->\nAE rules\n<!-- ae-mcp-installer:end -->\n',
                encoding='utf-8')
            uninstall_agent(True)
            remove_codex_server(codex, True)
            remove_tree(root / 'AEMCP', True, 'After Effects MCP runtime')
            assert stub.is_file(), 'dry-run removed agent stub'
            assert (codex / 'config.toml').read_text(encoding='utf-8') == fixture, 'dry-run modified codex config'
            uninstall_agent(False)
            remove_codex_server(codex, False)
            assert remove_tree(root / 'AEMCP', False, 'After Effects MCP runtime')
            assert not stub.exists()
            cfg = tomllib.loads((codex / 'config.toml').read_text(encoding='utf-8'))
            assert cfg['model'] == 'keep-me' and cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe'
            assert SERVER_NAME not in cfg['mcp_servers']
            agents = (codex / 'AGENTS.md').read_text(encoding='utf-8')
            assert BEGIN not in agents and 'Houdini rules' in agents
            assert not (root / 'AEMCP').exists()
            uninstall_agent(False)
            remove_codex_server(codex, False)
        finally:
            install.ae_mcp_root = orig_root
            install.server_script = orig_script
            if old_appdata is None:
                os.environ.pop('APPDATA', None)
            else:
                os.environ['APPDATA'] = old_appdata
        print('SELF TEST PASSED: dry-run no writes, agent/runtime/Codex removal, other MCP servers kept, second uninstall is idempotent.')


def main():
    parser = argparse.ArgumentParser(description='Uninstall mcp-aftereffects.')
    parser.add_argument('--dry-run', action='store_true', help='Preview the uninstall without changing files')
    parser.add_argument('--yes', action='store_true', help='Do not ask for confirmation')
    parser.add_argument('--self-test', action='store_true', help='Test uninstall logic in a temporary directory only')
    parser.add_argument('--no-pause', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if os.name != 'nt':
        raise RuntimeError('This uninstaller targets Windows.')
    print('After Effects MCP runtime:', install.runtime_dir())
    if not confirm(args.yes, args.dry_run):
        return 1
    ok = uninstall(dry=args.dry_run)
    if args.dry_run:
        print('\nDRY RUN: nothing was modified.')
        return 0
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see messages above).') +
          ' Restart After Effects and Codex. Backup .bak files were left in place.')
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        report = traceback.format_exc()
        print(report)
        try:
            with (HERE / 'uninstall.log').open('a', encoding='utf-8') as log:
                log.write(datetime.datetime.now().isoformat() + '\n' + report + '\n')
        finally:
            sys.exit(1)
