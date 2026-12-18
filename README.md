# CG MCP Packages

面向 Windows 64 位的 CG 软件 MCP 一键安装、更新与连接校验脚本集合（当前包含 **Houdini**、**Blender** 与 **Maya**），默认面向 Codex / MCP 客户端自动完成独立运行环境创建、插件/钩子部署、配置注册与连通性验证。

## 包含的安装包

| 目录 | 适用软件 | 上游项目 | 安装来源 / 依赖 | 独立 Runtime 路径 | 默认端口 | Codex 服务名 |
| --- | --- | --- | --- | --- | --- | --- |
| `Houdini-MCP-Installer/` | Houdini 20.5+ | [healkeiser/fxhoudinimcp](https://github.com/healkeiser/fxhoudinimcp) | PyPI `fxhoudinimcp` | `%LOCALAPPDATA%\HoudiniMCP\runtime` | `127.0.0.1:8100`（扫描 `8100–8115`） | `fxhoudini` |
| `Blender-MCP-Installer/` | Blender 3.0+（推荐 3.6+） | [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) | PyPI `mcp-for-blender` | `%LOCALAPPDATA%\BlenderMCP\runtime` | `localhost:9876` | `blender` |
| `Maya-MCP-Installer/` | Autodesk Maya 2022+ | [PatrickPalmer/MayaMCP](https://github.com/PatrickPalmer/MayaMCP) | GitHub `main` 源码 + PyPI `mcp<2` | `%LOCALAPPDATA%\MayaMCP\runtime`（源码在 `app`） | `127.0.0.1:50007` | `maya` |

三个安装包均采用用户级独立虚拟环境，**互不干扰**，并可在同一个 Codex 配置（`config.toml` 与全局 `AGENTS.md`）中共存。

## 目录结构

```text
cg_mcp_packages/
├── README.md
├── Houdini-MCP-Installer/
│   ├── install.bat / install.py          # 首次安装（自动获取最新版并完成全部配置）
│   ├── update.bat / update.py            # 已安装电脑升级与配置刷新
│   ├── check_connection.bat / .py        # MCP 握手与 Houdini 端口连通性验证
│   ├── configure_runtime.py              # Houdini package 与 Codex 配置工具
│   ├── local_autostart.py                # 新建/打开 HIP 后自动启动服务钩子
│   └── README.txt                        # Houdini 安装包详细说明
├── Blender-MCP-Installer/
│   ├── install.bat / install.py          # 首次安装（自动获取最新版、部署插件并注册 Codex）
│   ├── update.bat / update.py            # 已安装电脑升级与插件/配置刷新
│   ├── check_connection.bat / .py        # MCP 握手与 Blender 端口连通性验证
│   └── README.txt                        # Blender 安装包详细说明
└── Maya-MCP-Installer/
    ├── install.bat / install.py          # 首次安装（拉取 GitHub 源码、装 mcp<2、写启动钩子并注册 Codex）
    ├── update.bat / update.py            # 已安装电脑源码/依赖升级与钩子/配置刷新
    ├── check_connection.bat / .py        # MCP 握手与 Maya 命令端口连通性验证
    └── README.txt                        # Maya 安装包详细说明
```

## 前置条件

- **系统**：Windows 64 位（通常无需管理员权限）。
- **Python**：已安装独立 [Python 3.11+](https://www.python.org/downloads/windows/)（用于创建独立虚拟环境及运行脚本）。
- **CG 软件**：目标电脑已安装对应版本的 Houdini（需有效许可证）、Blender 或 Autodesk Maya。
- **网络**：首次安装与在线升级需访问 PyPI（Maya 还需访问 GitHub 下载源码；Python 依赖自动按 **官方 PyPI → 清华镜像 → 本地 `wheels/` 目录** 依次回退）。

## 快速开始

### 1. 首次安装

进入对应子目录，双击 `install.bat` 等待输出 `SUCCESS`：

1. 自动创建独立 `runtime` 虚拟环境，并安装最新版 MCP 包（或 Maya 的 GitHub `main` 源码 + `mcp<2` 兼容依赖）。
2. 部署对应软件的插件、package 配置或启动钩子，并向 Codex 的 `config.toml` 与全局 `AGENTS.md` 写入对应服务和规则区块（保留原有其他配置）。
3. **完全退出并重新打开** Houdini / Blender / Maya 以及 Codex。

### 2. 验证连接

双击对应子目录下的 `check_connection.bat`：

- 通过 `runtime` 内的 Python 执行真实 MCP `initialize` 与 `tools/list` 握手，输出服务器版本与工具数量。
- 检查软件本机服务端口是否正在监听（不修改当前场景）。
- Blender / Maya 连接检查退出码：`0` = 握手和端口均正常；`2` = MCP 服务正常但对应软件未启动监听；`1` = 握手失败；`3` = 未找到 runtime。

### 3. 已安装电脑更新

进入对应子目录，双击 `update.bat`：

1. 校验本地 `runtime` 是否已安装（未安装时提示先运行 `install.bat`，退出码 `3`）。
2. 显示当前已装版本与上游最新版本（PyPI 最新版或 Maya 的 GitHub `main` 最新提交），并检测正在运行的 CG 进程和监听端口。
3. 升级到最新版，并刷新本安装包管理的插件、自动启动钩子与 Codex 配置，**保留端口、绑定地址、环境变量等用户自定义设置**。
4. 更新完成后，**完全退出并重开**对应 CG 软件与 Codex 使新版本生效。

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

## 常用命令行参数与离线模式

三个安装包的 `update.bat` / `update.py` 均支持以下参数：

| 参数 | 说明 |
| --- | --- |
| `--check-only` | 仅检查当前版本、上游最新版及配置状态，不做任何修改 |
| `--dry-run` | 预览将要执行的升级与配置刷新，不做任何修改 |
| `--offline` | 仅从本地 `wheels/`（Maya 还需同目录 `MayaMCP.zip`）安装或更新 |
| `--version <版本或引用>` | 安装或回退到指定版本（Maya 支持 GitHub 标签、分支或 commit，如 `v0.1.0`） |
| `--skip-config` | 仅升级主程序/Python 包，不刷新插件、钩子与 Codex 配置 |
| `--enable` | 仅 Blender：更新后同时尝试后台重新启用插件 |
| `--self-test` | 仅在临时目录自检配置刷新逻辑 |
| `--no-pause` | 结束时不暂停（适合自动化或脚本调用） |

**离线安装 / 更新准备方式**：

在有网络的同平台（Windows 64 位、同 Python 版本）机器上预先下载全部依赖 wheel 到对应安装包目录的 `wheels/` 文件夹：

```bat
REM Houdini MCP
python -m pip download fxhoudinimcp -d Houdini-MCP-Installer\wheels

REM Blender MCP
python -m pip download mcp-for-blender -d Blender-MCP-Installer\wheels

REM Maya MCP（另需下载 GitHub 源码压缩包保存为 Maya-MCP-Installer\MayaMCP.zip）
python -m pip download "mcp<2" -d Maya-MCP-Installer\wheels
```

离线执行时可传入 `--offline`，或设置环境变量后运行：

- Houdini：`set FXHOUDINIMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`
- Blender：`set BLENDERMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`
- Maya：`set MAYAMCP_OFFLINE=1` 后运行 `install.bat` 或 `update.bat`

## 备份与排错

- **自动备份**：脚本在修改任何已有配置文件、插件或 `userSetup.py` 前，会在原文件同目录生成 `.before-<软件>-mcp-<日期>.bak` 备份（Maya 更新源码前还会将旧目录备份为 `app.before-maya-mcp-<日期>`）；内容无变化的文件不会重写。
- **错误日志**：运行失败时，查看命令行输出及对应子目录下的 `install.log` 或 `update.log`（Maya 服务端运行日志位于 `%LOCALAPPDATA%\MayaMCP\app\src\maya_mcp_server.log`）。
- **文件占用**：若升级提示文件被占用，先关闭正在使用 MCP 的 Codex 或其他客户端后重试。
- **目录清理**：安装完成后可移动或删除本仓库目录，但**不要移动或删除** `%LOCALAPPDATA%\HoudiniMCP\runtime`、`%LOCALAPPDATA%\BlenderMCP\runtime` 或 `%LOCALAPPDATA%\MayaMCP\` 下的 `runtime` 与 `app` 目录。

## 参考链接

- Houdini MCP：[healkeiser/fxhoudinimcp](https://github.com/healkeiser/fxhoudinimcp)
- Blender MCP：[ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) · [PyPI: mcp-for-blender](https://pypi.org/project/mcp-for-blender/)
- Maya MCP：[PatrickPalmer/MayaMCP](https://github.com/PatrickPalmer/MayaMCP)
