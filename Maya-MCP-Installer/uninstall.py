"""Uninstall MayaMCP: userSetup.py hooks, Codex registration, source tree, and runtime."""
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
HOOK_BEGIN = install.HOOK_BEGIN


def backup(path, dry=False):
    if path.exists():
        copy = path.with_name(path.name + '.before-maya-mcp-' + STAMP + '.bak')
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
    print('This will remove the Maya MCP runtime/source, userSetup.py hooks, and the Codex maya registration.')
    print('Other MCP servers and your own userSetup.py code are kept. Type YES to continue.')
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


def existing_hook_targets():
    """Only existing userSetup.py files, so uninstall never creates Maya folders."""
    found = []
    for label, target in install.hook_targets():
        if target.is_file():
            found.append((label, target))
    return found


def remove_hooks(targets, dry):
    if not targets:
        print('  No Maya userSetup.py files found.')
        return True
    ok = True
    for label, target in targets:
        raw = target.read_bytes()
        bom = raw.startswith(b'\xef\xbb\xbf')
        try:
            old = raw[3:].decode('utf-8') if bom else raw.decode('utf-8')
            enc = 'utf-8'
        except UnicodeDecodeError:
            old, enc, bom = raw.decode('mbcs', errors='replace'), 'mbcs', False
        if HOOK_BEGIN not in old and install.HOOK_END not in old:
            print('  OK (hook absent):', label, target)
            continue
        new = install.strip_hook(old)
        print('  ' + ('[dry-run] would remove hook from: ' if dry else 'Remove hook from: ') + label, target)
        if dry:
            continue
        try:
            backup(target, dry)
            if new.strip():
                data = new.encode(enc)
                target.write_bytes((b'\xef\xbb\xbf' + data) if bom else data)
            else:
                target.unlink()
                print('  Removed empty userSetup.py created for the hook:', target)
        except OSError as e:
            print('  WARNING: could not update', target, '-', e)
            ok = False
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
        print('           Close Maya and Codex/MCP clients, then run uninstall.bat again.')
        return False


def uninstall(dry=False):
    targets = existing_hook_targets()
    print('Maya user folder:', install.maya_user_base())
    print('\n== Maya command port hook (userSetup.py) ==')
    ok = remove_hooks(targets, dry)
    print('\n== Codex configuration ==')
    remove_codex_server(install.codex_home(), dry)
    print('\n== Runtime and source ==')
    ok &= remove_tree(install.maya_mcp_root(), dry, 'Maya MCP files')
    return ok


def self_test():
    with tempfile.TemporaryDirectory(prefix='maya-mcp-uninstall-test-') as temp:
        root = Path(temp)
        user = '# my own setup\nimport maya.cmds as cmds\ncmds.currentUnit(time="film")\n'
        s2024 = root / 'maya/2024/scripts'
        s2024.mkdir(parents=True)
        hooked = install.merged_usersetup(user)
        (s2024 / 'userSetup.py').write_text(hooked, encoding='utf-8')
        s2025 = root / 'maya/2025/scripts'
        s2025.mkdir(parents=True)
        (s2025 / 'userSetup.py').write_text(install.hook_block(), encoding='utf-8')
        runtime = root / 'MayaMCP' / 'runtime'
        runtime.mkdir(parents=True)
        (runtime / 'marker.txt').write_text('runtime\n', encoding='utf-8')
        (root / 'MayaMCP' / 'app').mkdir()
        (root / 'MayaMCP' / 'installed.json').write_text('{}\n', encoding='utf-8')
        targets = [('Maya 2025', s2025 / 'userSetup.py'), ('Maya 2024', s2024 / 'userSetup.py')]
        codex = root / 'codex'
        codex.mkdir()
        fixture = ('model = "keep-me"\n[mcp_servers.fxhoudini]\ncommand = "C:\\\\fx\\\\python.exe"\n'
                   '[mcp_servers.maya]\ncommand = "m"\nargs = ["maya_mcp_server.py"]\n'
                   '[projects."test"]\ntrust_level = "trusted"\n')
        (codex / 'config.toml').write_text(fixture, encoding='utf-8')
        (codex / 'AGENTS.md').write_text(
            '<!-- houdini-mcp-installer:start -->\nHoudini rules\n<!-- houdini-mcp-installer:end -->\n'
            '<!-- maya-mcp-installer:start -->\nMaya rules\n<!-- maya-mcp-installer:end -->\n',
            encoding='utf-8')
        remove_hooks(targets, True)
        remove_codex_server(codex, True)
        remove_tree(root / 'MayaMCP', True, 'Maya MCP files')
        assert (s2024 / 'userSetup.py').read_text(encoding='utf-8') == hooked, 'dry-run modified userSetup'
        assert (codex / 'config.toml').read_text(encoding='utf-8') == fixture, 'dry-run modified codex config'
        remove_hooks(targets, False)
        remove_codex_server(codex, False)
        assert remove_tree(root / 'MayaMCP', False, 'Maya MCP files')
        text = (s2024 / 'userSetup.py').read_text(encoding='utf-8')
        assert text == user or text.rstrip() == user.rstrip()
        assert HOOK_BEGIN not in text
        assert not (s2025 / 'userSetup.py').exists(), 'hook-only userSetup.py should be removed'
        cfg = tomllib.loads((codex / 'config.toml').read_text(encoding='utf-8'))
        assert cfg['model'] == 'keep-me' and cfg['mcp_servers']['fxhoudini']['command'] == 'C:\\fx\\python.exe'
        assert SERVER_NAME not in cfg['mcp_servers']
        agents = (codex / 'AGENTS.md').read_text(encoding='utf-8')
        assert BEGIN not in agents and 'Houdini rules' in agents
        assert not (root / 'MayaMCP').exists()
        remove_hooks([('Maya 2024', s2024 / 'userSetup.py')], False)
        remove_codex_server(codex, False)
        print('SELF TEST PASSED: dry-run no writes, hook/runtime/Codex removal, userSetup.py user code kept, second uninstall is idempotent.')


def main():
    parser = argparse.ArgumentParser(description='Uninstall MayaMCP.')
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
    print('Maya MCP root:', install.maya_mcp_root())
    if not confirm(args.yes, args.dry_run):
        return 1
    ok = uninstall(dry=args.dry_run)
    if args.dry_run:
        print('\nDRY RUN: nothing was modified.')
        return 0
    print('\n' + ('SUCCESS.' if ok else 'FINISHED WITH WARNINGS (see messages above).') +
          ' Restart Maya and Codex. Backup .bak files were left in place.')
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
