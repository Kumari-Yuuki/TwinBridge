<div align="center">

<img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/logo.png" alt="TwinBridge" width="132" height="132" />

# TwinBridge

**Windows 分体蓝牙手柄桥接工具**

通过蓝牙 LE 在 Windows 10/11 上原生连接 Switch 2 Joy-Con 2（L/R）与 NYXI霓汐星磁Ultra，一键桥接为虚拟 **Joy-Con (L/R)** 或 **Xbox 360 Pro** 手柄。

<p><b>简体中文</b> &nbsp;|&nbsp; <a href="README.en.md">English</a></p>

![Platform](https://img.shields.io/badge/Windows-10%2F11%20x64-0078D6?style=flat-square&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![.NET](https://img.shields.io/badge/.NET%2010-Bundled-512BD4?style=flat-square&logo=dotnet&logoColor=white)
![License](https://img.shields.io/badge/License-GPL--3.0-22C55E?style=flat-square)
![BLE Pairing](https://img.shields.io/badge/BLE-No%200x15%20Overwrite-00C6E6?style=flat-square&logo=bluetooth&logoColor=white)

[核心特性](#features) •
[界面预览](#screenshots) •
[工作架构](#architecture) •
[模式对比](#modes) •
[快速开始](#quick-start) •
[快捷操作](#hotkeys) •
[进阶指南](#advanced) •
[常见问题](#faq) •
[支持项目](#sponsor) •
[免责声明](#license)

</div>

> [!TIP]
> **零配置开箱即用 · 完整保留主机配对**：发行版压缩包已内置 `.NET 10` 运行时与虚拟桥接组件，无需配置 `.env` 或手动安装 Python / .NET；整个协议握手**从不发送 `0x15` 蓝牙配对指令**，不会覆盖手柄原有的 Switch 2 主机配对记录。

---

<a id="features"></a>
## ✨ 核心特性

- **双协议自动握手（BLE 原生直连）**
  - 优先协商官方 Switch 2 Joy-Con 2 `Report 0x05`（逐条校验 `cmd_id` + `sub_id` ACK、拒绝自动重试、特征掩码 `0x37` 与 IMU 未激活自动补发使能）。
  - 未收到 `0x05` 报文时自动无缝回退至 NYXI霓汐星磁Ultra 的 `Report 0x07/0x08` 协议。
- **双虚拟手柄输出后端，支持运行期热切换**
  - **Joy-Con (L/R)（默认）**：通过 [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro) 创建 `VID 057E / PID 2006·2007` 双虚拟手柄（170B 真机描述符），SDL2 / SDL3 / Steam / 模拟器自动组合成 `Joy-Con (L/R)`，支持 **6 个 SDL 传感器（6 轴 IMU）** 与 **HD 震动 2**。
  - **Xbox 360 Pro**：通过可选的 `ViGEmBus` 驱动提供 **3 子帧立体声 HD 震动合成（`hd_stereo`）**、**2D 圆形径向摇杆死区与曲线**、**陀螺仪瞄准**、**右手光学鼠标**、**截图键 `F12`**、**`GL/GR` 背键映射**与 **`SR` ~15Hz 连发**。
- **6 页面双主题图形控制中心（PyQt6）**
  - 实时切换 **Steam Classic** 与 **Apple Liquid Glass** 双风格，支持**深色 / 浅色 / 跟随系统**与 **Clear / Tinted** 玻璃材质。
  - 内置 6 个功能页面：**概览与模式切换**、**按键与输入测试**、**摇杆与陀螺仪校准**、**HD 震动与按键映射**、**外观与语言设置**、**系统诊断与日志**（含一键安装 ViGEmBus 与残留虚拟设备清理）。
  - 支持**简体中文 / English 实时双语切换**（默认跟随 Windows 系统语言，可通过顶栏地球快捷按钮、「外观与语言」页及系统托盘菜单随时切换）。
- **稳定性与延迟专项优化**
  - **官方 Joy-Con 2 电量校准**：通过 `0x000E`（`Report 0x07/0x08`）`NOTIFY` 短采样读取固件 `Power Info` 字节，解决 `Report 0x05` 电压换算误报 `0%` 的问题（后台每 90 秒自动刷新）。
  - **Intel AX201 掉回报率与失衡联合防护**：针对部分 Intel 无线蓝牙网卡（如 AX201 旧驱动 `22.10.0.2`）在锁定 `ThroughputOptimized` 约 100 秒后静默跌至 `<15Hz` 或单侧失衡的问题，内置双边同步联合刷新（`75s` 主动预防、`<30Hz` 异常自愈、严重失衡自动重平衡）。

---

<a id="screenshots"></a>
## 🖼️ 界面预览

<table>
  <tr>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/steam_dark_overview.webp" alt="Steam Classic 深色概览页" /><br />
      <sub><b>Steam Classic（深色）</b> · 直角化桌面设置风格、电量与充电指示及模式热切换</sub>
    </td>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/lg_dark_overview.webp" alt="Liquid Glass 深色概览页" /><br />
      <sub><b>Liquid Glass（深色）</b> · 通透毛玻璃悬浮导航、柔滑高斯阴影与双侧状态面板</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/lg_light_overview.webp" alt="Liquid Glass 浅色概览页" /><br />
      <sub><b>Liquid Glass（浅色）</b> · 无伪影圆角卡片、柔滑侧栏阴影与明亮桌面材质</sub>
    </td>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/lg_dark_input.webp" alt="按键与输入测试页" /><br />
      <sub><b>按键与输入测试</b> · 实时矢量手柄高亮、摇杆与体感监测</sub>
    </td>
  </tr>
  <tr>
    <td align="center" colspan="2">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/tray_menu_dual.webp" alt="双皮肤系统托盘菜单" width="860" /><br />
      <sub><b>双皮肤系统托盘菜单（ThemedTrayMenu）</b> · 随皮肤实时切换 Liquid Glass 圆角毛玻璃（浅 / 深）与 Steam Classic 直角风格</sub>
    </td>
  </tr>
</table>

---

<a id="architecture"></a>
## 🏗️ 工作架构

```mermaid
flowchart LR
    HW["Switch 2 Joy-Con 2<br/>/ NYXI霓汐星磁Ultra (L/R)"] -->|"BLE (无 0x15 配对指令)"| BLE["双协议 BLE 引擎<br/>Report 0x05 / 0x07·0x08"]
    BLE --> WD["电量校准 & 联合回报率守护<br/>(0x000E + ThroughputOptimized)"]
    WD --> SVC["BridgeService<br/>(运行期热切换与状态分发)"]

    SVC -->|"Joy-Con 1 模式（默认）"| JC["HmBridge (.NET 10, GPL-3.0)<br/>+ HIDMaestro.Core (MIT)"]
    SVC -->|"Xbox 360 Pro 模式"| XB["Xbox Pro 引擎<br/>+ ViGEmBus (可选)"]

    JC --> OUT1["虚拟 Joy-Con (L/R)<br/>VID 057E / PID 2006·2007<br/>6 轴 IMU + HD 震动 2"]
    XB --> OUT2["虚拟 Xbox 360 手柄<br/>立体声 HD 震动 + 体感瞄准 + 光学鼠标"]

    OUT1 --> APP["Steam / SDL2·SDL3 / 模拟器"]
    OUT2 --> GAME["全平台 PC / Xbox 游戏"]
```

---

<a id="modes"></a>
## ⚖️ 双输出模式对比

| 特性维度 | Joy-Con (L/R)（默认） | Xbox 360 Pro |
| :--- | :--- | :--- |
| **虚拟设备标识** | `VID 057E / PID 2006 (L) & 2007 (R)` | 标准 XInput Xbox 360 控制器 |
| **驱动 / 运行时依赖** | **内置 `.NET 10` + `HIDMaestro.Core`（免安装）** | 需安装 `ViGEmBus v1.22.0`（诊断页支持一键安装） |
| **摇杆标定** | viiper 标定（`center=2048 / travel=2047 / phys=900 / deadband=96`） | 2D 圆形径向死区（`0.0~0.3`）+ 可调响应曲线（`0.5~2.2`） |
| **陀螺仪 / 6 轴体感** | 原生 6 个 SDL 传感器（左右加速度计 + 陀螺仪） | 陀螺仪瞄准（映射右摇杆或相对鼠标，`off / ads / always`） |
| **震动反馈** | HD 震动 2 透传 | 3 子帧合成：`hd_stereo`（默认）/ `hd_mono` / `basic` |
| **特色功能** | Steam / 模拟器原生识别，170B 真机描述符 | 右手光学鼠标、截图键 `F12`、`GL/GR` 映射、`SR` 15Hz 连发、布局切换 |
| **推荐场景** | Steam Input、Switch / 多平台模拟器、体感游戏 | 原生仅支持 XInput 的 PC 大作、射击游戏体感辅助 |

---

<a id="quick-start"></a>
## 🚀 快速开始

### 方式一：零配置开箱即用（推荐）

> 无需配置 `.env`，无需手动安装 Python、.NET 或额外插件。

1. 前往 GitHub Releases 下载 **`Hyperion3PC-win-x64.zip`** 并完整解压到任意目录。
2. 双击运行 **`Hyperion3PC.exe`**（按提示授予管理员权限，用于创建虚拟手柄设备）。
3. 唤醒手柄等待自动连接：
   - **NYXI霓汐星磁Ultra**：轻按左右手柄任意键唤醒即可。
   - **Switch 2 Joy-Con 2**：首次连接长按滑轨内侧 **SYNC 键 3 秒**至跑马灯闪烁；后续轻按任意键重连。

- **Joy-Con (L/R) 模式**开箱即用，直接打开 Steam / 模拟器即可识别。
- **Xbox 360 Pro 模式**若提示缺少 `ViGEmBus` 驱动，打开软件第 6 页 **「系统诊断与日志」→「一键安装 ViGEmBus 驱动」** 即可自动下载并启动官方安装向导。

### 方式二：源码一键启动（自动配环境）

下载或解压源码后，直接双击根目录的 **[start.bat](start.bat)**：
- 首次运行会自动检测 Python、创建 `.venv` 并安装 [requirements.txt](requirements.txt) 依赖，随后弹出图形界面。
- 也提供了命令行快速启动脚本：[start_joycon1.bat](start_joycon1.bat)（Joy-Con 1 模式）与 [start_xbox.bat](start_xbox.bat)（Xbox 360 Pro 模式）。

### 系统与硬件要求

| 项目 | 最低要求 |
| :--- | :--- |
| **操作系统** | Windows 10 / Windows 11（64 位） |
| **权限** | 管理员权限（仅用于创建虚拟手柄节点） |
| **蓝牙** | 支持 BLE 5.0+ 的蓝牙适配器（如 Intel AX201 建议升级至较新驱动） |
| **源码运行** | Python 3.12+（发行版 `.exe` 无需安装） |
| **Xbox 模式可选驱动** | [ViGEmBus](https://github.com/nefarius/ViGEmBus) `v1.22.0`（GUI 内支持一键安装） |

---

<a id="hotkeys"></a>
## 🎮 Xbox 360 Pro 快捷操作与按键映射

| 按键 / 组合 | 功能说明 |
| :--- | :--- |
| **`C`（短按）** | 循环切换陀螺仪瞄准模式：`off` → `ads`（ZL 开镜生效）→ `always`（常开） |
| **`C + R`** | 开关右手**光学鼠标模式**（附触觉提示脉冲） |
| **`截图键（Capture）`** | 发送 Win32 **`F12`**（适配 Steam 快速截图） |
| **`SR`（左右侧键）** | 按住触发约 `15 Hz` 连发（可配置开关） |
| **`SL`（左右侧键）** | 映射肩键 `LB` / `RB` |
| **`GL` / `GR`（背键）** | 支持自定义映射为 `ls / rs / a / b / x / y / lb / rb / none`（仅对上报独立背键报文的设备生效；NYXI霓汐星磁Ultra 请使用板载 `T + GL/GR` 或 KeyLinker） |
| **ABXY 布局** | 支持一键切换 **Xbox 物理位置**（下=A、右=B）与 **任天堂文字**（A=A、B=B） |

---

<a id="advanced"></a>
## 🛠️ 进阶与开发者指南

> 为兼容既有配置与脚本，内部入口文件名（`hyperion3_pc.py`、`Hyperion3PC.spec`、`Hyperion3PC-win-x64.zip`）与 `HYPERION_*` 环境变量保持不变。

<details>
<summary><b>手动安装与 CLI / GUI 命令行参数</b></summary>

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt      # 运行依赖
# pip install -r requirements-dev.txt  # 额外包含 PyInstaller 与 PySDL2（打包/实测）

# 启动图形界面
.\.venv\Scripts\pythonw.exe gui_main.py
.\.venv\Scripts\python.exe gui_main.py --mode xbox --config .\my_config.json --env-file .\.env --port 3250

# CLI 模式 - Joy-Con 1（默认）
.\.venv\Scripts\python.exe hyperion3_pc.py --mode joycon1 --phys-travel 900 --stick-deadband 96 --port 3250

# CLI 模式 - Xbox 360 Pro（基于 config.json 并覆盖指定参数）
.\.venv\Scripts\python.exe hyperion3_pc.py --mode xbox --use-config --deadzone 0.05 --response-curve 1.0 --xbox-rumble-mode hd_stereo

# CLI 模式 - 体感与光学鼠标参数示例
.\.venv\Scripts\python.exe hyperion3_pc.py --mode xbox --gyro-aim ads --gyro-target stick --gyro-sens 2.5 --optical-mouse --no-sr-turbo --no-sync-ble-rate
```

> 使用 `gui_main.py --smoke-test` 可离线自检全部 6 个 UI 页面与依赖状态；附加 `--cli` 可直接透传 `hyperion3_pc.py` 的全部参数。

</details>

<details>
<summary><b>可选环境变量（<code>.env</code>）</b></summary>

普通用户无需创建 `.env`；如需自定义路径或端口，可复制 [.env.example](.env.example) 为 `.env`：

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `HYPERION_DEFAULT_MODE` | `joycon1` | 首次无 `config.json` 时的默认输出模式（`joycon1` / `xbox`） |
| `HYPERION_CONFIG_PATH` | `./config.json` | 自定义 `config.json` 路径 |
| `HYPERION_LOG_PATH` | `./hyperion3_debug.log` | 自定义调试日志路径 |
| `HYPERION_HMBRIDGE_PORT` | `3250` | `HmBridge` 本地 TCP 通信端口 |
| `HYPERION_DOTNET_PATH` | 自动探测 | 自定义 `dotnet.exe` 路径或目录 |
| `HYPERION_HMBRIDGE_DIR` | `./hidmaestro_bridge/bin` | 自定义 `HmBridge` 二进制目录 |
| `HYPERION_PROFILES_DIR` | `./hidmaestro_profiles` | 自定义 `joycon-l/r.json` 描述符目录 |
| `HYPERION_DOTNET_DIR` | `./.dotnet` | `build_exe.py` 打包时拷贝的 `.NET` 运行时目录 |
| `HYPERION_BUILD_SKIP_DOTNET` | `0` | 设为 `1` 时打包跳过内置 `.NET` |
| `HYPERION_PYTHON` | 自动探测 | `start*.bat` 启动器使用的 Python 可执行文件 |
| `HYPERION_SKIP_HW_TESTS` | `0` | 设为 `1` 时跳过 ViGEm / HIDMaestro / SDL2 硬件实测 |
| `HYPERION_UI_PREVIEW_DIR` | 临时目录 | `tests/verify_gui.py` UI 预览截图保存目录 |

</details>

<details>
<summary><b>打包发行版（<code>.exe</code> / <code>.zip</code>）与重编译 <code>HmBridge</code></b></summary>

```powershell
# 生成完整开箱即用发行版（含内置 .NET 10、LICENSE 与 THIRD_PARTY_NOTICES.md）
.\.venv\Scripts\python.exe build_exe.py --zip

# 精简版（跳过内置 .NET 10，目标机器依赖系统运行时）
.\.venv\Scripts\python.exe build_exe.py --distpath dist_lite --skip-dotnet

# 重编译 hidmaestro_bridge/src/HmBridge.csproj（需 .NET 10 SDK）
dotnet build -c Release -o hidmaestro_bridge/buildout hidmaestro_bridge/src/HmBridge.csproj
Copy-Item hidmaestro_bridge/buildout/HmBridge.* hidmaestro_bridge/bin/ -Force
Remove-Item hidmaestro_bridge/buildout -Recurse -Force
```

</details>

<details>
<summary><b>运行自动化测试</b></summary>

```powershell
# 完整实机测试（需要管理员权限、ViGEmBus、HIDMaestro、PySDL2）
.\.venv\Scripts\python.exe tests\verify_all.py
.\.venv\Scripts\python.exe tests\verify_gui.py

# 无硬件 / CI 离线测试
$env:HYPERION_SKIP_HW_TESTS='1'; .\.venv\Scripts\python.exe tests\verify_all.py; .\.venv\Scripts\python.exe tests\verify_gui.py
```

</details>

<details>
<summary><b>项目目录结构</b></summary>

```text
TwinBridge/
├── .github/                    # GitHub Actions CI 工作流、Issue 表单与 PR 模板
├── assets/                     # 扁平化矢量图标 (logo.svg / logo.png / hyperion3.ico) 与 UI 预览图
├── core/                       # 纯协议解析层、BLE 引擎、后端接口与虚拟手柄后端
│   ├── backend_base.py         #   ControllerBackend 策略接口协议
│   ├── jc2_packets.py          #   纯 Python 报文定义、Report 0x05/0x07·0x08 解析与 IMU 算法（零 BLE 依赖）
│   ├── jc2_protocol.py         #   异步 NyxiBleManager、0x000E 电量采样与 AX201 回报率守护
│   ├── backend_joycon1.py      #   HIDMaestro 虚拟双 Joy-Con 1 后端
│   ├── backend_xbox.py         #   ViGEmBus Xbox 360 Pro 后端（立体声 HD 震动 / 陀螺仪 / 光学鼠标 / 连发）
│   ├── bridge_service.py       #   运行期热切换与统一快照服务
│   ├── config_store.py         #   JSON 配置持久化与校验
│   ├── i18n.py                 #   零依赖中英双语本地化与系统语言自动检测
│   ├── rumble_hd.py            #   HD 震动 2 编码与双侧发送调度
│   ├── xbox_hd_rumble.py       #   Xbox 3 子帧立体声 HD 震动合成器
│   ├── stick_cal.py / imu_proc.py  # viiper 摇杆标定与 IMU 坐标转换
│   └── env_config.py / runtime_paths.py / device_cleanup.py
├── gui/                        # PyQt6 (GPL v3) 双主题控制中心
│   ├── theme/                  #   模块化 Design Tokens、QSS 缓存、DWM 背景绘制、矢量图标与自定义控件
│   ├── steam_theme.py          #   向后兼容 gui.theme 的重导出门面
│   ├── window_components.py    #   可复用概览卡片、滚动容器与淡入淡出转场组件
│   ├── widgets_visualizer.py   #   实时矢量手柄图、摇杆示波器与 IMU 可视化
│   └── main_window.py          #   6 页面主窗口与系统托盘集成
├── hidmaestro_bridge/          # src/: 原创 GPL-3.0-or-later HmBridge；bin/: 编译产物与 HIDMaestro.Core.dll
├── hidmaestro_profiles/        # HIDMaestro (MIT) 真机描述符 joycon-l.json / joycon-r.json
├── docs/PROTOCOL_REFERENCES.md # 协议细节、电量采样与 Intel AX201 稳定性分析
├── scripts/find_python.cmd     # Python 环境探测脚本
├── tools/                      # 独立 BLE 扫描 / 握手 / 抓流诊断脚本
├── tests/                      # 协议、GUI 性能与实机验证套件
├── pyproject.toml              # PEP 621 项目元数据、Ruff 与 pytest 配置
├── gui_main.py / hyperion3_pc.py  # GUI（--smoke-test / --cli）与 CLI 入口
├── build_exe.py / Hyperion3PC.spec  # PyInstaller 打包脚本（--zip）
├── start.bat / start_joycon1.bat / start_xbox.bat  # Windows 一键启动与自举脚本
├── CONTRIBUTING.md / SECURITY.md / CHANGELOG.md    # 贡献指南、安全策略与更新日志
├── LICENSE / THIRD_PARTY_NOTICES.md                # GPL v3.0 协议与第三方声明
└── README.md / README.en.md                      # 默认中文与英文双语文档
```

</details>

---

<a id="faq"></a>
## ❓ 常见问题（FAQ）

<details>
<summary><b>连接 PC 后，手柄还能直接连回 Switch 2 主机吗？</b></summary>

可以。TwinBridge 在 BLE 握手中严格**不发送 `0x15` 蓝牙配对指令**，不会改动或覆盖手柄内保存的主机配对密钥。断开 PC 工具后按原按键唤醒即可无缝连回主机。

</details>

<details>
<summary><b>为什么使用约 2 分钟后回报率突然暴跌到 10Hz 以下，或者左右回报率不一致？</b></summary>

这是部分 Windows 机器上的 Intel 无线蓝牙网卡（例如 AX201 旧驱动 `22.10.0.2`）在 `ThroughputOptimized` 模式下存在的已知静默限流现象（系统 API 仍报告 `15.0 ms`）。TwinBridge 已内置双边联合刷新守护（`75s` 主动预防、`<30Hz` 自动自愈与失衡重平衡），同时建议将 Intel 蓝牙驱动更新至较新版本以获得最佳体验。

</details>

<details>
<summary><b>为什么官方 Joy-Con 2 电量之前总是显示 0%？</b></summary>

官方 Joy-Con 2 在 `Report 0x05` 中的电压字段数值区间与常规锂电池曲线不同；TwinBridge 现已改为通过 `0x000E` 的 `NOTIFY` 通道定时短采样任天堂固件校准后的 `Power Info` 字节（每 90 秒刷新），以准确反映真实电量与充电状态。

</details>

<details>
<summary><b>切换到 Xbox 360 模式提示缺少 ViGEmBus 怎么办？</b></summary>

请打开软件第 6 页 **「系统诊断与日志」**，点击 **「一键安装 ViGEmBus 驱动」**，软件会自动下载官方 `ViGEmBus v1.22.0` 安装程序并拉起向导；安装完成后重新切回 Xbox 模式即可。

</details>

<details>
<summary><b>NYXI霓汐星磁Ultra 的 GL / GR 背键为什么无法在软件里单独映射？</b></summary>

软件内的 `GL / GR` 自定义映射仅在手柄固件上报独立背键报文时生效。NYXI霓汐星磁Ultra 的背键由手柄板载处理，请直接通过手柄的 `T + GL` / `T + GR` 或官方 KeyLinker 应用配置映射。

</details>

<details>
<summary><b>异常退出后系统里残留了虚拟 Joy-Con 设备怎么清理？</b></summary>

重新以管理员身份打开 TwinBridge，在第 6 页 **「系统诊断与日志」** 中点击清理残留虚拟设备按钮即可移除残留的 `VID 057E / PID 2006·2007` 虚拟节点。

</details>

---

<a id="sponsor"></a>
## ☕ 支持与赞赏

TwinBridge 基于 **GPL-3.0** 协议完全免费开源，由作者利用业余时间持续维护。如果它帮你解决了 Windows 上连接分体手柄的麻烦，欢迎给项目点一个 ⭐ **Star**，或通过以下渠道自愿赞赏支持后续开发：

<!-- Ko-fi & domestic QR sponsorship -->
- **海外 / 国际用户 · Ko-fi**：[https://ko-fi.com/kumariyuuki](https://ko-fi.com/kumariyuuki)

<details>
<summary><b>点击展开微信支付 / 支付宝赞赏码</b></summary>
<br/>
<div align="center">
<table>
  <tr>
    <td align="center">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/sponsor-wechat.png" width="200" alt="微信支付赞赏码" /><br/>
      <sub><b>微信支付</b></sub>
    </td>
    <td align="center">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/sponsor-alipay.png" width="200" alt="支付宝赞赏码" /><br/>
      <sub><b>支付宝</b></sub>
    </td>
  </tr>
</table>
</div>
</details>

> 赞赏纯属自愿，不附带额外商业承诺或专有授权，TwinBridge 的全部功能始终按 GPL-3.0 免费开放。

---

<a id="license"></a>
## 📜 许可证与免责声明

### 开源许可
- TwinBridge 源代码（含 `hidmaestro_bridge/src/` 原创 C# 桥接器 `HmBridge`）采用 **[GNU General Public License v3.0 (GPL v3)](LICENSE)**，与 **PyQt6（GPL v3）** 完全兼容。
- `HIDMaestro.Core.dll` 与 `joycon-l/r.json` 来自 [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro)（**MIT**，内嵌 **BSD 2-Clause** 的 `usbip-win2` 并引用 **BSD 3-Clause** 的 `DsHidMini`）。
- 完整第三方许可与版权声明请参阅 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 社区与工程文档：[CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md)。

### 免责声明（Disclaimer）
- **非官方与无关联声明**：TwinBridge 为独立的社区开源工具，仅用于个人学习、研究与硬件互操作性测试。本项目**与任天堂株式会社（Nintendo Co., Ltd.）、霓汐星磁（NYXI）及其任何关联公司均无任何隶属、合作、授权、赞助或背书关系**。
- **商标归属**：`Nintendo`、`Switch`、`Switch 2`、`Joy-Con` 等为任天堂株式会社的注册商标或商标；`NYXI`、`霓汐`、`星磁`、`Hyperion` 等为 NYXI / 霓汐星磁及其各自权利人的商标；`Xbox`、`Windows`（Microsoft）、`Steam`（Valve）、`Apple` 等其余提及的名称均为各自权利人的商标。本仓库仅在客观说明硬件/软件兼容性时进行指示性引用。
- **按现状提供与责任限制**：依据 [GPL v3](LICENSE) 第 15–16 条，本软件按“现状（AS IS）”提供，不附带任何明示或暗示的担保（包括但不限于适销性、特定用途适用性及不侵权担保）。在任何情况下，作者与贡献者均不对因使用或无法使用本软件（包括但不限于系统或驱动异常、蓝牙连接中断、硬件故障、数据丢失或第三方游戏/平台风控等）所引起的任何直接、间接、附带或后果性损失承担责任。
- **合法使用与风险自负**：本工具不包含、不分发任何硬件厂商的专有固件、加密密钥或版权资产，也不提供或鼓励任何绕过平台安全校验、反作弊或访问控制的功能。使用者须自行确保仅在合法持有的设备上使用，遵守当地法律法规及相应硬件/平台服务条款，并在启用内核级虚拟驱动（如 `HIDMaestro` 内嵌的 `usbip-win2` 或可选的 `ViGEmBus`）前自行评估风险。
- **权利人通知**：如任何权利人认为本仓库中的内容侵犯了其合法权益，请通过 GitHub Issue 联系维护者，核实后将及时处理。
