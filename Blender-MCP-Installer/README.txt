Blender MCP 一键安装包（Windows 64 位）—— MCP for Blender（ahujasid/mcp-for-blender）

使用方法
1. 将本文件夹完整复制/解压到任意本地目录。
2. 目标电脑需先安装 Blender 3.0+（推荐 3.6 及以上）及独立 Python 3.10+（用于创建独立环境，需带 tomllib，即 3.11+ 最稳妥）。
   Python 下载：https://www.python.org/downloads/windows/
3. 建议先关闭 Blender，然后双击 install.bat，等待 SUCCESS。通常不需要管理员权限。
4. 完全退出并重开 Blender 和 Codex。
5. 在 Blender 中确认插件已启用并可连接（见下方“在 Blender 中启用/启动”），
   然后双击 check_connection.bat 验证实际 MCP 握手和 Blender 连接；此检查不修改场景。

安装内容
- 最新版 mcp-for-blender（每次运行自动从 PyPI 获取最新版本并升级）及其兼容的 MCP SDK 和所需依赖。
  说明：PyPI 上的 blender-mcp 已于 2.0 改名为 mcp-for-blender，blender-mcp 2.0.0 只是一个转发用的兼容壳，
  因此本安装包直接安装/升级真正的 mcp-for-blender 包（导入名仍为 blender_mcp）。
- 独立环境：%LOCALAPPDATA%\BlenderMCP\runtime
- Blender 插件：使用与已安装版本完全匹配、随 wheel 一起发布的插件文件
  （runtime\Lib\site-packages\blender_mcp\bundled\addon.py，插件版本与协议版本和服务器一致），
  以 blender_mcp.py 为文件名写入每个检测到的 Blender 3.0+ 用户目录：
    %APPDATA%\Blender Foundation\Blender\<版本>\scripts\addons\blender_mcp.py
  - 如果某个版本目录里已经有 MCP for Blender 插件（任意文件名，或位于 extensions\user_default 下），
    则原地更新已有副本，不会产生重复插件。
  - 其他无关插件不会被改动。
  - 已安装但尚未生成用户目录的 Blender（例如新装的 5.2）也会预先创建对应的 scripts\addons 目录。
- 自动启用插件：对每个已安装的 blender.exe，在后台执行启用并保存偏好设置；
  以下情况会跳过并提示手动启用：Blender 正在运行；该版本 Blender 还从未打开过
  （避免提前写入偏好设置而影响首次启动时“导入旧版本设置”的提示）。
  不想自动启用时可运行：install.bat --no-enable
- Codex 的 config.toml（或 %CODEX_HOME%\config.toml）中注册 blender 服务：
    [mcp_servers.blender]
    command = "%LOCALAPPDATA%\BlenderMCP\runtime\Scripts\python.exe"
    args = ["-m", "blender_mcp"]
  使用 python.exe -m 方式启动，避免 Windows 智能应用控制拦截未签名的启动器 exe。
  其他 MCP 服务（如 fxhoudini）和其他设置原样保留。
- 向 Codex 全局 AGENTS.md 加入 Blender MCP 操作规则区块（带 <!-- blender-mcp-installer:start/end --> 标记），
  已有内容（包括 Houdini MCP 规则区块）原样保留。
- 连接地址：默认 localhost:9876，可用 BLENDER_HOST / BLENDER_PORT 环境变量修改。

在 Blender 中启用/启动
1. 编辑 > 偏好设置 > 插件（Add-ons），搜索 “MCP for Blender”，勾选启用（install.bat 通常已自动启用）。
2. 新版插件默认在 Blender 打开时自动启动服务器。
   检查方法：在 3D 视图按 N 打开侧栏 > “MCP for Blender” 标签页，如未运行则点击 “Start MCP Server”。
3. 然后在 Codex 中让它使用 blender 工具操作 Blender。

网络与路径
首次安装和升级需要联网。先尝试官方 PyPI，失败后使用清华镜像；
两者都失败时，如果安装目录下存在 wheels 文件夹，则改用其中的本地 wheel。
离线安装：先在命令行 set BLENDERMCP_OFFLINE=1，再运行 install.bat，或运行 install.bat --offline
（需要 wheels 文件夹，其中应包含 mcp-for-blender 及其全部依赖）。
插件文件来自已安装的 wheel，不需要另外从 GitHub 下载。
自定义 Blender 安装位置：先 set BLENDER_EXE=你的 blender.exe 完整路径，再运行。
自定义 Blender 用户资源目录：遵循 BLENDER_USER_RESOURCES。
本包不包含 Python、Blender、模型账号或密钥。
安装完成后可以删除本目录，但不要移动或删除上述 runtime 目录。
如需重装，可重跑 install.bat：会自动升级到最新版并重新写入插件和配置。

已安装电脑的更新（update.bat）
- install.bat：用于首次安装（会创建 runtime 独立环境并完成全部配置）。
- update.bat：用于已经安装过 Blender MCP 的电脑。双击即可：
  1. 检查 %LOCALAPPDATA%\BlenderMCP\runtime 是否存在；未安装时提示先运行 install.bat 并退出（代码 3）。
  2. 显示当前 mcp-for-blender / mcp 版本、随包插件版本，以及 PyPI 上的最新版本。
  3. 检查 blender.exe、blender-mcp.exe / mcp-for-blender.exe 是否正在运行，
     以及 Blender 插件端口（默认 9876，或配置中的 BLENDER_PORT）是否在监听。
  4. 将 mcp-for-blender 升级到最新版（pip install --upgrade），先尝试官方 PyPI，失败后用清华镜像，
     再失败时如果本目录有 wheels 文件夹则使用本地 wheel；打印升级前 -> 升级后的版本。
  5. 刷新本安装包管理的相关功能：
     - 用新版本随包插件更新各 Blender 用户目录中的插件副本（已有副本原地更新，缺失则安装）。
     - Codex config.toml：仅在 blender 的 command/args 不指向 runtime Python 时修正；
       保留超时、BLENDER_HOST、BLENDER_PORT 等其他设置。未注册时添加标准注册。
       其他 MCP 服务（如 fxhoudini）不受影响。
     - Codex 全局 AGENTS.md：写入/更新本安装包的 Blender MCP 操作规则区块，其他内容保留。
     写入前会在原文件旁生成 .before-blender-mcp-日期.bak 备份；内容未变化的文件不会重写。
  6. 运行导入、插件文件和 pip check 检查。
- 命令行选项（在 update.bat 后加参数，或用 runtime Python 直接运行 update.py）：
  --check-only     只显示当前版本、最新版本和配置状态，不做任何修改。
  --dry-run        预览将要执行的更新和刷新，不做任何修改。
  --offline        只从本目录 wheels 文件夹安装（等价于 set BLENDERMCP_OFFLINE=1）；
                   wheels 文件夹需包含 mcp-for-blender 及其全部依赖。
  --version 版本号 安装指定版本的 mcp-for-blender，而不是最新版。
  --skip-config    只升级软件包，不刷新插件和 Codex 配置。
  --enable         更新后同时尝试在后台重新启用插件（默认更新时不改动 Blender 偏好设置）。
  --self-test      仅在临时目录测试刷新逻辑。
  --no-pause       结束时不暂停（适合脚本调用）。
- 更新完成后请完全退出并重新打开 Blender 和 Codex/MCP 客户端，新版本才会生效。
- 失败时查看窗口错误及本目录中的 update.log。

连接检查（check_connection.bat）
- 使用 runtime 的 Python 通过 stdio 启动 blender_mcp 服务器，执行真实的 MCP initialize 和 tools/list 握手，
  打印服务器名称、版本和工具数量。
- 然后检查 Blender 插件的 TCP 端口（默认 localhost:9876）是否可连接。
- 退出码：0 = 握手成功且 Blender 在监听；2 = 握手成功但 Blender 未监听（请打开 Blender 并启动服务器）；
  1 = 握手失败；3 = 未找到 runtime。

卸载（uninstall.bat）
- 双击 uninstall.bat，按提示输入 YES。也可运行 uninstall.bat --yes 跳过确认。
- 会删除：
  1. 各 Blender 用户目录中的 MCP for Blender 插件副本（含 extensions\user_default 下的对应扩展）
  2. 若 Blender 未在运行，尝试在后台取消启用该插件
  3. Codex config.toml 中的 blender 服务
  4. Codex 全局 AGENTS.md 中的 Blender MCP 规则区块
  5. %LOCALAPPDATA%\BlenderMCP（含 runtime）
- 其他插件、其他 MCP 服务和 .blend 文件不会改动。
- 修改前会生成 .before-blender-mcp-日期.bak；卸载不会删除这些备份。
- 选项：--dry-run 只预览；--yes 不询问；--self-test 仅在临时目录自检；--no-pause 结束时不暂停。
- 建议先关闭 Blender 和 Codex。卸载后请完全退出并重开 Blender 和 Codex。

备份与排错
写入前会在原文件旁生成 .before-blender-mcp-日期.bak。
重复运行会更新同名 blender 服务，保留其他 Codex 配置和说明。
失败时查看窗口错误及本目录中的 install.log / update.log（异常记录）。
首次安装前建议保存当前 Blender 文件，安装器本身不会关闭或清空场景。
如 pip 提示文件被占用，请关闭 Codex 等正在使用 Blender MCP 的客户端后重试。

项目来源：https://github.com/ahujasid/mcp-for-blender
PyPI：https://pypi.org/project/mcp-for-blender/
