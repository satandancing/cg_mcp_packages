"""Portable, user-scoped Windows Houdini MCP installer."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib
import traceback

HERE = Path(__file__).resolve().parent
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
RULES = '''
## Houdini MCP workflow (portable installer)
For every Houdini task, first call get_houdini_connection_status. Reuse an existing GUI session serving MCP; explicitly connect_houdini to the selected port and confirm get_scene_info before modifying it. Preserve existing scene contents, including untitled scenes. When multiple sessions exist, prefer the user-specified HIP or the session already used for this task; if ambiguous, ask which HIP/port to use instead of choosing by lowest port. If no existing MCP session is reachable, call start_houdini(gui=False), create in the background, validate and save a separate HIP under the current task outputs directory. An open process without a reachable MCP service is not a connected scene. Save results as a separate copy unless the user requests overwriting. Never discard unsaved work or close user-owned Houdini sessions. For headless sessions validate geometry/volumes and sequential frames; use offline rendering instead of UI screenshots. All scene edits and saves should use Houdini MCP.
'''

def backup(path):
    if path.exists():
        copy = path.with_name(path.name + '.before-houdini-mcp-' + STAMP + '.bak')
        shutil.copy2(path, copy)
        print('Backup:', copy)

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    backup(path)
    path.write_text(text, encoding='utf-8')

def version(path):
    match = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', path.name)
    return tuple(map(int, match.groups(default='0'))) if match else (0,0,0)

def detect_houdini():
    roots = [Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Side Effects Software']
    if os.environ.get('HFS'):
        roots.append(Path(os.environ['HFS']).parent)
    installs = {p.resolve() for root in roots if root.is_dir() for p in root.glob('Houdini *')
                if (p/'bin/hython.exe').is_file() and version(p) >= (20,5,0)}
    return sorted(installs, key=version, reverse=True)

def documents(home):
    paths = {home/'Documents'}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
            paths.add(Path(os.path.expandvars(winreg.QueryValueEx(key, 'Personal')[0])))
    except (ImportError, OSError):
        pass
    return paths

def configure(plugin, python, prefs, codex_home, hython):
    # Apply file events to each shipped Python ABI, not only this machine's ABI.
    local_hook = plugin/'scripts/python/fxhoudinimcp_server/local_autostart.py'
    backup(local_hook)
    shutil.copy2(HERE/'local_autostart.py', local_hook)
    hook = '\n# Portable installer: auto-start after File > New/Open\nfrom fxhoudinimcp_server import local_autostart\nlocal_autostart.install()\n'
    for directory in plugin.glob('python*libs'):
        ready = directory/'uiready.py'
        if ready.exists() and 'local_autostart.install()' not in ready.read_text(encoding='utf-8'):
            write(ready, ready.read_text(encoding='utf-8') + hook)
    from fxhoudinimcp.houdini_package import package_json
    for pref in prefs:
        target = pref/'packages/fxhoudinimcp.json'
        existing = {}
        if target.exists():
            for item in json.loads(target.read_text(encoding='utf-8-sig')).get('env', []):
                existing.update(item)
        existing.update(FXHOUDINIMCP_AUTOSTART='1', FXHOUDINIMCP_BIND='127.0.0.1')
        write(target, package_json(plugin, existing))
        print('Houdini package:', target)
    target = codex_home/'config.toml'
    old = target.read_text(encoding='utf-8-sig') if target.exists() else ''
    tomllib.loads(old)
    # Replace only our server's tables; preserve all other settings verbatim.
    pattern = r'(?ms)^\[mcp_servers\.fxhoudini(?:\.[^\]\r\n]+)?\][^\r\n]*\r?\n.*?(?=^\[|\Z)'
    new = re.sub(pattern, '', old).rstrip() + '\n\n[mcp_servers.fxhoudini]\n'
    quote = json.dumps
    new += 'command = ' + quote(str(python)) + '\nargs = ["-m", "fxhoudinimcp"]\nstartup_timeout_sec = 60\ntool_timeout_sec = 180\n'
    new += '\n[mcp_servers.fxhoudini.env]\nHYTHON = ' + quote(str(hython)) + '\n'
    tomllib.loads(new)
    write(target, new)
    agents = codex_home/'AGENTS.md'
    text = agents.read_text(encoding='utf-8-sig') if agents.exists() else ''
    begin, end = '<!-- houdini-mcp-installer:start -->', '<!-- houdini-mcp-installer:end -->'
    text = re.sub(re.escape(begin)+r'.*?'+re.escape(end), '', text, flags=re.S).rstrip()
    write(agents, text + '\n\n' + begin + '\n' + RULES + '\n' + end + '\n')
    print('Codex config:', target)

def run(args):
    print('Running:', ' '.join(map(str,args)))
    subprocess.run(list(map(str,args)), check=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--self-test', action='store_true', help='Test config generation in a temporary directory only')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if os.name != 'nt':
        raise RuntimeError('This installer targets Windows.')
    installs = detect_houdini()
    if not installs:
        raise RuntimeError('No Houdini 20.5+ found under Program Files/Side Effects Software. Set HFS to your custom Houdini install and retry.')
    home = Path.home()
    runtime = Path(os.environ.get('LOCALAPPDATA', str(home/'AppData/Local')))/'HoudiniMCP/runtime'
    python = runtime/'Scripts/python.exe'
    if not python.exists():
        run([sys.executable, '-m', 'venv', runtime])
    # Always fetch the newest fxhoudinimcp release from PyPI; --upgrade also
    # upgrades an already-installed older runtime. mcp is left to fxhoudinimcp's
    # own dependency constraint (mcp<3,>=1.21.1) and upgraded when required.
    command = [python, '-m', 'pip', 'install', '--upgrade', '--timeout', '25', '--retries', '1', 'fxhoudinimcp']
    wheels = HERE/'wheels'
    if os.environ.get('FXHOUDINIMCP_OFFLINE') == '1':
        if not wheels.is_dir():
            raise RuntimeError('FXHOUDINIMCP_OFFLINE=1 but no bundled wheels folder found: ' + str(wheels))
        print('Offline mode: installing from bundled wheels', wheels)
        run(command + ['--no-index', '--find-links', wheels])
        command = None
    if command is not None:
        try:
            run(command + ['--index-url', 'https://pypi.org/simple'])
        except subprocess.CalledProcessError:
            print('Retrying using the Tsinghua PyPI mirror...')
            try:
                run(command + ['--index-url', 'https://pypi.tuna.tsinghua.edu.cn/simple'])
            except subprocess.CalledProcessError:
                if not wheels.is_dir():
                    raise
                print('Network install failed; falling back to bundled wheels', wheels)
                run(command + ['--no-index', '--find-links', wheels])
    run([python, '-c', 'import importlib.metadata as m; print("Installed fxhoudinimcp", m.version("fxhoudinimcp"), "/ mcp", m.version("mcp"))'])
    # Run configuration under the actual runtime that owns the plugin.
    run([python, HERE/'configure_runtime.py', *map(str, installs)])
    run([python, '-m', 'pip', 'check'])
    run([python, '-c', 'from fxhoudinimcp.server import mcp; from fxhoudinimcp import tools; print("MCP runtime imports OK")'])
    print('\nSUCCESS. Restart Houdini and Codex. Houdini should show an MCP menu.')
    print('Runtime:', runtime)
    print('Keep this runtime directory; you can move/delete the extracted installer after setup.')

def self_test():
    import tempfile
    with tempfile.TemporaryDirectory(prefix='houdini-mcp-installer-test-') as temp:
        root = Path(temp)
        plugin = root/'plugin'
        (plugin/'scripts/python/fxhoudinimcp_server').mkdir(parents=True)
        (plugin/'python3.11libs').mkdir()
        (plugin/'python3.11libs/uiready.py').write_text('# test\n')
        codex = root/'codex'
        codex.mkdir()
        fixture = 'model = "keep-me"\n[mcp_servers.other]\ncommand = "other"\n[mcp_servers.fxhoudini]\ncommand = "old"\n[mcp_servers.fxhoudini.env]\nHYTHON = "old"\n[projects."test"]\ntrust_level = "trusted"\n'
        (codex/'config.toml').write_text(fixture)
        (codex/'AGENTS.md').write_text('Keep existing instructions.\n')
        for _ in range(2):
            configure(plugin, root/'runtime/Scripts/python.exe', [root/'Documents/houdini21.0'], codex, root/'Houdini/bin/hython.exe')
        config = tomllib.loads((codex/'config.toml').read_text())
        assert config['model']=='keep-me' and config['mcp_servers']['other']['command']=='other'
        assert config['projects']['test']['trust_level']=='trusted'
        assert config['mcp_servers']['fxhoudini']['command']==str(root/'runtime/Scripts/python.exe')
        assert (codex/'AGENTS.md').read_text().count('<!-- houdini-mcp-installer:start -->')==1
        assert 'Keep existing instructions.' in (codex/'AGENTS.md').read_text()
        assert (plugin/'python3.11libs/uiready.py').read_text().count('local_autostart.install()')==1
        assert list(codex.glob('*.bak'))
        package = json.loads((root/'Documents/houdini21.0/packages/fxhoudinimcp.json').read_text())
        assert any(x.get('FXHOUDINIMCP_AUTOSTART')=='1' for x in package['env'])
        print('SELF TEST PASSED: paths, backup, repeat install, config preservation, hooks, workflow rules.')

if __name__ == '__main__':
    try:
        main()
    except Exception:
        report = traceback.format_exc()
        print(report)
        try:
            with (HERE/'install.log').open('a',encoding='utf-8') as log:
                log.write(report)
        finally:
            sys.exit(1)
