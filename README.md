# CG MCP Packages

面向 Windows 64 位的 CG 软件 MCP 一键安装、更新与连接校验脚本集合（当前包含 **Houdini**、**Blender**、**Maya**、**Cinema 4D** 与 **After Effects**），默认面向 Codex / MCP 客户端自动完成独立运行环境创建、插件/钩子部署、配置注册与连通性验证。Cinema 4D 使用 Maxon 内置 MCP Server，只需读取本机令牌并注册 Codex。After Effects 使用 npm 包 `@kumoproductions/mcp-aftereffects` 与本机 Node.js 24+。

## 包含的安装包

| 目录 | 适用软件 | 上游项目 | 安装来源 / 依赖 | 独立 Runtime 路径 | 默认端口 | Codex 服务名 |
| --- | --- | --- | --- | --- | --- | --- |
| `Houdini-MCP-Installer/` | Houdini 20.5+ | [healkeiser/fxhoudinimcp](https://github.com/healkeiser/fxhoudinimcp) | PyPI `fxhoudinimcp` | `%LOCALAPPDATA%\HoudiniMCP\runtime` | `127.0.0.1:8100`（扫描 `8100–8115`） | `fxhoudini` |
| `Blender-MCP-Installer/` | Blender 3.0+（推荐 3.6+） | [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) | PyPI `mcp-for-blender` | `%LOCALAPPDATA%\BlenderMCP\runtime` | `localhost:9876` | `blender` |
| `Maya-MCP-Installer/` | Autodesk Maya 2022+ | [PatrickPalmer/MayaMCP](https://github.com/PatrickPalmer/MayaMCP) | GitHub `main` 源码 + PyPI `mcp<2` | `%LOCALAPPDATA%\MayaMCP\runtime`（源码在 `app`） | `127.0.0.1:50007` | `maya` |
| `C4D-MCP-Installer/` | Cinema 4D 2026.4+ | [Maxon Cinema 4D MCP Server](https://www.maxon.net/en/cinema-4d/features/mcp-server) | Cinema 4D 内置服务（无需额外安装） | 无（读取 `%APPDATA%\Maxon\...\prefs\mcp\token`） | `127.0.0.1:5556` | `cinema4d` |
| `AE-MCP-Installer/` | After Effects 2024–2027 | [kumoproductions/mcp-aftereffects](https://github.com/kumoproductions/mcp-aftereffects) | npm `@kumoproductions/mcp-aftereffects` + Node.js 24+ | `%LOCALAPPDATA%\AEMCP\runtime` | 文件 IPC（无固定 TCP 端口） | `aftereffects` |

Houdini / Blender / Maya 安装包采用用户级独立虚拟环境；Cinema 4D 使用软件内置 HTTP MCP；After Effects 使用独立 npm runtime。五者**互不干扰**，并可在同一个 Codex 配置（`config.toml` 与全局 `AGENTS.md`）中共存。

## 目录结构

```text
cg_mcp_packages/
├── README.md
├── Houdini-MCP-Installer/
│   ├── install.bat / install.py          # 首次安装（自动获取最新版并完成全部配置）
│   ├── update.bat / update.py            # 已安装电脑升级与配置刷新
│   ├── check_connection.bat / .py        # MCP 握手与 Houdini 端口连通性验证
│   ├── uninstall.bat / uninstall.py      # 卸载 runtime、Houdini package 与 Codex 注册
│   ├── configure_runtime.py              # Houdini package 与 Codex 配置工具
│   ├── local_autostart.py                # 新建/打开 HIP 后自动启动服务钩子
│   └── README.txt                        # Houdini 安装包详细说明
├── Blender-MCP-Installer/
│   ├── install.bat / install.py          # 首次安装（自动获取最新版、部署插件并注册 Codex）
│   ├── update.bat / update.py            # 已安装电脑升级与插件/配置刷新
│   ├── check_connection.bat / .py        # MCP 握手与 Blender 端口连通性验证
│   ├── uninstall.bat / uninstall.py      # 卸载 runtime、Blender 插件与 Codex 注册
│   └── README.txt                        # Blender 安装包详细说明
├── Maya-MCP-Installer/
│   ├── install.bat / install.py          # 首次安装（拉取 GitHub 源码、装 mcp<2、写启动钩子并注册 Codex）
│   ├── update.bat / update.py            # 已安装电脑源码/依赖升级与钩子/配置刷新
│   ├── check_connection.bat / .py        # MCP 握手与 Maya 命令端口连通性验证
│   ├── uninstall.bat / uninstall.py      # 卸载 runtime/源码、userSetup 钩子与 Codex 注册
│   └── README.txt                        # Maya 安装包详细说明
├── C4D-MCP-Installer/
│   ├── install.bat / install.py          # 首次配置（检测 Cinema 4D、读取 MCP 令牌并注册 Codex）
│   ├── update.bat / update.py            # 令牌/端口变化后刷新 Codex 配置
│   ├── check_connection.bat / .py        # 对内置 HTTP MCP 做 initialize / tools/list 握手
│   ├── uninstall.bat / uninstall.py      # 移除 Codex cinema4d 注册与安装记录（保留 C4D 令牌）
│   └── README.txt                        # Cinema 4D 安装包详细说明
└── AE-MCP-Installer/
    ├── install.bat / install.py          # 首次安装（npm 安装最新版、安装常驻 agent 并注册 Codex）
    ├── update.bat / update.py            # 已安装电脑升级与 agent/配置刷新
    ├── check_connection.bat / .py        # MCP 握手与 After Effects 进程/agent 状态检查
    ├── uninstall.bat / uninstall.py      # 卸载 runtime、常驻 agent 与 Codex 注册
    └── README.txt                        # After Effects 安装包详细说明
```

## 前置条件

- **系统**：Windows 64 位（通常无需管理员权限）。
- **Python**：已安装独立 [Python 3.11+](https://www.python.org/downloads/windows/)（用于创建独立虚拟环境及运行脚本；Cinema 4D / After Effects 配置包只用它运行脚本）。
- **Node.js**：After Effects 安装包需要 [Node.js 24+](https://nodejs.org/)。
- **CG 软件**：目标电脑已安装对应版本的 Houdini（需有效许可证）、Blender、Autodesk Maya、Cinema 4D 2026.4+ 或 After Effects 2024+。
- **网络**：Houdini / Blender / Maya 首次安装与在线升级需访问 PyPI（Maya 还需访问 GitHub 下载源码；Python 依赖自动按 **官方 PyPI → 清华镜像 → 本地 `wheels/` 目录** 依次回退）。After Effects 安装包访问 npm（官方 registry → npmmirror → 本地 `packages/`）。Cinema 4D 配置只读写本机文件。

## 快速开始

### 1. 首次安装

进入对应子目录，双击 `install.bat` 等待输出 `SUCCESS`：

1. Houdini / Blender / Maya：自动创建独立 `runtime` 虚拟环境，并安装最新版 MCP 包（或 Maya 的 GitHub `main` 源码 + `mcp<2` 兼容依赖）。Cinema 4D：检测 2026.4+ 并读取本机 MCP 令牌，不创建 runtime。After Effects：在 `%LOCALAPPDATA%\AEMCP\runtime` 安装最新 npm 包，并默认运行 `install-agent`。
2. 部署对应软件的插件、package 配置或启动钩子，并向 Codex 的 `config.toml` 与全局 `AGENTS.md` 写入对应服务和规则区块（保留原有其他配置）。Cinema 4D 写入 HTTP 地址与 Bearer Token。After Effects 使用本机 `node.exe` 启动 `dist\index.js`。
3. **完全退出并重新打开** Houdini / Blender / Maya / After Effects 以及 Codex。Cinema 4D 需先启动并勾选 **Allow MCP Server**，再启动 Codex。After Effects 需开启脚本写文件/网络访问。

### 2. 验证连接

双击对应子目录下的 `check_connection.bat`：

- Houdini / Blender / Maya 通过 `runtime` 内的 Python 执行真实 MCP `initialize` 与 `tools/list` 握手；Cinema 4D 用系统 Python 对内置 HTTP 服务做同样握手；After Effects 用本机 Node.js 启动 runtime 中的服务器做 stdio 握手。均输出服务器版本与工具数量。
- 检查软件本机服务端口是否正在监听，或 After Effects 进程是否在运行（不修改当前场景/项目）。
- Blender / Maya / Cinema 4D / After Effects 连接检查退出码：`0` = 握手成功且对应软件可连接；`2` = MCP 服务正常但对应软件未启动（Cinema 4D 还需启用 Allow MCP Server）；`1` = 握手失败；`3` = 未找到 runtime、Node.js，或 Cinema 4D 安装记录/令牌。

### 3. 已安装电脑更新

进入对应子目录，双击 `update.bat`：

1. 校验本地 `runtime` 或 Cinema 4D 安装记录是否已存在（未安装时提示先运行 `install.bat`，退出码 `3`）。
2. 显示当前已装版本与上游最新版本（PyPI 最新版、Maya 的 GitHub `main` 最新提交，或 After Effects 的 npm latest；Cinema 4D 显示本机版本、令牌是否可读和当前端口），并检测正在运行的 CG 进程和监听端口。
3. 升级到最新版，并刷新本安装包管理的插件、自动启动钩子与 Codex 配置，**保留端口、绑定地址、环境变量等用户自定义设置**。Cinema 4D 无独立软件包，只重新读取令牌/端口并刷新 Codex。After Effects 会重新运行 `install-agent`。
4. 更新完成后，**完全退出并重开**对应 CG 软件与 Codex 使新版本生效。Cinema 4D 在令牌或端口变化后需重启 Codex。

### 4. 卸载

进入对应子目录，双击 `uninstall.bat`，按提示输入 `YES`（或传入 `--yes`）：

1. 移除本安装包写入的插件、钩子、package、常驻 agent 或安装记录。
2. 从 Codex `config.toml` 删除对应服务，并从全局 `AGENTS.md` 删除本安装包的规则区块；其他 MCP 服务保留。
3. 删除对应的 `%LOCALAPPDATA%` 运行目录。Cinema 4D 没有独立 runtime，只删除安装记录，并保留软件自己的 MCP 令牌。
4. 修改前会生成 `.before-<软件>-mcp-<日期>.bak`；卸载不会删除这些备份。
5. 可用 `--dry-run` 预览，`--self-test` 在临时目录自检。卸载后请完全退出并重开对应 CG 软件与 Codex。

## 各安装包特性要点

### Houdini-MCP-Installer

- 自动扫描 `Program Files` 下的 Houdini 20.5+，向对应用户目录写入 `packages\fxhoudinimcp.json`（自定义安装路径可先执行 `set HFS=你的Houdini安装目录`）。
- 写入 `local_autostart.py` 并在各 `pythonX.XXlibs\uiready.py` 注入钩子，在首次启动、新建或打开 HIP 时自动检查并拉起 MCP 服务；`update.bat` 升级 wheel 后会自动补回被覆盖的钩子。
- 默认仅监听 `127.0.0.1:8100`（多实例可扫描 `8100–8115`）。

### Blender-MCP-Installer

- 直接安装上游改名后的 `mcp-for-blender` 主包（导入名仍为 `blender_mcp`），并直接从已安装 wheel 内置路径（`blender_mcp/bundled/addon.py`）复制匹配协议版本的 `blender_mcp.py` 到各 Blender 3.0+ 用户目录，无需额外从 GitHub 下载。
- 若目录中已存在旧版或扩展版插件（包括 `extensions\user_default`），会原地更新而不产生重复副本；其他无关插件不受影响。
- 首次安装会尝试通过后台 `blender.exe` 自动启用插件（若 Blender 正在运行或该版本从未打开过则跳过，避免影响首次导入旧配置提示；也可传入 `install.bat --no-enable` 关闭自动启用）。
- 可通过 `BLENDER_EXE` 指定自定义 `blender.exe` 路径，遵循 `BLENDER_USER_RESOURCES`、`BLENDER_HOST`、`BLENDER_PORT` 环境变量。

### Maya-MCP-Installer

- `PatrickPalmer/MayaMCP` 为 GitHub 源码项目（未发布到 PyPI；PyPI 上的 `maya-mcp` / `maya-mcp-server` 属于其他作者）。安装器默认跟踪 `main` 分支最新提交，将源码部署到 `%LOCALAPPDATA%\MayaMCP\app`，并在 `%LOCALAPPDATA%\MayaMCP\installed.json` 记录 ref 与 commit SHA；升级时保留用户在 `src\mayatools\thirdparty` 下的自定义工具脚本。
- 上游服务端依赖 MCP SDK 1.x 的 `mcp.server.fastmcp`（在 `mcp 2.x` 中已移除），因此虚拟环境锁定安装 `mcp<2`。
- Maya 端无需安装插件，安装器会在检测到的 Maya 2022+ `userSetup.py`（以及已存在的共享 `Documents\maya\scripts\userSetup.py`）中注入带标记（`# >>> maya-mcp-installer:start` / `end`）的延迟启动块，自动开启 MEL 命令端口 `:50007`（跳过 Python 2 的 Maya 2021 及更早版本，原有用户代码 100% 保留）。每个 Maya 会话首次收到外部命令时，请在 Maya 安全弹窗中点击 **Allow All**。
- 遵循 `MAYA_APP_DIR` 自定义 Maya 用户目录，支持用 `MAYA_COMMAND_PORT` 指定 `check_connection` 检查端口。

### C4D-MCP-Installer

- 面向 Maxon 内置 Cinema 4D MCP Server（Cinema 4D 2026.4+），不安装第三方插件，也不创建独立 Python runtime。官方说明见 [Cinema 4D MCP Server](https://www.maxon.net/en/cinema-4d/features/mcp-server) 与 [发布公告](https://www.maxon.net/en/article/maxon-adds-support-for-cinema-4d-mcp-server)。
- 自动识别 Cinema 4D 2026.4+，从 `%APPDATA%\Maxon\Maxon Cinema 4D <版本>_<哈希>\prefs\mcp\token` 读取令牌（忽略以 `_m` 结尾的 Agent 首选项），并把 `http://127.0.0.1:5556/mcp` 与 `Authorization: Bearer <token>` 写入 Codex。
- 不会改写 Cinema 4D 二进制首选项，也不会代为勾选 **Allow MCP Server**（启用时软件会弹出安全确认）。首次使用需先启动 Cinema 4D 生成令牌，再运行 `install.bat`，然后在 Cinema 4D 中启用 MCP，最后重启 Codex。
- `update.bat` 用于令牌重生、端口变更或 Cinema 4D 升级后刷新 Codex 中的 `cinema4d` 条目。可用 `C4D_EXE`、`C4D_PREFS`、`C4D_MCP_HOST`、`C4D_MCP_PORT` 覆盖检测结果。

### AE-MCP-Installer

- 安装 npm 包 [`@kumoproductions/mcp-aftereffects`](https://www.npmjs.com/package/@kumoproductions/mcp-aftereffects)（[GitHub](https://github.com/kumoproductions/mcp-aftereffects)），需要 Node.js 24+ 与 After Effects 2024+。
- 独立 runtime：`%LOCALAPPDATA%\AEMCP\runtime`。Codex 使用本机 `node.exe` 启动 `dist\index.js`，并写入检测到的 `AE_MCP_EXE`。
- 默认运行 `install-agent`，把常驻脚本写入 `%APPDATA%\Adobe\After Effects\<major.minor>\Scripts\Startup`。Windows 上建议保留该 agent；多开 `AfterFX.exe -m` 时必须安装。可用 `install.bat --no-agent` 跳过。After Effects 需先启动过一次，才会生成对应用户版本文件夹。
- 不会改写 After Effects 首选项。使用前需勾选 **Allow Scripts to Write Files and Access Network**。默认不开启 `AE_MCP_ENABLE_EVAL`。
- 可用 `AE_MCP_EXE`、`NODE_EXE` 覆盖检测结果。npm 安装顺序为官方 registry → npmmirror → 本地 `packages/*.tgz`。

## 常用命令行参数与离线模式

Houdini / Blender / Maya / After Effects 安装包的 `update.bat` / `update.py` 均支持以下参数（Cinema 4D 无独立软件包，因此没有 `--offline` / `--version`）：

| 参数 | 说明 |
| --- | --- |
| `--check-only` | 仅检查当前版本、上游最新版及配置状态，不做任何修改 |
| `--dry-run` | 预览将要执行的升级与配置刷新，不做任何修改 |
| `--offline` | 仅从本地 `wheels/`（Maya 还需同目录 `MayaMCP.zip`；After Effects 使用 `packages/*.tgz`）安装或更新 |
| `--version <版本或引用>` | 安装或回退到指定版本（Maya 支持 GitHub 标签、分支或 commit，如 `v0.1.0`） |
| `--skip-config` | 仅升级主程序/Python 包，不刷新插件、钩子与 Codex 配置 |
| `--enable` | 仅 Blender：更新后同时尝试后台重新启用插件 |
| `--no-agent` | 仅 After Effects：不运行 / 不重新运行 `install-agent` |
| `--self-test` | 仅在临时目录自检配置刷新逻辑 |
| `--no-pause` | 结束时不暂停（适合自动化或脚本调用） |

各安装包的 `uninstall.bat` / `uninstall.py` 支持 `--dry-run`、`--yes`、`--self-test`、`--no-pause`。未传 `--yes` 时会要求输入 `YES` 才执行卸载。

**离线安装 / 更新准备方式**：

在有网络的同平台（Windows 64 位、同 Python 版本）机器上预先下载全部依赖 wheel 到对应安装包目录的 `wheels/` 文件夹：

```bat
REM Houdini MCP
python -m pip download fxhoudinimcp -d Houdini-MCP-Installer\wheels

REM Blender MCP
python -m pip download mcp-for-blender -d Blender-MCP-Installer\wheels

REM Maya MCP（另需下载 GitHub 源码压缩包保存为 Maya-MCP-Installer\MayaMCP.zip）
python -m pip download "mcp<2" -d Maya-MCP-Installer\wheels

REM After Effects MCP
npm pack @kumoproductions/mcp-aftereffects --pack-destination AE-MCP-Installer\packages
```

离线执行时可传入 `--offline`，或设置环境变量后运行：

- Houdini：`set FXHOUDINIMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`
- Blender：`set BLENDERMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`
- Maya：`set MAYAMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`
- After Effects：`set AEMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`

## 备份与排错

- **自动备份**：脚本在修改任何已有配置文件、插件或 `userSetup.py` 前，会在原文件同目录生成 `.before-<软件>-mcp-<日期>.bak` 备份（Maya 更新源码前还会将旧目录备份为 `app.before-maya-mcp-<日期>`）；内容无变化的文件不会重写。
- **错误日志**：运行失败时，查看命令行输出及对应子目录下的 `install.log`、`update.log` 或 `uninstall.log`（Maya 服务端运行日志位于 `%LOCALAPPDATA%\MayaMCP\app\src\maya_mcp_server.log`）。
- **文件占用**：若升级提示文件被占用，先关闭正在使用 MCP 的 Codex 或其他客户端后重试。
- **目录清理**：安装完成后可移动或删除本仓库目录，但**不要移动或删除** `%LOCALAPPDATA%\HoudiniMCP\runtime`、`%LOCALAPPDATA%\BlenderMCP\runtime`、`%LOCALAPPDATA%\MayaMCP\` 下的 `runtime` 与 `app` 目录、`%LOCALAPPDATA%\AEMCP\runtime`，以及 Cinema 4D 的首选项文件夹（其中含 MCP 令牌）。

## 参考链接

- Houdini MCP：[healkeiser/fxhoudinimcp](https://github.com/healkeiser/fxhoudinimcp)
- Blender MCP：[ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) · [PyPI: mcp-for-blender](https://pypi.org/project/mcp-for-blender/)
- Maya MCP：[PatrickPalmer/MayaMCP](https://github.com/PatrickPalmer/MayaMCP)
- Cinema 4D MCP：[Maxon Cinema 4D MCP Server](https://www.maxon.net/en/cinema-4d/features/mcp-server) · [Maxon 发布公告](https://www.maxon.net/en/article/maxon-adds-support-for-cinema-4d-mcp-server)
- After Effects MCP：[kumoproductions/mcp-aftereffects](https://github.com/kumoproductions/mcp-aftereffects) · [npm: @kumoproductions/mcp-aftereffects](https://www.npmjs.com/package/@kumoproductions/mcp-aftereffects)
