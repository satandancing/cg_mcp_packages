#!/usr/bin/env python3
"""Cross-platform Codex Reconnecting 1/5-5/5 diagnose, fix, and rollback."""
from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import tomllib
import traceback
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
STAMP = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
PROXY_KEYS = ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY')
UNIX_PROXY_KEYS = ('http_proxy', 'https_proxy', 'all_proxy', 'no_proxy')
NO_PROXY_VALUE = 'localhost,127.0.0.1,::1'
HTTP_PROVIDER_ID = 'openai_http'
HTTP_PROVIDER_TABLE = (
    '[model_providers.openai_http]\n'
    'name = "OpenAI HTTP only"\n'
    'wire_api = "responses"\n'
    'requires_openai_auth = true\n'
    'supports_websockets = false\n'
)
COMMON_HTTP_PORTS = (
    7890, 7897, 7891, 10809, 10808, 1087, 20171, 20172, 2080, 6152, 8118, 8888, 9090,
)
COMMON_SOCKS_PORTS = (10808, 1080, 7891, 1086, 20170)
CLASH_PORT_KEYS = ('mixed-port', 'mixed_port', 'port', 'http-port', 'http_port')
SECRET_RE = re.compile(r'(://)([^/@:]+):([^/@]+)@')


class FixError(RuntimeError):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


def redact(value):
    text = '' if value is None else str(value)
    return SECRET_RE.sub(r'\1***:***@', text)


def say(message=''):
    print(message, flush=True)


def backup(path):
    if path.exists():
        copy = path.with_name(path.name + '.before-codex-reconnect-' + STAMP + '.bak')
        shutil.copy2(path, copy)
        say('Backup: ' + str(copy))
        return copy
    return None


def write_text(path, text, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp-' + STAMP)
    tmp.write_text(text, encoding='utf-8', newline='\n')
    os.replace(tmp, path)
    if mode is not None and os.name != 'nt':
        os.chmod(path, mode)


def find_codex_home():
    env_home = os.environ.get('CODEX_HOME', '').strip()
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / '.codex'


def parse_env(text):
    values = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        values[key] = value
    return values


def env_lookup(values, key):
    if key in values:
        return values[key]
    upper = key.upper()
    for name, value in values.items():
        if name.upper() == upper:
            return value
    return None


def render_env(original, updates):
    managed = {key.upper() for key in updates}
    seen = set()
    lines = []
    source = original.splitlines()
    for raw in source:
        stripped = raw.strip()
        if stripped and not stripped.startswith('#') and '=' in stripped:
            key = stripped.split('=', 1)[0].strip()
            if key.upper() in managed:
                canon = next(item for item in updates if item.upper() == key.upper())
                if canon not in seen:
                    lines.append(canon + '=' + updates[canon])
                    seen.add(canon)
                continue
        lines.append(raw)
    missing = [key for key in updates if key not in seen]
    if missing:
        if lines and lines[-1] != '':
            lines.append('')
        for key in missing:
            lines.append(key + '=' + updates[key])
    text = '\n'.join(lines).rstrip() + '\n'
    return text


def proxy_url(port, scheme='http', host='127.0.0.1'):
    return scheme + '://' + host + ':' + str(int(port))


def parse_proxy_endpoint(value):
    if not value:
        return None
    text = value.strip().strip('"').strip("'")
    if '://' not in text:
        text = 'http://' + text
    parsed = urlparse(text)
    host = parsed.hostname
    port = parsed.port
    if not host or not port:
        return None
    return parsed.scheme or 'http', host, int(port)


def tcp_open(host, port, timeout=0.4):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def recv_some(sock, size=256):
    sock.settimeout(1.2)
    try:
        return sock.recv(size)
    except OSError:
        return b''


def probe_http_proxy(host, port):
    try:
        with socket.create_connection((host, int(port)), timeout=1.5) as sock:
            sock.sendall(b'CONNECT chatgpt.com:443 HTTP/1.1\r\nHost: chatgpt.com:443\r\n\r\n')
            data = recv_some(sock)
        return data.startswith(b'HTTP/')
    except OSError:
        return False


def probe_socks_proxy(host, port):
    try:
        with socket.create_connection((host, int(port)), timeout=1.5) as sock:
            sock.sendall(b'\x05\x01\x00')
            data = recv_some(sock, 16)
        return len(data) >= 2 and data[0] == 5
    except OSError:
        return False


_PORT_KIND_CACHE = {}


def classify_port(host, port):
    key = (host, int(port))
    if key in _PORT_KIND_CACHE:
        return _PORT_KIND_CACHE[key]
    if not tcp_open(host, port):
        kind = 'closed'
    else:
        http_ok = probe_http_proxy(host, port)
        socks_ok = probe_socks_proxy(host, port)
        if http_ok and socks_ok:
            kind = 'mixed'
        elif http_ok:
            kind = 'http'
        elif socks_ok:
            kind = 'socks'
        else:
            kind = 'open'
    _PORT_KIND_CACHE[key] = kind
    return kind


def run_capture(args, timeout=6):
    try:
        completed = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ''
    return (completed.stdout or '') + (completed.stderr or '')


def windows_system_proxy():
    if os.name != 'nt':
        return {}
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r'Software\Microsoft\Windows\CurrentVersion\Internet Settings',
        ) as key:
            def read(name, default=None):
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return default
            return {
                'enable': int(read('ProxyEnable', 0) or 0),
                'server': str(read('ProxyServer', '') or ''),
                'pac': str(read('AutoConfigURL', '') or ''),
            }
    except OSError:
        return {}


def macos_system_proxy():
    if sys.platform != 'darwin':
        return {}
    text = run_capture(['scutil', '--proxy'])
    info = {}
    for line in text.splitlines():
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        info[key.strip()] = value.strip()
    return info


def linux_system_proxy():
    if not sys.platform.startswith('linux'):
        return {}
    mode = run_capture(['gsettings', 'get', 'org.gnome.system.proxy', 'mode']).strip().strip("'")
    host = run_capture(['gsettings', 'get', 'org.gnome.system.proxy.http', 'host']).strip().strip("'")
    port = run_capture(['gsettings', 'get', 'org.gnome.system.proxy.http', 'port']).strip()
    return {'mode': mode, 'host': host, 'port': port}


def candidate_config_files():
    home = Path.home()
    local = Path(os.environ.get('LOCALAPPDATA', str(home / 'AppData/Local')))
    roaming = Path(os.environ.get('APPDATA', str(home / 'AppData/Roaming')))
    paths = [
        home / '.config/clash/config.yaml',
        home / '.config/clash-verge/config.yaml',
        home / '.config/mihomo/config.yaml',
        home / '.config/clash.meta/config.yaml',
        roaming / 'clash/config.yaml',
        roaming / 'clash-verge/config.yaml',
        roaming / 'io.github.clash-verge-rev/config.yaml',
        roaming / 'io.github.clash-verge-rev/verge.yaml',
        roaming / 'io.github.clash-verge-rev/clash-verge.yaml',
        home / 'Library/Application Support/io.github.clash-verge-rev/config.yaml',
        home / 'Library/Application Support/clash-verge/config.yaml',
        home / 'Library/Application Support/ClashX/config.yaml',
        local / 'v2rayN/guiConfigs/guiNConfig.json',
        roaming / 'v2rayN/guiConfigs/guiNConfig.json',
        home / 'v2rayN/guiConfigs/guiNConfig.json',
        home / '.config/v2rayN/guiConfigs/guiNConfig.json',
    ]
    unique = []
    seen = set()
    for path in paths:
        resolved = str(path)
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(path)
    return unique


def ports_from_text(text):
    found = []
    for key in CLASH_PORT_KEYS:
        for match in re.finditer(r'(?im)^\s*' + re.escape(key) + r'\s*[:=]\s*(\d{2,5})\s*$', text):
            found.append(('config:' + key, int(match.group(1))))
    for match in re.finditer(r'(?i)"(?:localPort|httpPort|socksPort|mixedPort)"\s*:\s*(\d{2,5})', text):
        found.append(('config:json-port', int(match.group(1))))
    inbound = re.search(r'(?is)"inbound"\s*:\s*\[(.*?)\]', text)
    if inbound:
        for match in re.finditer(r'(?i)"localPort"\s*:\s*(\d{2,5})', inbound.group(1)):
            found.append(('config:v2ray-inbound', int(match.group(1))))
    return found


def collect_port_candidates(explicit_port=None):
    items = []

    def add(source, port, host='127.0.0.1'):
        try:
            port = int(port)
        except (TypeError, ValueError):
            return
        if 1 <= port <= 65535:
            items.append({'source': source, 'host': host, 'port': port})

    if explicit_port:
        add('cli --port', explicit_port)

    env_file_values = {}
    env_path = find_codex_home() / '.env'
    if env_path.is_file():
        env_file_values = parse_env(env_path.read_text(encoding='utf-8-sig'))
        for key in ('HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy'):
            parsed = parse_proxy_endpoint(env_lookup(env_file_values, key))
            if parsed:
                add('.env ' + key, parsed[2], parsed[1])

    for key in ('HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'https_proxy', 'http_proxy', 'all_proxy'):
        parsed = parse_proxy_endpoint(os.environ.get(key))
        if parsed:
            add('env ' + key, parsed[2], parsed[1])

    win = windows_system_proxy()
    if win.get('server'):
        server = win['server']
        if '=' in server:
            for part in server.split(';'):
                if '=' in part:
                    parsed = parse_proxy_endpoint(part.split('=', 1)[1])
                    if parsed:
                        add('windows-system-proxy', parsed[2], parsed[1])
        else:
            parsed = parse_proxy_endpoint(server)
            if parsed:
                add('windows-system-proxy', parsed[2], parsed[1])

    mac = macos_system_proxy()
    if mac.get('HTTPPort'):
        add('macos-http-proxy', mac.get('HTTPPort'), mac.get('HTTPProxy') or '127.0.0.1')
    if mac.get('HTTPSPort'):
        add('macos-https-proxy', mac.get('HTTPSPort'), mac.get('HTTPSProxy') or '127.0.0.1')
    if mac.get('SOCKSPort'):
        add('macos-socks-proxy', mac.get('SOCKSPort'), mac.get('SOCKSProxy') or '127.0.0.1')

    linux = linux_system_proxy()
    if linux.get('port') and linux.get('port') not in ('0', ''):
        add('linux-system-proxy', linux.get('port'), linux.get('host') or '127.0.0.1')

    for path in candidate_config_files():
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for source, port in ports_from_text(text):
            add(source + ' ' + path.name, port)

    for port in COMMON_HTTP_PORTS:
        add('common-http', port)
    for port in COMMON_SOCKS_PORTS:
        add('common-socks', port)
    return items


def choose_proxy(explicit_port=None, explicit_socks=None):
    ranked = []
    seen = set()
    for item in collect_port_candidates(explicit_port):
        key = (item['host'], item['port'])
        if key in seen:
            continue
        seen.add(key)
        kind = classify_port(item['host'], item['port'])
        ranked.append({**item, 'kind': kind})

    http_like = [item for item in ranked if item['kind'] in ('http', 'mixed')]
    socks_like = [item for item in ranked if item['kind'] in ('socks', 'mixed')]
    chosen = None
    if explicit_port:
        chosen = next((item for item in ranked if item['port'] == int(explicit_port)), None)
        if chosen is None or chosen['kind'] == 'closed':
            raise FixError('指定端口未在监听: ' + str(explicit_port), 4)
        if chosen['kind'] == 'socks':
            raise FixError(
                '端口 ' + str(explicit_port) + ' 只提供 SOCKS。请改用 HTTP 或 Mixed 端口。',
                4,
            )
        if chosen['kind'] == 'open':
            say('警告: 端口 ' + str(explicit_port) + ' 已监听，但未能确认它是 HTTP/Mixed 代理。')
    elif http_like:
        chosen = http_like[0]
    else:
        listening = [item for item in ranked if item['kind'] != 'closed']
        if listening:
            raise FixError(
                '发现监听端口，但没有可用的 HTTP/Mixed 代理。请用 --port 指定 HTTP 或 Mixed 端口。',
                4,
            )
        raise FixError('未检测到本机 HTTP/Mixed 代理端口。请先启动代理软件，或传入 --port。', 4)

    socks_port = None
    if explicit_socks:
        if not tcp_open('127.0.0.1', explicit_socks):
            raise FixError('指定 SOCKS 端口未在监听: ' + str(explicit_socks), 4)
        socks_port = int(explicit_socks)
    elif socks_like:
        socks_port = socks_like[0]['port']
    return chosen, socks_port, ranked


def desired_env(http_port, socks_port=None, use_socks_all_proxy=False):
    http_url = proxy_url(http_port)
    all_proxy = proxy_url(socks_port, 'socks5') if use_socks_all_proxy and socks_port else http_url
    updates = {
        'HTTP_PROXY': http_url,
        'HTTPS_PROXY': http_url,
        'ALL_PROXY': all_proxy,
        'NO_PROXY': NO_PROXY_VALUE,
    }
    if os.name != 'nt':
        updates.update({
            'http_proxy': http_url,
            'https_proxy': http_url,
            'all_proxy': all_proxy,
            'no_proxy': NO_PROXY_VALUE,
        })
    return updates


def read_config(path):
    if not path.exists():
        return ''
    return path.read_text(encoding='utf-8-sig')


def top_level_model_provider(text):
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('['):
            return None
        match = re.match(r'model_provider\s*=\s*["\']([^"\']+)["\']', line)
        if match:
            return match.group(1)
    return None


def features_flag(text, name):
    try:
        data = tomllib.loads(text) if text.strip() else {}
    except tomllib.TOMLDecodeError:
        return None
    features = data.get('features')
    if isinstance(features, dict) and name in features:
        return features[name]
    return None


def apply_http_fallback(text):
    original = text
    current = top_level_model_provider(original)
    if current and current not in ('openai', HTTP_PROVIDER_ID):
        raise FixError(
            'config.toml 已使用自定义 model_provider=' + current + '。为避免覆盖现有 Provider，已停止写入 HTTP 回退。',
            5,
        )
    lines = original.splitlines()
    replaced = False
    output = []
    in_table = False
    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith('['):
            in_table = True
        if not in_table and re.match(r'model_provider\s*=', stripped):
            output.append('model_provider = "' + HTTP_PROVIDER_ID + '"')
            replaced = True
            continue
        output.append(raw)
    if not replaced:
        output.insert(0, 'model_provider = "' + HTTP_PROVIDER_ID + '"')
        if len(output) == 1 or output[1] != '':
            output.insert(1, '')
    body = '\n'.join(output).rstrip() + '\n'
    table_re = re.compile(
        r'(?ms)^\[model_providers\.' + re.escape(HTTP_PROVIDER_ID) + r'\][^\n]*\n.*?(?=^\[|\Z)'
    )
    if table_re.search(body):
        body = table_re.sub(HTTP_PROVIDER_TABLE + '\n', body).rstrip() + '\n'
    else:
        body = body.rstrip() + '\n\n' + HTTP_PROVIDER_TABLE
    tomllib.loads(body)
    return body


def apply_respect_system_proxy(text):
    original = text if text.endswith('\n') or text == '' else text + '\n'
    try:
        data = tomllib.loads(original) if original.strip() else {}
    except tomllib.TOMLDecodeError as exc:
        raise FixError('config.toml 无法解析: ' + str(exc), 5) from exc
    features = data.get('features') if isinstance(data.get('features'), dict) else {}
    if features.get('respect_system_proxy') is True:
        return original if original.endswith('\n') or original == '' else original + '\n'
    if re.search(r'(?m)^\[features\]\s*$', original):
        if re.search(r'(?m)^respect_system_proxy\s*=', original):
            updated = re.sub(
                r'(?m)^respect_system_proxy\s*=\s*.*$',
                'respect_system_proxy = true',
                original,
                count=1,
            )
        else:
            updated = re.sub(
                r'(?m)^\[features\]\s*$',
                '[features]\nrespect_system_proxy = true',
                original,
                count=1,
            )
    else:
        updated = original.rstrip() + '\n\n[features]\nrespect_system_proxy = true\n'
    parsed = tomllib.loads(updated)
    if parsed.get('features', {}).get('respect_system_proxy') is not True:
        raise FixError('写入 respect_system_proxy 后校验失败。', 5)
    return updated if updated.endswith('\n') else updated + '\n'


def remove_http_fallback(text):
    lines = []
    in_table = False
    skipping = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith('['):
            in_table = True
            skipping = stripped == '[model_providers.' + HTTP_PROVIDER_ID + ']'
            if skipping:
                continue
        if skipping:
            continue
        if not in_table and re.match(r'model_provider\s*=\s*["\']' + HTTP_PROVIDER_ID + r'["\']', stripped):
            continue
        lines.append(raw)
    body = '\n'.join(lines).strip() + ('\n' if text.strip() else '')
    if body.strip():
        tomllib.loads(body)
    return body


def codex_processes():
    names = []
    if os.name == 'nt':
        text = run_capture(['tasklist', '/FO', 'CSV', '/NH'])
        for line in text.splitlines():
            lower = line.lower()
            if 'codex' in lower or 'chatgpt' in lower:
                names.append(line.split(',')[0].strip('"'))
    else:
        text = run_capture(['ps', '-ax', '-o', 'comm='])
        for line in text.splitlines():
            lower = line.lower()
            if 'codex' in lower or 'chatgpt' in lower:
                names.append(line.strip())
    unique = []
    for name in names:
        if name and name not in unique:
            unique.append(name)
    return unique


def recent_reconnect_hints(codex_home):
    hints = []
    log_dir = codex_home / 'log'
    files = []
    if log_dir.is_dir():
        files.extend(sorted(log_dir.glob('*.log'), key=lambda p: p.stat().st_mtime, reverse=True)[:5])
    sandbox = codex_home / '.sandbox'
    if sandbox.is_dir():
        files.extend(sorted(sandbox.glob('sandbox*.log'), key=lambda p: p.stat().st_mtime, reverse=True)[:2])
    pattern = re.compile(r'Reconnecting|falling back to HTTP|stream disconnected', re.I)
    for path in files:
        try:
            text = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        matches = pattern.findall(text)
        if matches:
            hints.append(path.name + ': ' + str(len(matches)) + ' 条相关记录')
    return hints


def pixel_boomerang_status():
    machine = platform.machine().lower()
    apple_silicon = sys.platform == 'darwin' and machine in ('arm64', 'aarch64')
    repo = Path.home() / '.local/share/pixel-boomerang'
    return {
        'apple_silicon': apple_silicon,
        'supported': apple_silicon,
        'repo': repo,
        'cloned': repo.is_dir(),
        'launcher': (repo / 'boomerang').is_file(),
    }


def print_proxy_table(ranked):
    say('候选代理端口:')
    shown = 0
    for item in ranked:
        if item['kind'] == 'closed' and not item['source'].startswith(('cli', '.env', 'windows', 'macos', 'linux', 'config', 'env')):
            continue
        say(
            '  - {host}:{port}  {kind:<6}  {source}'.format(
                host=item['host'], port=item['port'], kind=item['kind'], source=item['source']
            )
        )
        shown += 1
        if shown >= 16:
            break
    if shown == 0:
        say('  - 没有发现正在监听的候选端口')


def diagnose(args):
    home = find_codex_home()
    env_path = home / '.env'
    config_path = home / 'config.toml'
    say('系统: ' + platform.system() + ' ' + platform.release() + ' / ' + platform.machine())
    say('CODEX_HOME: ' + str(home))
    say('config.toml: ' + ('存在' if config_path.is_file() else '缺失'))
    say('.env: ' + ('存在' if env_path.is_file() else '缺失'))

    values = parse_env(env_path.read_text(encoding='utf-8-sig')) if env_path.is_file() else {}
    say('当前 .env 代理项:')
    missing = False
    for key in PROXY_KEYS:
        value = env_lookup(values, key)
        if value:
            say('  ' + key + '=' + redact(value))
        else:
            say('  ' + key + ' = (未设置)')
            if key in ('HTTP_PROXY', 'HTTPS_PROXY'):
                missing = True

    config_text = read_config(config_path)
    provider = top_level_model_provider(config_text) or 'openai(默认)'
    say('model_provider: ' + provider)
    flag = features_flag(config_text, 'respect_system_proxy')
    say('features.respect_system_proxy: ' + ('未设置' if flag is None else str(flag)))

    win = windows_system_proxy()
    if win:
        say(
            'Windows 系统代理: enable={enable} server={server} pac={pac}'.format(
                enable=win.get('enable'),
                server=redact(win.get('server') or '(空)'),
                pac=win.get('pac') or '(空)',
            )
        )
    mac = macos_system_proxy()
    if mac:
        say(
            'macOS 系统代理: HTTP={http}:{http_port} HTTPS={https}:{https_port}'.format(
                http=mac.get('HTTPEnable', '?'),
                http_port=(mac.get('HTTPProxy') or '') + ':' + (mac.get('HTTPPort') or ''),
                https=mac.get('HTTPSEnable', '?'),
                https_port=(mac.get('HTTPSProxy') or '') + ':' + (mac.get('HTTPSPort') or ''),
            )
        )

    ranked = []
    chosen = None
    error = None
    say('正在检测本机代理端口...')
    try:
        chosen, socks_port, ranked = choose_proxy(args.port, args.socks_port)
    except FixError as exc:
        error = exc
        ranked = []
        seen = set()
        for item in collect_port_candidates(args.port):
            key = (item['host'], item['port'])
            if key in seen:
                continue
            seen.add(key)
            ranked.append({**item, 'kind': classify_port(item['host'], item['port'])})
        socks_port = None
    print_proxy_table(ranked)
    if chosen:
        say(
            '建议使用: {host}:{port} ({kind}, 来源 {source})'.format(**chosen)
        )
        if socks_port:
            say('检测到 SOCKS 端口: ' + str(socks_port) + '（默认 ALL_PROXY 仍使用 HTTP/Mixed）')
        connect_ok = probe_http_proxy(chosen['host'], chosen['port'])
        say('HTTP CONNECT chatgpt.com:443: ' + ('成功' if connect_ok else '未确认'))
    elif error:
        say('代理检测: ' + str(error))

    processes = codex_processes()
    say('Codex/ChatGPT 相关进程: ' + (', '.join(processes) if processes else '未发现'))
    hints = recent_reconnect_hints(home)
    if hints:
        say('近期日志线索:')
        for hint in hints:
            say('  - ' + hint)

    boom = pixel_boomerang_status()
    if boom['supported']:
        say(
            'Pixel Boomerang: 当前是 Apple Silicon Mac，可用于截图过大导致的重连。仓库'
            + ('已存在' if boom['cloned'] else '尚未克隆')
        )
    else:
        say('Pixel Boomerang: 仅支持 Apple Silicon Mac；当前系统请优先使用 .env 代理修复。')

    say('')
    if missing:
        say('结论: Codex 后端很可能没有拿到代理环境变量。建议运行 fix 写入 <CODEX_HOME>/.env。')
        return 1
    if not env_lookup(values, 'NO_PROXY'):
        say('提示: 建议补上 NO_PROXY=localhost,127.0.0.1,::1，避免本机 MCP 服务被转发到代理。')
    if chosen:
        current = parse_proxy_endpoint(env_lookup(values, 'HTTPS_PROXY') or env_lookup(values, 'HTTP_PROXY'))
        if current and current[2] != chosen['port']:
            say('结论: .env 中的代理端口与当前可用端口不一致，建议重新运行 fix。')
            return 1
        if current and not tcp_open(current[1], current[2]):
            say('结论: .env 指向的代理端口当前未监听。请先启动代理软件。')
            return 1
    say('结论: 基础代理配置已存在。若仍出现 Reconnecting 1/5-5/5，请完全退出 Codex 后重开，或改用 --http-fallback。')
    return 0


def apply_fix(args):
    home = find_codex_home()
    env_path = home / '.env'
    config_path = home / 'config.toml'
    say('正在检测本机代理端口...')
    chosen, socks_port, ranked = choose_proxy(args.port, args.socks_port)
    print_proxy_table(ranked)
    say(
        '将使用 HTTP/Mixed 代理 {host}:{port} ({kind}, 来源 {source})'.format(**chosen)
    )
    if not probe_http_proxy(chosen['host'], chosen['port']) and not args.force:
        raise FixError(
            '该端口未能完成 HTTP CONNECT 探测。确认代理可用后重试，或传入 --force。',
            4,
        )

    updates = desired_env(chosen['port'], socks_port, args.socks_all_proxy)
    if chosen['host'] not in ('127.0.0.1', 'localhost', '::1'):
        http_url = proxy_url(chosen['port'], 'http', chosen['host'])
        updates['HTTP_PROXY'] = http_url
        updates['HTTPS_PROXY'] = http_url
        if not args.socks_all_proxy:
            updates['ALL_PROXY'] = http_url
        if os.name != 'nt':
            updates['http_proxy'] = http_url
            updates['https_proxy'] = http_url
            if not args.socks_all_proxy:
                updates['all_proxy'] = http_url
    original_env = env_path.read_text(encoding='utf-8-sig') if env_path.is_file() else ''
    new_env = render_env(original_env, updates)
    config_text = read_config(config_path)
    new_config = config_text
    if args.http_fallback:
        new_config = apply_http_fallback(new_config)
    if args.respect_system_proxy:
        new_config = apply_respect_system_proxy(new_config)
    config_changed = bool(args.http_fallback or args.respect_system_proxy) and new_config != config_text

    say('目标 .env: ' + str(env_path))
    for key in PROXY_KEYS:
        say('  ' + key + '=' + updates[key])
    if args.http_fallback:
        say('将写入 HTTP 回退 Provider: model_provider = "openai_http"')
        say('注意: 该选项可能影响桌面端推理强度选项，且旧会话不一定立刻切换。')
    if args.respect_system_proxy:
        say('将写入 [features] respect_system_proxy = true')

    if args.dry_run:
        say('DRY RUN: 未写入任何文件。')
        return 0

    home.mkdir(parents=True, exist_ok=True)
    if new_env != original_env:
        backup(env_path)
        write_text(env_path, new_env, 0o600)
        say('已更新: ' + str(env_path))
    else:
        say('.env 已是目标配置，无需改写。')

    if config_changed:
        backup(config_path)
        write_text(config_path, new_config if new_config.endswith('\n') else new_config + '\n')
        say('已更新: ' + str(config_path))

    processes = codex_processes()
    say('')
    say('SUCCESS')
    say('请完全退出 Codex / ChatGPT 桌面端（包括托盘）后重新打开。')
    if processes:
        say('当前仍在运行: ' + ', '.join(processes))
    say('本脚本不会强制结束这些进程，也不会修改系统全局代理。')
    return 0


def rollback(args):
    home = find_codex_home()
    env_path = home / '.env'
    config_path = home / 'config.toml'
    env_baks = sorted(home.glob('.env.before-codex-reconnect-*.bak'))
    config_baks = sorted(home.glob('config.toml.before-codex-reconnect-*.bak'))
    if not env_baks and not config_baks and not env_path.exists():
        raise FixError('没有找到可回滚的备份，也没有 .env。', 3)

    say('将回滚 Codex 重连修复写入的内容。')
    if env_baks:
        say('最近 .env 备份: ' + env_baks[-1].name)
    if config_baks:
        say('最近 config.toml 备份: ' + config_baks[-1].name)
    if args.dry_run:
        say('DRY RUN: 未写入任何文件。')
        return 0
    if not args.yes:
        answer = input('输入 YES 继续回滚: ').strip()
        if answer != 'YES':
            say('已取消。')
            return 1

    if env_baks:
        backup(env_path)
        shutil.copy2(env_baks[-1], env_path)
        say('已恢复: ' + str(env_path))
    elif env_path.is_file():
        original = env_path.read_text(encoding='utf-8-sig')
        managed = {key.upper() for key in PROXY_KEYS + UNIX_PROXY_KEYS}
        kept = []
        for raw in original.splitlines():
            stripped = raw.strip()
            if stripped and not stripped.startswith('#') and '=' in stripped:
                key = stripped.split('=', 1)[0].strip()
                if key.upper() in managed:
                    continue
            kept.append(raw)
        backup(env_path)
        text = '\n'.join(kept).rstrip()
        if text:
            write_text(env_path, text + '\n', 0o600)
            say('已从 .env 移除代理项，其他配置保留。')
        else:
            env_path.unlink()
            say('已删除仅包含代理项的 .env。')

    if config_baks:
        backup(config_path)
        shutil.copy2(config_baks[-1], config_path)
        say('已恢复: ' + str(config_path))
    elif config_path.is_file():
        original = read_config(config_path)
        updated = original
        if top_level_model_provider(original) == HTTP_PROVIDER_ID:
            updated = remove_http_fallback(updated)
        if features_flag(updated, 'respect_system_proxy') is True:
            updated = re.sub(r'(?m)^respect_system_proxy\s*=\s*true\s*\n?', '', updated)
        if updated != original:
            backup(config_path)
            write_text(config_path, updated if updated.endswith('\n') else updated + '\n')
            say('已从 config.toml 移除本工具写入的 HTTP 回退 / respect_system_proxy。')

    say('SUCCESS')
    say('请完全退出并重新打开 Codex。')
    return 0


def pixel_boomerang(args):
    status = pixel_boomerang_status()
    say('Pixel Boomerang 用于截图/多图请求过大导致的 Reconnecting。')
    say('参考: https://github.com/tidego/pixel-boomerang')
    if not status['supported']:
        say('当前系统不是 Apple Silicon Mac，官方构建脚本不支持 Windows / Linux / Intel Mac。')
        say('请使用本目录的 fix 命令写入 .env 代理；若节点不支持 WebSocket，再追加 --http-fallback。')
        return 2
    say('检测到 Apple Silicon Mac。')
    say('该补丁需要 Git、CMake、Node.js、Python 3.14、uv，以及至少 9 GiB 可用空间。')
    say('它会编译第三方 Codex 源码补丁，默认不会自动执行完整构建。')
    repo = status['repo']
    if args.dry_run:
        say('DRY RUN: 将检查/克隆到 ' + str(repo))
        return 0
    if not status['cloned']:
        if not args.yes:
            answer = input('输入 YES 克隆 pixel-boomerang 到 ' + str(repo) + ': ').strip()
            if answer != 'YES':
                say('已取消。')
                return 1
        repo.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ['git', 'clone', 'https://github.com/tidego/pixel-boomerang.git', str(repo)],
            check=True,
        )
    else:
        say('仓库已存在: ' + str(repo))
    say('下一步请在仓库目录执行:')
    say('  ./boomerang build && ./boomerang status')
    say('终端使用: ~/.local/share/pixel-boomerang/boomerang run')
    say('完成后仍建议保留 .env 代理配置，两者处理的是不同原因。')
    return 0


def self_test():
    with tempfile.TemporaryDirectory(prefix='codex-reconnect-test-') as temp:
        root = Path(temp)
        home = root / 'codex-home'
        home.mkdir()
        env_path = home / '.env'
        config_path = home / 'config.toml'
        env_path.write_text('KEEP_ME=1\nHTTP_PROXY="http://127.0.0.1:1"\n', encoding='utf-8')
        config_path.write_text(
            'model = "keep-me"\n[mcp_servers.other]\ncommand = "other"\n',
            encoding='utf-8',
        )
        os.environ['CODEX_HOME'] = str(home)
        updates = desired_env(7890)
        new_env = render_env(env_path.read_text(encoding='utf-8'), updates)
        env_path.write_text(new_env, encoding='utf-8')
        parsed = parse_env(env_path.read_text(encoding='utf-8'))
        assert parsed['KEEP_ME'] == '1'
        assert parsed['HTTP_PROXY'] == 'http://127.0.0.1:7890'
        assert parsed['HTTPS_PROXY'] == 'http://127.0.0.1:7890'
        assert parsed['NO_PROXY'] == NO_PROXY_VALUE
        again = render_env(env_path.read_text(encoding='utf-8'), updates)
        assert again == env_path.read_text(encoding='utf-8')
        fallback = apply_http_fallback(config_path.read_text(encoding='utf-8'))
        data = tomllib.loads(fallback)
        assert data['model'] == 'keep-me'
        assert data['model_provider'] == HTTP_PROVIDER_ID
        assert data['mcp_servers']['other']['command'] == 'other'
        assert data['model_providers'][HTTP_PROVIDER_ID]['supports_websockets'] is False
        flagged = apply_respect_system_proxy(fallback)
        flagged_data = tomllib.loads(flagged)
        assert flagged_data['features']['respect_system_proxy'] is True
        restored = remove_http_fallback(flagged)
        restored_data = tomllib.loads(restored)
        assert 'model_provider' not in restored_data
        assert restored_data['model'] == 'keep-me'
        try:
            apply_http_fallback('model_provider = "custom"\n')
            raise AssertionError('custom provider should be rejected')
        except FixError:
            pass
        say('SELF TEST PASSED: env merge, idempotent rewrite, HTTP fallback, feature flag, rollback helpers.')
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description='Diagnose and fix Codex Reconnecting 1/5-5/5.')
    parser.add_argument('command', nargs='?', default='fix', choices=('diagnose', 'fix', 'rollback', 'pixel-boomerang'))
    parser.add_argument('--port', type=int, help='Local HTTP or Mixed proxy port')
    parser.add_argument('--socks-port', type=int, help='Optional SOCKS port used only with --socks-all-proxy')
    parser.add_argument('--socks-all-proxy', action='store_true', help='Set ALL_PROXY to socks5:// like the CSDN example')
    parser.add_argument('--http-fallback', action='store_true', help='Also write openai_http provider with supports_websockets=false')
    parser.add_argument('--respect-system-proxy', action='store_true', help='Also set features.respect_system_proxy=true')
    parser.add_argument('--dry-run', action='store_true', help='Preview changes without writing files')
    parser.add_argument('--force', action='store_true', help='Skip HTTP CONNECT probe')
    parser.add_argument('--yes', action='store_true', help='Skip confirmation prompts')
    parser.add_argument('--self-test', action='store_true', help='Run logic tests in a temporary directory')
    parser.add_argument('--no-pause', action='store_true', help='Accepted for launcher compatibility')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if sys.version_info < (3, 11):
        raise FixError('需要 Python 3.11+。', 1)
    if args.command == 'diagnose':
        return diagnose(args)
    if args.command == 'fix':
        return apply_fix(args)
    if args.command == 'rollback':
        return rollback(args)
    if args.command == 'pixel-boomerang':
        return pixel_boomerang(args)
    raise FixError('未知命令', 1)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except FixError as exc:
        say('ERROR: ' + str(exc))
        sys.exit(exc.code)
    except Exception:
        report = traceback.format_exc()
        say(report)
        try:
            with (HERE / 'fix_reconnect.log').open('a', encoding='utf-8') as log:
                log.write(report)
        finally:
            sys.exit(1)
