Maya MCP 一键安装包（Windows 64 位）—— MayaMCP（PatrickPalmer/MayaMCP）

使用方法
1. 将本文件夹完整复制/解压到任意本地目录。
2. 目标电脑需先安装 Autodesk Maya（上游在 Maya 2023、2025 上测试；本安装包为 Maya 2022+ 写入启动钩子）
   及独立 Python 3.10+（用于创建独立环境，需带 tomllib，即 3.11+ 最稳妥）。
   Python 下载：https://www.python.org/downloads/windows/
3. 建议先关闭 Maya，然后双击 install.bat，等待 SUCCESS。通常不需要管理员权限。
4. 完全退出并重开 Maya 和 Codex。
5. 双击 check_connection.bat 验证实际 MCP 握手和 Maya 命令端口连接；此检查不修改场景。

上游项目说明
- PatrickPalmer/MayaMCP 没有发布到 PyPI，也没有 pyproject.toml / setup.py，只是 GitHub 源码项目：
  入口为 src/maya_mcp_server.py，工具脚本位于 src/mayatools/，依赖写在 requirements.txt（仅 mcp）。
  因此本安装包从 GitHub 下载源码压缩包安装，而不是 pip install 某个 PyPI 包。
  （PyPI 上名为 maya-mcp / maya-mcp-server 的包属于其他作者的项目，本安装包不会安装它们。）
- 版本：仓库有标签 v0.1.0（初始提交），main 分支最新提交为 5aa3d7b（2025-05-12）；
  服务器内部 __version__ 为 0.1.0，README 写的是 v0.2.0。本安装包默认跟踪 main 分支最新提交，
  并把实际安装的 ref 和 commit SHA 记录在 %LOCALAPPDATA%\MayaMCP\installed.json 中用于版本比较。
- MCP SDK：服务器导入 mcp.server.fastmcp，该模块在 mcp 2.x 中已移除，因此依赖固定为 mcp<2（当前 1.30.0）。
- Maya 端：上游不需要在 Maya 中安装插件，而是通过 Maya 的 MEL 命令端口 127.0.0.1:50007 发送 Python 代码。
  每个 Maya 会话中第一次收到命令时，Maya 会弹出安全警告，请点击 “Allow All”。

安装内容
- MayaMCP 源码（main 分支最新提交）：%LOCALAPPDATA%\MayaMCP\app
- 独立环境：%LOCALAPPDATA%\MayaMCP\runtime（安装 mcp<2 及其依赖）
- 安装记录：%LOCALAPPDATA%\MayaMCP\installed.json（ref、commit、源码版本、安装时间）
- Maya 启动钩子：在每个检测到的 Maya 2022+ 用户脚本目录的 userSetup.py 中加入一段带标记的代码：
    %USERPROFILE%\Documents\maya\<版本>\scripts\userSetup.py
    %USERPROFILE%\Documents\maya\scripts\userSetup.py（仅当该共享 scripts 目录已存在时）
  钩子位于 “# >>> maya-mcp-installer:start” 与 “# <<< maya-mcp-installer:end” 之间，
  在 Maya 启动后以延迟方式打开 MEL 命令端口 :50007（若已打开则不重复打开）。
  - userSetup.py 中原有的用户代码 100% 保留，只替换/追加标记之间的区块；重复运行不会重复写入。
  - Maya 2021 及更早版本使用 Python 2，不会写入钩子。
  - 如果不希望 Maya 自动打开命令端口，可删除标记之间的区块，并在 Maya 脚本编辑器（Python）中手动执行：
      import maya.cmds as cmds; cmds.commandPort(name=":50007", sourceType="mel")
- Codex 的 config.toml（或 %CODEX_HOME%\config.toml）中注册 maya 服务：
    [mcp_servers.maya]
    command = "%LOCALAPPDATA%\MayaMCP\runtime\Scripts\python.exe"
    args = ["%LOCALAPPDATA%\MayaMCP\app\src\maya_mcp_server.py"]
  其他 MCP 服务（如 fxhoudini、blender）和其他设置原样保留。
- 向 Codex 全局 AGENTS.md 加入 Maya MCP 操作规则区块（带 <!-- maya-mcp-installer:start/end --> 标记），
  已有内容（包括 Houdini / Blender MCP 规则区块）原样保留。
- install.py 选项：--dry-run（只预览，不创建环境、不修改文件）、--offline、--version 引用、--self-test、--no-pause。

网络与路径
首次安装和升级需要联网访问 GitHub（下载源码）和 PyPI（安装依赖）。
依赖安装先尝试官方 PyPI，失败后使用清华镜像；两者都失败时，如果安装目录下存在 wheels 文件夹，则改用本地 wheel。
离线安装：先在命令行 set MAYAMCP_OFFLINE=1，再运行 install.bat，或运行 install.bat --offline。
  需要 wheels 文件夹（包含 mcp<2 及其全部依赖），以及本目录下的 MayaMCP.zip（GitHub 源码压缩包）；
  若已安装过且没有 MayaMCP.zip，则保留已安装的源码副本。
准备 wheels：在联网电脑上执行
  py -3 -m pip download "mcp<2" -d wheels
自定义 Maya 用户目录：遵循 MAYA_APP_DIR。
本包不包含 Python、Maya、模型账号或密钥。
安装完成后可以删除本目录，但不要移动或删除上述 runtime 和 app 目录。
如需重装，可重跑 install.bat：会自动更新到 main 最新提交并重新写入钩子和配置。

已安装电脑的更新（update.bat）
- install.bat：用于首次安装（会创建 runtime 独立环境并完成全部配置）。
- update.bat：用于已经安装过 Maya MCP 的电脑。双击即可：
  1. 检查 %LOCALAPPDATA%\MayaMCP\runtime 是否存在；未安装时提示先运行 install.bat 并退出（代码 3）。
  2. 显示当前安装的 MayaMCP ref / commit / 源码版本、mcp 版本，以及 GitHub main 分支的最新提交。
  3. 检查 maya.exe / mayabatch.exe / mayapy.exe、maya_mcp_server.py 服务进程是否正在运行，
     以及 Maya 命令端口 50007 是否在监听。
  4. 将 MayaMCP 源码更新到 main 最新提交（或 --version 指定的标签/分支/commit），并更新依赖 mcp<2；
     打印更新前 -> 更新后的版本。旧源码目录会改名为 app.before-maya-mcp-日期 备份；
     用户自己放在 src\mayatools\thirdparty 下的工具脚本会保留。
  5. 刷新本安装包管理的相关功能：
     - 补回/更新各 Maya 用户目录 userSetup.py 中的命令端口钩子（用户代码保留）。
     - Codex config.toml：仅在 maya 的 command/args 不正确时修正；保留超时、env 等其他设置。
       未注册时添加标准注册。其他 MCP 服务（如 fxhoudini、blender）不受影响。
     - Codex 全局 AGENTS.md：写入/更新本安装包的 Maya MCP 操作规则区块，其他内容保留。
     写入前会在原文件旁生成 .before-maya-mcp-日期.bak 备份；内容未变化的文件不会重写。
  6. 运行源码解析、mcp 兼容性和 pip check 检查。
- 命令行选项（在 update.bat 后加参数，或用 runtime Python 直接运行 update.py）：
  --check-only     只显示当前版本、最新版本和配置状态，不做任何修改。
  --dry-run        预览将要执行的更新和刷新，不做任何修改。
  --offline        只使用本目录 wheels 文件夹和 MayaMCP.zip（等价于 set MAYAMCP_OFFLINE=1）。
  --version 引用   安装指定的 GitHub 标签、分支或 commit（如 v0.1.0），而不是 main 最新提交。
                   只允许字母、数字、. _ / -，非法值退出码 1。
  --skip-config    只更新 MayaMCP，不刷新 userSetup.py 钩子和 Codex 配置。
  --self-test      仅在临时目录测试刷新逻辑。
  --no-pause       结束时不暂停（适合脚本调用）。
- 更新完成后请完全退出并重新打开 Maya 和 Codex/MCP 客户端，新版本才会生效。
- 失败时查看窗口错误及本目录中的 update.log。

连接检查（check_connection.bat）
- 使用 runtime 的 Python 通过 stdio 启动 app\src\maya_mcp_server.py，执行真实的 MCP initialize 和 tools/list 握手，
  打印服务器名称、版本、工具数量和工具名称。
- 然后检查 Maya 命令端口（默认 localhost:50007，可用环境变量 MAYA_COMMAND_PORT 指定检查端口）是否可连接。
- 退出码：0 = 握手成功且 Maya 在监听；2 = 握手成功但 Maya 未监听（请打开 Maya 或手动打开命令端口）；
  1 = 握手失败；3 = 未找到 runtime。

卸载（uninstall.bat）
- 双击 uninstall.bat，按提示输入 YES。也可运行 uninstall.bat --yes 跳过确认。
- 会删除：
  1. 各 Maya userSetup.py 中带 maya-mcp-installer 标记的命令端口钩子（用户原有代码保留）
  2. 若去掉钩子后 userSetup.py 已空，则删除该文件
  3. Codex config.toml 中的 maya 服务
  4. Codex 全局 AGENTS.md 中的 Maya MCP 规则区块
  5. %LOCALAPPDATA%\MayaMCP（含 runtime、app、installed.json）
- 其他 MCP 服务和 Maya 场景不会改动。已打开的命令端口会在下次启动 Maya 后不再自动开启。
- 修改前会生成 .before-maya-mcp-日期.bak；卸载不会删除这些备份。
- 选项：--dry-run 只预览；--yes 不询问；--self-test 仅在临时目录自检；--no-pause 结束时不暂停。
- 建议先关闭 Maya 和 Codex。卸载后请完全退出并重开 Maya 和 Codex。

备份与排错
写入前会在原文件旁生成 .before-maya-mcp-日期.bak；源码目录更新前改名为 app.before-maya-mcp-日期。
重复运行会更新同名 maya 服务，保留其他 Codex 配置和说明。
失败时查看窗口错误及本目录中的 install.log / update.log（异常记录）。
服务器日志写在 %LOCALAPPDATA%\MayaMCP\app\src\maya_mcp_server.log。
首次安装前建议保存当前 Maya 场景，安装器本身不会关闭或清空场景。
如提示文件被占用，请关闭 Codex 等正在使用 Maya MCP 的客户端后重试。

项目来源：https://github.com/PatrickPalmer/MayaMCP
许可证：MIT
