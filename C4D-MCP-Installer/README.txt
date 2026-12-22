Cinema 4D MCP 一键配置包（Windows 64 位）—— Maxon 内置 Cinema 4D MCP Server

使用方法
1. 将本文件夹完整复制/解压到任意本地目录。
2. 目标电脑需先安装 Cinema 4D 2026.4 或更高版本（完整应用程序，不是 Commandline / Team Render / c4dpy / Lite），
   以及独立 Python 3.11+（仅用于运行本配置脚本，不会另外安装 MCP 运行环境）。
   Python 下载：https://www.python.org/downloads/windows/
3. 先启动一次 Cinema 4D，让它生成 MCP 访问令牌（首选项文件夹 prefs\mcp\token）。
4. 双击 install.bat，等待 SUCCESS。通常不需要管理员权限。
5. 在 Cinema 4D 中打开 编辑 > 首选项 > MCP，勾选 Allow MCP Server，并确认安全提示。
   也可在扩展菜单或 Commander 中执行 Start MCP Server。服务器默认关闭。
6. 完全退出并重开 Codex（包括后台进程）。启动顺序必须是：先开 Cinema 4D 并启用 MCP，再开 Codex。
7. 双击 check_connection.bat 验证实际 MCP 握手；此检查不修改场景。

与其他安装包的区别
- Cinema 4D MCP Server 由 Maxon 内置在 Cinema 4D 中，不需要从 PyPI / GitHub 安装插件或独立 runtime。
- 官方说明：https://www.maxon.net/en/cinema-4d/features/mcp-server
- 发布说明：https://www.maxon.net/en/article/maxon-adds-support-for-cinema-4d-mcp-server
- 服务地址默认是 http://127.0.0.1:5556/mcp ，使用 Bearer Token 认证。
- Codex 通过 HTTP 直接连接 Cinema 4D；本安装包把该入口写入 Codex 的 config.toml。
- Cinema 4D 自己的 Update Selected Client 也可以写入 Codex。本安装包会保留其他 MCP 服务
  （fxhoudini、blender、maya 等），并在令牌或端口变化后用 update.bat 刷新 cinema4d 条目。

安装内容
- 自动识别 Program Files 及卸载注册表中的 Cinema 4D 2026.4+。
  自定义安装位置：先 set C4D_EXE=你的 Cinema 4D.exe 完整路径，再运行 install.bat。
- 读取用户首选项中的 MCP 令牌：
    %APPDATA%\Maxon\Maxon Cinema 4D <版本>_<哈希>\prefs\mcp\token
  以 _m 结尾的文件夹属于 Cinema 4D Agent，本安装包会忽略。
- 安装记录：%LOCALAPPDATA%\C4DMCP\installed.json（不含令牌本身）。
- Codex 的 config.toml（或 %CODEX_HOME%\config.toml）中注册 cinema4d 服务：
    [mcp_servers.cinema4d]
    url = "http://127.0.0.1:5556/mcp"
    http_headers = { "Authorization" = "Bearer <token>" }
  其他 MCP 服务和其他设置原样保留。config.toml 中会保存令牌副本，请勿分享该文件。
- 向 Codex 全局 AGENTS.md 加入 Cinema 4D MCP 操作规则区块
  （带 <!-- c4d-mcp-installer:start/end --> 标记），已有内容原样保留。
- 默认只连接本机 127.0.0.1。不要为了本安装包去打开远程访问。
- install.py 选项：--dry-run（只预览，不修改文件）、--self-test、--no-pause。

必须在 Cinema 4D 里手动完成的步骤
本安装包不会改写 Cinema 4D 的二进制首选项，也不会替你勾选 Allow MCP Server。
原因：启用 MCP 时 Cinema 4D 会弹出安全确认；Python 执行权限也由你在 SECURITY 页决定。
首次连接前请确认：
1. 使用完整 Cinema 4D 界面。
2. Allow MCP Server 已勾选。
3. 如客户端列表中有 OpenAI ChatGPT & Codex，也可以再点一次 Update Selected Client；
   之后如令牌或端口变化，运行本目录的 update.bat 即可同步。

网络与路径
配置过程读取本机 Cinema 4D 首选项并写入 Codex 配置，不需要下载 MCP 软件包。
自定义首选项目录：set C4D_PREFS=你的 Cinema 4D 首选项文件夹
自定义端口 / 地址：set C4D_MCP_PORT=5556  与  set C4D_MCP_HOST=127.0.0.1
本包不包含 Python、Cinema 4D、许可证、模型账号或密钥。
安装完成后可以删除本目录，但不要删除 Cinema 4D 首选项文件夹，也不要分享其中的 token 文件。

已安装电脑的更新（update.bat）
- install.bat：用于首次配置（读取令牌并写入 Codex）。
- update.bat：用于已经运行过 install.bat 的电脑。双击即可：
  1. 检查 %LOCALAPPDATA%\C4DMCP\installed.json 是否存在；未配置时提示先运行 install.bat 并退出（代码 3）。
  2. 显示当前 Cinema 4D 版本、令牌是否可读（只显示末尾几位）、当前端口，以及 Codex 中的旧地址。
  3. 检查 Cinema 4D 是否正在运行，以及 MCP 端口是否在监听。
  4. 重新读取令牌和端口。Cinema 4D 升级、Regenerate Token 或改端口后都应运行本脚本。
  5. 刷新本安装包管理的相关功能：
     - Codex config.toml：仅在 cinema4d 的 url / Authorization 不正确时修正；
       保留超时等其他设置。未注册时添加标准注册。
       其他 MCP 服务（如 fxhoudini、blender、maya）不受影响。
     - Codex 全局 AGENTS.md：写入/更新本安装包的 Cinema 4D MCP 操作规则区块，其他内容保留。
     写入前会在原文件旁生成 .before-c4d-mcp-日期.bak 备份；内容未变化的文件不会重写。
  6. 检查令牌、Codex 注册和规则区块。
- 命令行选项（在 update.bat 后加参数，或直接运行 update.py）：
  --check-only     只显示当前状态，不做任何修改。
  --dry-run        预览将要执行的刷新，不做任何修改。
  --skip-config    不刷新 Codex 配置。
  --self-test      仅在临时目录测试刷新逻辑。
  --no-pause       结束时不暂停（适合脚本调用）。
- Cinema 4D MCP 随 Cinema 4D 本身升级，没有独立的 pip / GitHub 版本可更新。
- 若令牌或端口变化，请完全退出并重新打开 Codex。
- 失败时查看窗口错误及本目录中的 update.log。

连接检查（check_connection.bat）
- 读取本机令牌，向 http://127.0.0.1:<端口>/mcp 执行真实的 MCP initialize 和 tools/list 握手，
  打印服务器名称、版本、工具数量和工具名称。不调用会改场景的工具。
- 退出码：0 = 握手成功；2 = 端口未监听（请打开 Cinema 4D 并启用 Allow MCP Server）；
  1 = 握手失败（含令牌不匹配的 HTTP 401）；3 = 未找到安装记录或令牌。

卸载（uninstall.bat）
- 双击 uninstall.bat，按提示输入 YES。也可运行 uninstall.bat --yes 跳过确认。
- 会删除：
  1. Codex config.toml 中的 cinema4d 服务（含其中保存的令牌副本）
  2. Codex 全局 AGENTS.md 中的 Cinema 4D MCP 规则区块
  3. %LOCALAPPDATA%\C4DMCP 安装记录
- 不会删除 Cinema 4D，也不会改写首选项里的 MCP 令牌或 Allow MCP Server。
  如需关闭内置服务，请在 Cinema 4D 中取消勾选 Allow MCP Server。
- 其他 MCP 服务不会改动。修改前会生成 .before-c4d-mcp-日期.bak。
- 选项：--dry-run 只预览；--yes 不询问；--self-test 仅在临时目录自检；--no-pause 结束时不暂停。
- 卸载后请完全退出并重开 Codex。

备份与排错
写入前会在原文件旁生成 .before-c4d-mcp-日期.bak。
重复运行会更新同名 cinema4d 服务，保留其他 Codex 配置和说明。
失败时查看窗口错误及本目录中的 install.log / update.log。
若 Codex 看不到 Cinema 4D 工具：先完全退出 Codex，确认 Cinema 4D 已打开且 MCP 已启用，再启动 Codex。
若提示 HTTP 401：在 Cinema 4D 中若点过 Regenerate Token，请运行 update.bat 后重启 Codex。
审计日志和工具列表位于 Cinema 4D 首选项文件夹的 mcp 子目录中。
首次配置前建议保存当前场景。安装器本身不会关闭或清空场景。
请勿把 Auth Token、Cinema 4D 首选项文件夹或 Codex 的 config.toml 发给他人。

项目来源：Maxon Cinema 4D 内置 MCP Server
功能页：https://www.maxon.net/en/cinema-4d/features/mcp-server
帮助：https://help.maxon.net/c4d/en-us/Content/html/MCPADAPTERPREFS.html
