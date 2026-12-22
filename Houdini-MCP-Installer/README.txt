Houdini MCP 一键安装包（Windows 64 位）

使用方法
1. 将 ZIP 完整解压到任意本地目录。
2. 目标电脑需先安装 Houdini 20.5+（有效许可证）及独立 Python 3.11+。
   Python 下载：https://www.python.org/downloads/windows/
3. 双击 install.bat，等待 SUCCESS。通常不需要管理员权限。
4. 完全退出并重开 Houdini 和 Codex。
5. Houdini 菜单栏应出现 MCP。双击 check_connection.bat 验证实际 MCP 握手和连接；此检查不修改场景。

安装内容
- 最新版 fxhoudinimcp（每次运行自动从 PyPI 获取最新版本并升级）及其兼容的 MCP SDK 和所需依赖。
- 独立环境：%LOCALAPPDATA%\HoudiniMCP\runtime
- 自动识别 Program Files 下的 Houdini 20.5+，写入对应用户 packages。
- 自定义安装位置：先在命令行 set HFS=你的Houdini安装目录，再运行 install.bat。
- 自动启动：首次打开 Houdini、新建 HIP、打开 HIP 后检查并启动服务。
- 仅监听本机 127.0.0.1，默认端口 8100，可扫描 8100–8115。
- Codex 的 config.toml 中注册 fxhoudini，并向全局 AGENTS.md 加入操作规则。
- 优先复用现有 GUI 场景；无可连接会话时在后台生成独立 HIP。
- 多会话无法判断时先选择；保留原场景内容，默认另存结果。

网络与路径
首次安装和升级需要联网。先尝试官方 PyPI，失败后使用清华镜像；
两者都失败时，如果安装目录下存在 wheels 文件夹，则改用其中的本地 wheel。
离线安装：先在命令行 set FXHOUDINIMCP_OFFLINE=1，再运行 install.bat（需要 wheels 文件夹）。
如需固定版本，可手动执行 runtime 的 python -m pip install fxhoudinimcp==版本号。
本包不包含 Python、Houdini、许可证、模型账号或密钥。
不复制原电脑的用户名、虚拟环境或 Codex 账号配置。
安装完成后可以删除解压目录，但不要移动或删除上述 runtime 目录。
如果升级/重装 MCP，可重跑本 BAT：会自动升级到最新版 fxhoudinimcp，并恢复自动启动补丁。

已安装电脑的更新（update.bat）
- install.bat：用于首次安装（会创建 runtime 独立环境并完成全部配置）。
- update.bat：用于已经安装过 Houdini MCP 的电脑。双击即可：
  1. 检查 %LOCALAPPDATA%\HoudiniMCP\runtime 是否存在；未安装时提示先运行 install.bat 并退出（代码 3）。
  2. 显示当前 fxhoudinimcp / mcp 版本，以及 PyPI 上的最新版本。
  3. 检查 Houdini、fxhoudinimcp.exe 是否正在运行，以及 127.0.0.1:8100-8115 是否在监听。
  4. 将 fxhoudinimcp 升级到最新版（pip install --upgrade），先尝试官方 PyPI，失败后用清华镜像，
     再失败时如果本目录有 wheels 文件夹则使用本地 wheel；打印升级前 -> 升级后的版本。
  5. 刷新本安装包管理的相关功能：
     - 恢复自动启动脚本 local_autostart.py，并在各 pythonX.XXlibs\uiready.py 中补回
       新建/打开 HIP 后自动启动的钩子（升级 wheel 会覆盖这些文件，导致钩子丢失）。
     - 刷新各 Houdini 20.5+ 用户目录 packages\fxhoudinimcp.json 中的插件路径；
       已有的端口、绑定地址、自动启动、PROJECT_ROOT 和自定义变量保持不变。
       尚未有该文件的 Houdini 20.5+ 用户目录会新建一份（与 install.bat 行为一致）。
     - Codex config.toml：仅在 fxhoudini 的 command 不指向 runtime Python 时修正；
       保留超时、HOUDINI_HOST、HYTHON 等其他设置。未注册时添加标准注册。
     - Codex 全局 AGENTS.md：写入/更新本安装包的 Houdini MCP 操作规则区块，其他内容保留。
     写入前会在原文件旁生成 .before-houdini-mcp-日期.bak 备份；内容未变化的文件不会重写。
  6. 运行导入、插件目录和 pip check 检查。
- 命令行选项（在 update.bat 后加参数，或用 runtime Python 直接运行 update.py）：
  --check-only     只显示当前版本、最新版本和配置状态，不做任何修改。
  --dry-run        预览将要执行的更新和刷新，不做任何修改。
  --offline        只从本目录 wheels 文件夹安装（等价于 set FXHOUDINIMCP_OFFLINE=1）；
                   wheels 文件夹需包含 fxhoudinimcp 及其全部依赖。
  --version 版本号 安装指定版本的 fxhoudinimcp，而不是最新版。
  --skip-config    只升级软件包，不刷新钩子、package 文件和 Codex 配置。
  --self-test      仅在临时目录测试刷新逻辑。
  --no-pause       结束时不暂停（适合脚本调用）。
- 更新完成后请完全退出并重新打开 Houdini 和 Codex/MCP 客户端，新版本才会生效。
- 失败时查看窗口错误及本目录中的 update.log。

卸载（uninstall.bat）
- 双击 uninstall.bat，按提示输入 YES。也可运行 uninstall.bat --yes 跳过确认。
- 会删除：
  1. 各 Houdini 20.5+ 用户目录中的 packages\fxhoudinimcp.json
  2. Codex config.toml 中的 fxhoudini 服务（含 env 子表）
  3. Codex 全局 AGENTS.md 中的 Houdini MCP 规则区块
  4. %LOCALAPPDATA%\HoudiniMCP（含 runtime）
- 其他 MCP 服务、其他 Houdini package 文件和场景文件不会改动。
- 修改 Codex / package 文件前会生成 .before-houdini-mcp-日期.bak；卸载不会删除这些备份。
- 选项：--dry-run 只预览；--yes 不询问；--self-test 仅在临时目录自检；--no-pause 结束时不暂停。
- 建议先关闭 Houdini 和 Codex。若提示文件被占用，关闭后再运行一次。
- 卸载后请完全退出并重开 Houdini 和 Codex。

备份与排错
写入前会在原文件旁生成 .before-houdini-mcp-日期.bak。
重复运行会更新同名 fxhoudini 服务，保留其他 Codex 配置和说明。
失败时查看窗口错误及安装目录中的 install.log（异常记录）。
首次安装前建议保存当前 Houdini 文件，安装器本身不会关闭或清空场景。
如有自定义系统策略、只读配置、特殊 Houdini 首选项目录，需要按错误排查。

验证范围
安装器配置逻辑已在隔离临时目录测试：重复安装、路径、备份、
原配置保留、自动启动钩子、规则写入。原电脑的 MCP 已验证可创建并模拟爆炸。
目标电脑的 Python/许可证和实际连接仍需按步骤 4–5 验证。

项目来源：https://github.com/healkeiser/fxhoudinimcp
安装文档：https://healkeiser.github.io/fxhoudinimcp/2.11.1/installation/
