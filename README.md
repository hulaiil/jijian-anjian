# Windows 桌面极简按键

把鼠标点击、键盘组合、长按和等待串成一条序列，一键回放。

**单文件约 12 MB**，自带运行时，双击即用；不写注册表、不装服务、不设开机启动，删掉文件夹就等于卸载。

[![Release](https://img.shields.io/github/v/release/hulaiil/jijian-anjian?color=2f6fed&label=release)](../../releases/latest)
[![Downloads](https://img.shields.io/github/downloads/hulaiil/jijian-anjian/total?color=2f6fed)](../../releases)
[![License](https://img.shields.io/github/license/hulaiil/jijian-anjian?color=2f6fed)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-2f6fed)](#)
[![Size](https://img.shields.io/badge/size-%E7%BA%A6%2012%20MB-2f6fed)](#)

![界面截图](docs/screenshot.png)

## 为什么只有 12 MB

界面用 Python 自带的 tkinter，输入模拟直接调 Win32 `SendInput`，没有 Electron、没有 Qt、没有第三方运行时。打包后就是一个 exe，里面塞着 Python 解释器和图标。

| 方案 | 典型体积 |
|---|---|
| Electron 桌面应用 | 80 MB 以上 |
| Python + Qt / PySide 打包 | 40 MB 以上 |
| **本项目（tkinter + 纯标准库）** | **约 12 MB** |

## 亮点

| | |
|---|---|
| **轻** | 单文件约 12 MB，启动 1–2 秒，不占内存后台常驻 |
| **绿** | 不写注册表、不装驱动、不设开机启动，删文件夹即卸载 |
| **净** | 源码零第三方依赖，运行时不联网，数据全部留在本地 |
| **便携** | 序列、日志、导出都在 exe 同目录，整个文件夹拷走就能换机器 |

## 功能

- **鼠标**：点击（左/右/中键，1–3 次）、移动、拖动、滚轮、长按
- **键盘**：单键与组合键（`ctrl+shift+s`）、连写多键（`00`、`1+2`）、按键长按（可模拟键盘连发）、中文与多行文本输入
- **屏幕取点**：半透明全屏覆盖层，单击即取坐标
- **序列管理**：新建空白、编辑、复制、上移下移、启用禁用、保存、另存为、打开、删除、清空
- **运行控制**：全局间隔、启动延迟、循环轮数（0 = 无限）、出错策略（停止 / 跳过 / 重试）
- **全局热键**：`F9` / `Ctrl+F9` 开始，`F12` / `Ctrl+F12` 停止；被占用时自动降级为 `F8` / `F10`，窗口最小化也有效
- **运行日志**：状态灯、进度、当前行高亮、彩色日志，落盘到 `logs/`；单个日志超 2 MB 自动轮转，只保留 14 天
- **缓存清理**：一键清理运行日志与临时解压残留，不动序列、设置和导出脚本
- **导出**：一键导出按键精灵移动版 MQ 脚本

## 快速开始

### 用现成的 exe

从 [Releases](../../releases/latest) 下载最新的 `jijian-anjian-vX.Y.Z.exe`，放到任意文件夹双击即可。程序会在 exe 所在目录自动创建 `config/`、`logs/`、`exports/`。

### 从源码运行

需要 Python 3.10 或更高版本（安装时保留 tcl/tk 组件）：

```bash
python main.py
```

Windows 下也可以直接双击 `启动工具.bat`，它会自动挑选带 tkinter 的解释器。

## 基本用法

1. 点「＋ 添加动作」，选择类型后填参数；鼠标类动作可点「屏幕取点」直接取坐标
2. 键盘动作在弹窗里点「录制」，按一下想要的组合键即可填入（只抓取按键，不录制操作过程）
3. 在右侧设置全局间隔（每步之间的停顿）与启动延迟（留出切换窗口的时间）
4. 按 `F9` 或点「开始运行」，`F12` 随时停止
5. 点「保存」，序列存到 `config/sequences/<名字>.json`

每一步的实际停顿 = 该步的「执行后延迟」+「全局间隔」。

## 动作类型

| 类型 | 参数 |
|---|---|
| 鼠标点击 | 坐标、按键、点击次数 |
| 鼠标移动 | 坐标、耗时（0 = 瞬移） |
| 鼠标拖动 | 起点、终点、耗时、按键 |
| 鼠标滚轮 | 滚动格数（正数向上） |
| 鼠标长按 | 坐标、按键、按住时长 |
| 键盘按键 | 按键或组合键（支持 `00` 这类连写） |
| 按键长按 | 按键或组合键、按住时长、连发间隔 |
| 输入文本 | 文本、字符间隔 |
| 等待 | 毫秒 |

## 适合 / 不适合

**适合**：重复点击、批量确认、固定顺序的按键流程、需要精确坐标的桌面操作。

**不适合**：需要识别屏幕内容再决定下一步的场景（本工具不做找图、找色、OCR），这类需求请用按键精灵、AutoHotkey 等带图像识别的方案。

## 数据目录

| 路径 | 内容 |
|---|---|
| `config/sequences/*.json` | 动作序列 |
| `config/settings.json` | 界面与运行参数 |
| `logs/run-YYYYMMDD.log` | 运行日志 |
| `exports/*.mq` | 导出的 MQ 脚本 |

这些目录不提交到仓库，程序启动时自动创建。

## 自行打包 exe

双击 `打包exe.bat`。首次运行会在项目内创建 `.build_venv` 并安装 PyInstaller（走国内镜像），之后每次十几秒即可生成 `按键序列工具.exe`。

手动打包等价于：

```bash
python -m PyInstaller --onefile --windowed --name 按键序列工具 \
  --icon assets/icon.ico --add-data "assets/icon.ico;assets" \
  --distpath . --paths . main.py
```

## 目录结构

```
main.py                 入口：DPI 感知、异常兜底、单实例互斥
app/models.py           动作类型注册表（加动作只需改这里）
app/win_input.py        SendInput 封装：鼠标 / 键盘 / 坐标校验
app/engine.py           后台线程执行器（@register 注册动作实现）
app/storage.py          序列 / 设置 / 日志持久化
app/hotkey.py           全局热键
app/mq_export.py        导出按键精灵 MQ 脚本
app/ui/                 主题、主窗口、动作弹窗、全屏取点层
assets/icon.ico         应用图标
```

## 注意事项

- 以管理员权限运行的程序（部分游戏、系统工具）会拦截普通进程的输入注入，日志里会提示「系统拒绝了输入注入」。
- 少数游戏对合成输入有额外校验，个别功能可能无效。
- 单文件 exe 由 PyInstaller 打包，个别杀毒软件可能误报，加入信任即可；也可用源码方式运行。
- 坐标使用物理像素，多显示器 / 缩放环境下以实际取点结果为准。
- 请仅在你有权操作的环境中使用，并遵守目标软件的服务条款。

## 许可证

[MIT](LICENSE)
