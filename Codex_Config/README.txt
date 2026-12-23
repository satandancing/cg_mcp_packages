Codex 每次打开重连 5 次（Reconnecting 1/5-5/5）修复脚本

适用系统
- Windows 10/11
- macOS
- Linux

适用客户端
- Codex Desktop / ChatGPT 桌面端中的 Codex
- Codex CLI
- 由编辑器启动的 Codex 后端

问题原因
Codex 默认优先走 WebSocket。后端进程默认读取 HTTP_PROXY / HTTPS_PROXY / ALL_PROXY，
不会稳定继承系统代理。WebSocket 失败后会重试 5 次，每次大约等待 20 秒，然后才回退到 HTTP。
因此会出现每次打开或新会话首次提问时连续显示 Reconnecting 1/5 到 5/5。

本目录综合了以下方案：
1. CSDN：在 .codex/.env 写入代理；必要时把 model_provider 切到 HTTP；或开启 TUN。
2. GitHub Gist：只更新 CODEX_HOME/.env 中的代理变量，保留其他配置，不改系统全局代理。
3. pixel-boomerang：截图/多图请求过大时压缩图片。该补丁目前只支持 Apple Silicon Mac。

推荐处理顺序
1. 先启动本机代理软件，确认 HTTP 或 Mixed 端口正在监听。
2. 运行 diagnose，查看检测到的端口和当前 .env。
3. 运行 fix，把代理写入 <CODEX_HOME>/.env。
4. 完全退出 Codex / ChatGPT（包括托盘）后重新打开。
5. 如果代理节点本身不支持 WebSocket，再使用 --http-fallback。
6. 如果是多张大图导致重连，且电脑是 Apple Silicon Mac，再考虑 pixel-boomerang。

使用方法

Windows
- 双击 diagnose.bat：只检查，不修改文件。
- 双击 fix.bat：自动检测 HTTP/Mixed 端口并写入 .env。
- 双击 rollback.bat：按提示输入 YES 后回滚。

macOS / Linux
  chmod +x diagnose.sh fix.sh rollback.sh
  ./diagnose.sh
  ./fix.sh
  ./rollback.sh

也可以直接运行 Python：
  python3 fix_reconnect.py diagnose
  python3 fix_reconnect.py fix
  python3 fix_reconnect.py rollback --yes

常用参数
  --port 7890              手动指定 HTTP 或 Mixed 端口
  --socks-port 10808       配合 --socks-all-proxy 使用
  --socks-all-proxy        按 CSDN 示例把 ALL_PROXY 写成 socks5://
  --http-fallback          额外写入 openai_http，并关闭 WebSocket
  --respect-system-proxy   额外写入 features.respect_system_proxy = true
  --dry-run                只预览，不写文件
  --force                  跳过 HTTP CONNECT 探测
  --yes                    回滚或克隆时跳过确认
  --self-test              仅在临时目录自检
  --no-pause               结束时不暂停，适合脚本调用

fix 默认写入的内容
  HTTP_PROXY=http://127.0.0.1:<PORT>
  HTTPS_PROXY=http://127.0.0.1:<PORT>
  ALL_PROXY=http://127.0.0.1:<PORT>
  NO_PROXY=localhost,127.0.0.1,::1

说明
- <PORT> 必须是本机代理软件当前的 HTTP 或 Mixed 端口，不要照抄别人的端口。
- 默认优先使用 HTTP/Mixed，因为只支持 SOCKS 的端口写成 http:// 后通常无法工作。
- 如果 .env 里已有其他配置，脚本只新增或更新代理项。
- 写入前会生成 .before-codex-reconnect-<时间>.bak 备份。
- 脚本不会修改系统全局代理，也不会强制结束 Codex 进程。
- 修改后必须完全退出并重新启动 Codex，后端才会重新读取 .env。
- CODEX_HOME 未设置时，默认使用用户目录下的 .codex。

HTTP 回退
仅在 .env 生效后仍然反复重连时使用：
  Windows: fix.bat --http-fallback
  macOS/Linux: ./fix.sh --http-fallback

该选项会在 config.toml 顶层写入：
  model_provider = "openai_http"

并追加：
  [model_providers.openai_http]
  name = "OpenAI HTTP only"
  wire_api = "responses"
  requires_openai_auth = true
  supports_websockets = false

注意：
- model_provider 必须位于所有 [表] 之前。
- 旧会话可能继续使用原来的 Provider。
- 部分桌面端版本可能隐藏推理强度选项。
- 如果当前已经配置了其他自定义 Provider，脚本会停止写入，避免覆盖。

TUN 模式
如果代理软件支持 TUN / 虚拟网卡，打开后 Codex 的直连流量也会经过代理。
这可以作为 .env 之外的补充，但仍建议保留 .env，避免后端进程漏读系统代理。

Pixel Boomerang
  python3 fix_reconnect.py pixel-boomerang

该命令只在 Apple Silicon Mac 上克隆仓库，不会自动完成编译。
Windows 和 Linux 请继续使用 .env 代理修复。
截图压缩和代理修复处理的是不同原因，Apple Silicon 上可以同时保留。

回滚
rollback 会优先恢复本工具生成的最近备份。
如果没有备份，则只删除本工具管理的代理项和 openai_http 回退配置，其他内容保留。

排错
- 端口未监听：先启动 Clash / v2rayN / Surge / mihomo 等代理软件。
- 写成了 SOCKS 端口：改用 HTTP 或 Mixed 端口。
- 修改后仍重连：确认已完全退出 Codex，而不只是关闭窗口。
- 代理软件更换端口后再次重连：重新运行 fix。
- 失败时查看本目录 fix_reconnect.log。

参考
- https://blog.csdn.net/zhou870498/article/details/160312916
- https://gist.github.com/ChenLili0501/77036afca2ace2f452ff3893471ae12c/
- https://github.com/tidego/pixel-boomerang
