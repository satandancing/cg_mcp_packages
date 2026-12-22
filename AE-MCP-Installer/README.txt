After Effects MCP 一键安装包（Windows 64 位）—— mcp-aftereffects（kumoproductions/mcp-aftereffects）

使用方法
1. 将本文件夹完整复制/解压到任意本地目录。
2. 目标电脑需先安装：
   - Adobe After Effects 2024 / 2025 / 2026 / 2027
   - Node.js 24 或更高版本：https://nodejs.org/
   - 独立 Python 3.11+（仅用于运行本安装脚本）：https://www.python.org/downloads/windows/
3. 建议先关闭 After Effects，然后双击 install.bat，等待 SUCCESS。通常不需要管理员权限。
4. 在 After Effects 中打开 编辑 > 首选项 > 脚本和表达式，勾选
   “允许脚本写入文件和访问网络”（Allow Scripts to Write Files and Access Network）。
5. 完全退出并重开 After Effects 和 Codex。先打开 After Effects 和项目，再启动 Codex。
6. 双击 check_connection.bat 验证实际 MCP 握手；此检查不修改项目。

上游项目说明
- 项目来源：https://github.com/kumoproductions/mcp-aftereffects
- 官方发行渠道是 npm 包 @kumoproductions/mcp-aftereffects，不是 PyPI。
- 当前上游版本以 npm latest 为准（编写本安装包时为 0.3.3）。
- 这是非官方工具，与 Adobe 无隶属关系。
- 单开一个 After Effects 时，服务可通过 AfterFX.exe -r 把脚本交给已运行的实例。
- Windows 上建议安装常驻 agent：每次调用不再拉起 AfterFX.exe -r，After Effects 可留在后台，响应通常更快。
  多开实例（AfterFX.exe -m）时必须安装该 agent。

安装内容
- 最新版 @kumoproductions/mcp-aftereffects（每次运行自动从 npm 获取最新版本并升级）及其依赖。
- 独立环境：%LOCALAPPDATA%\AEMCP\runtime
  服务器入口：...\runtime\node_modules\@kumoproductions\mcp-aftereffects\dist\index.js
- 安装记录：%LOCALAPPDATA%\AEMCP\installed.json
- 自动识别 Program Files\Adobe\Adobe After Effects 2024+ 下的 AfterFX.exe。
  自定义路径：先 set AE_MCP_EXE=你的 AfterFX.exe 完整路径，再运行 install.bat。
- 默认运行 mcp-aftereffects install-agent，把 mcp-aftereffects-agent.jsx 写入用户级
  %APPDATA%\Adobe\After Effects\<major.minor>\Scripts\Startup
  （例如 ...\After Effects\26.3\Scripts\Startup）。After Effects 必须先启动过一次，
  才会生成该版本文件夹。
  不想安装 agent 时可运行：install.bat --no-agent
  After Effects 更新后请再运行一次 update.bat，以刷新 Startup 脚本。
- Codex 的 config.toml（或 %CODEX_HOME%\config.toml）中注册 aftereffects 服务：
    [mcp_servers.aftereffects]
    command = "C:\\Program Files\\nodejs\\node.exe"
    args = ["%LOCALAPPDATA%\\AEMCP\\runtime\\node_modules\\@kumoproductions\\mcp-aftereffects\\dist\\index.js"]
    [mcp_servers.aftereffects.env]
    AE_MCP_EXE = "C:\\Program Files\\Adobe\\Adobe After Effects 2026\\Support Files\\AfterFX.exe"
  使用 node.exe 直接启动 dist\index.js，避免依赖 npx 或未签名启动器。
  其他 MCP 服务（如 fxhoudini、blender、maya、cinema4d）和其他设置原样保留。
- 向 Codex 全局 AGENTS.md 加入 After Effects MCP 操作规则区块
  （带 <!-- ae-mcp-installer:start/end --> 标记），已有内容原样保留。
- 默认不开启任意 ExtendScript（AE_MCP_ENABLE_EVAL）。该功能默认关闭，需要时再由用户自行打开。
- install.py 选项：--dry-run、--offline、--version 版本号、--no-agent、--self-test、--no-pause。

必须在 After Effects 里手动完成的步骤
本安装包不会改写 After Effects 首选项。若未勾选“允许脚本写入文件和访问网络”，
MCP 无法正确读写项目。首次使用建议先拿备份或测试 .aep 试用。

网络与路径
首次安装和升级需要访问 npm。先尝试官方 registry.npmjs.org，失败后使用 https://registry.npmmirror.com；
两者都失败时，如果本目录 packages 文件夹中有 .tgz，则改用本地包。
离线安装：先在命令行 set AEMCP_OFFLINE=1，再运行 install.bat，或运行 install.bat --offline。
准备离线包：在联网电脑执行
  npm pack @kumoproductions/mcp-aftereffects --pack-destination AE-MCP-Installer\packages
自定义 Node 路径：set NODE_EXE=你的 node.exe
本包不包含 Node.js、Python、After Effects、模型账号或密钥。
安装完成后可以删除本目录，但不要移动或删除上述 runtime 目录。

已安装电脑的更新（update.bat）
- install.bat：用于首次安装（会创建 runtime 并完成全部配置）。
- update.bat：用于已经安装过 After Effects MCP 的电脑。双击即可：
  1. 检查 runtime 中的 dist\index.js 是否存在；未安装时提示先运行 install.bat 并退出（代码 3）。
  2. 显示当前 Node.js / mcp-aftereffects 版本，以及 npm 上的最新版本。
  3. 检查 AfterFX.exe 是否正在运行，以及常驻 agent 脚本是否存在。
  4. 将 @kumoproductions/mcp-aftereffects 升级到最新版；打印升级前 -> 升级后的版本。
  5. 刷新本安装包管理的相关功能：
     - 重新运行 install-agent（可用 --no-agent 跳过）。
     - Codex config.toml：仅在 aftereffects 的 command/args 不正确时修正；
       保留超时、AE_MCP_READONLY、AE_MCP_INSTANCE 等其他设置。
       若原来的 AE_MCP_EXE 已失效且检测到新的 AfterFX.exe，则更新该路径。
       其他 MCP 服务不受影响。
     - Codex 全局 AGENTS.md：写入/更新本安装包的 After Effects MCP 操作规则区块，其他内容保留。
     写入前会在原文件旁生成 .before-ae-mcp-日期.bak 备份；内容未变化的文件不会重写。
  6. 运行 node --check、Codex 注册和规则区块检查。
- 命令行选项：
  --check-only     只显示当前版本、最新版本和配置状态，不做任何修改。
  --dry-run        预览将要执行的更新和刷新，不做任何修改。
  --offline        只从本目录 packages 文件夹安装（等价于 set AEMCP_OFFLINE=1）。
  --version 版本号 安装指定版本的 @kumoproductions/mcp-aftereffects，而不是最新版。
  --skip-config    只升级软件包，不刷新 agent 和 Codex 配置。
  --no-agent       不重新运行 install-agent。
  --self-test      仅在临时目录测试刷新逻辑。
  --no-pause       结束时不暂停（适合脚本调用）。
- 更新完成后请完全退出并重新打开 After Effects 和 Codex，新版本才会生效。
- 失败时查看窗口错误及本目录中的 update.log。

连接检查（check_connection.bat）
- 使用本机 Node.js 启动 runtime 中的 dist\index.js，执行真实的 MCP initialize 和 tools/list 握手，
  打印服务器名称、版本、工具数量和工具名称。不调用会改项目的工具。
- 然后检查 AfterFX.exe 是否正在运行，并执行 agent-status。
- 退出码：0 = 握手成功且 After Effects 正在运行；2 = 握手成功但 After Effects 未运行；
  1 = 握手失败；3 = 未找到 runtime 或 Node.js 24+。

卸载（uninstall.bat）
- 双击 uninstall.bat，按提示输入 YES。也可运行 uninstall.bat --yes 跳过确认。
- 会删除：
  1. 常驻 agent（先尝试 mcp-aftereffects uninstall-agent，再清理残留的 mcp-aftereffects-agent.jsx）
  2. Codex config.toml 中的 aftereffects 服务
  3. Codex 全局 AGENTS.md 中的 After Effects MCP 规则区块
  4. %LOCALAPPDATA%\AEMCP（含 runtime 与 installed.json）
- 不会卸载 After Effects，也不会改写其首选项。其他 MCP 服务不会改动。
- 修改前会生成 .before-ae-mcp-日期.bak；卸载不会删除这些备份。
- 选项：--dry-run 只预览；--yes 不询问；--self-test 仅在临时目录自检；--no-pause 结束时不暂停。
- 建议先关闭 After Effects 和 Codex。卸载后请完全退出并重开 After Effects 和 Codex。

备份与排错
写入前会在原文件旁生成 .before-ae-mcp-日期.bak。
重复运行会更新同名 aftereffects 服务，保留其他 Codex 配置和说明。
失败时查看窗口错误及本目录中的 install.log / update.log。
若提示 NO_INSTANCE：确认 After Effects 已打开、没有模态对话框挡住，必要时安装/刷新常驻 agent 后重启 AE。
若 After Effects 停在崩溃恢复对话框，请先手动点掉，再重试。
首次安装前建议保存当前项目。安装器本身不会关闭或清空项目。
如 npm 提示文件被占用，请关闭 Codex 等正在使用 After Effects MCP 的客户端后重试。

项目来源：https://github.com/kumoproductions/mcp-aftereffects
npm：https://www.npmjs.com/package/@kumoproductions/mcp-aftereffects
许可证：MIT
