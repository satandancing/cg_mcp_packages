"""Uninstall the Cinema 4D MCP Codex registration. Cinema 4D itself and its token files are left untouched."""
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
        copy = path.with_name(path.name + '.before-c4d-mcp-' + STAMP + '.bak')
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
    print('This will remove the Codex cinema4d registration and the local install record.')
    print('Cinema 4D, its MCP token, and other MCP servers are kept. Type YES to continue.')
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
        return False


def uninstall(dry=False):
    print('Cinema 4D preferences:', install.maxon_prefs_root())
    print('The Cinema 4D MCP token and Allow MCP Server setting are left unchanged.')
    print('\n== Codex configuration ==')
    remove_codex_server(install.codex_home(), dry)
    print('\n== Install record ==')
    return remove_tree(install.c4d_mcp_root(), dry, 'Cinema 4D MCP install record')


def self_test():
    with tempfile.TemporaryDirectory(prefix='c4d-mcp-uninstall-test-') as temp:
        root = Path(temp)
        prefs = root / 'Maxon' / 'Maxon Cinema 4D 2026_TESTHASH' / 'prefs' / 'mcp'
        prefs.mkdir(parents=True)
        (prefs / 'token').write_text('secret-token-xyz9\n', encoding='utf-8')
        record = root / 'C4DMCP'
        record.mkdir()
        (record / 'installed.json').write_text('{"server":"cinema4d"}\n', encoding='utf-8')
        (record / 'keep-out.txt').write_text('record\n', encoding='utf-8')
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                   '[mcp_servers.cinema4d]\nurl = "http://127.0.0.1:5556/mcp"\n'
                   'http_headers = { "Authorization" = "Bearer secret-token-xyz9" }\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture, encoding='utf-8')
        (codex / 'AGENTS.md').write_text(
            '<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
            '<!-- c4d-mcp-installer:start -->\nC4D rules\n<!-- c4d-mcp-installer:end -->\n',
            encoding='utf-8')
        remove_codex_server(codex, True)
        remove_tree(record, True, 'Cinema 4D MCP install record')
        assert (codex / 'config.toml').read_text(encoding='utf-8') == fixture, 'dry-run modified codex config'
        assert (prefs / 'token').read_text(encoding='utf-8') == 'secret-token-xyz9\n'
        remove_codex_server(codex, False)
        assert remove_tree(record, False, 'Cinema 4D MCP install record')
        cfg = tomllib.loads((codex / 'config.toml').read_text(encoding='utf-8'))
        assert cfg['model'] == 'keep-me' and cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe'
        assert SERVER_NAME not in cfg['mcp_servers']
        agents = (codex / 'AGENTS.md').read_text(encoding='utf-8')
        assert BEGIN not in agents and 'Houdini rules' in agents
        assert (prefs / 'token').read_text(encoding='utf-8') == 'secret-token-xyz9\n'
        assert not record.exists()
        remove_codex_server(codex, False)
        print('SELF TEST PASSED: dry-run no writes, Codex cinema4d removal, token file kept, other MCP servers kept, second uninstall is idempotent.')


def main():
    parser = argparse.ArgumentParser(description='Uninstall the Cinema 4D MCP Codex registration.')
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
    print('Cinema 4D MCP install record:', install.metadata_path())
    if not confirm(args.yes, args.dry_run):
        return 1
    ok = uninstall(dry=args.dry_run)
    if args.dry_run:
        print('\nDRY RUN: nothing was modified.')
        return 0
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see messages above).') +
          ' Restart Codex. Cinema 4D can keep Allow MCP Server on or off as you prefer.')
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
