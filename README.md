# Privacy Guard · 摄像头防偷窥

一个 Windows 后台常驻的「防偷窥」小工具：摄像头持续观察屏幕前方，**只要发现有人正对屏幕、而且不是你**，约 0.4 秒后立刻弹出 **「检测到有人偷窥屏幕」**，并把整个桌面替换成强模糊遮罩，挡住正在看的内容。

![遮罩效果](docs/overlay_preview.png)

> 纯本地运行，不联网、不上传画面、不保存监控录像。人脸模型随项目附带，不依赖 AMD 显卡或任何厂商驱动。

---

## 1. 功能一览

| 功能 | 说明 |
|---|---|
| 后台监控 | 托盘常驻，无主窗口，不打扰正常使用 |
| 陌生人判定 | YuNet 检测人脸 + SFace 身份比对，区分主人 / 陌生人 |
| 正对屏幕判断 | 用 5 个面部关键点估计头部左右转动，侧脸/低头不算“在看屏幕” |
| 立即遮挡 | 全屏模糊 + 压暗 + 警告面板，覆盖全部显示器、置顶 |
| 弹窗提示 | 顶部红色提示条「检测到有人偷窥屏幕」+ 系统提示音 + 托盘气泡 |
| 自动解除 | 画面恢复安全 2.5 秒后自动撤掉遮罩（可关） |
| 手动解除 | 点击遮罩上的按钮，或按 `Ctrl+Alt+U`；之后静默 5 秒避免反复弹 |
| 一键暂停 | 托盘菜单或 `Ctrl+Alt+P`，暂停时摄像头完全释放 |
| 主人登记 | 图形向导自动采集 24 个样本，也支持用一组照片离线建档 |
| 可调参数 | 灵敏度、触发时长、遮罩强度、刷新率等全部在 `config.json` |
| 图形设置 | 托盘 → 设置…，滑杆调阈值/遮罩/提示，不用手工改 JSON |
| 解除密码 | 可选：点按钮或按热键解除遮罩时，需要输入 4~8 位数字密码 |
| 主人验证解除 | 可选：解除遮罩时必须摄像头认出主人本人（可用密码兜底） |
| 阈值校准 | 托盘 → 阈值校准…，用真实画面测本人/他人的相似度，自动给出建议阈值 |
| 免安装版 | `dist\PrivacyGuard\PrivacyGuard.exe`，配置和档案都放在 exe 旁边 |
| 低占用运行 | OpenCV 线程限 1~2、检测输入缩到 320、空闲自动降频，不和 ComfyUI/大模型抢资源 |
| 开机自启 | 托盘勾选即可写入 `HKCU\...\Run`（静默启动） |

---

## 2. 与 AMD Privacy View 的相似与不同

| | AMD Privacy View | 本项目 |
|---|---|---|
| 硬件 | 需要较新的 AMD Ryzen AI 平台 | 任意带摄像头的 Windows 电脑 |
| 识别 | 厂商模型，闭源 | OpenCV YuNet + SFace，开源、可替换 |
| 触发策略 | 检测多人注视 | 陌生人持续正对屏幕 **或** 主人与陌生人同框 |
| 遮挡 | 厂商实现的模糊层 | 截屏 → 强模糊 → 全屏置顶遮罩（可调强度/刷新率） |
| 定制 | 有限 | JSON 全量可调 + 源码可改 |
| 隐私 | 厂商软件策略 | 无任何网络代码，模型/特征/日志全在本地 |

---

## 3. 工作原理

```
摄像头 640×480 @ ~8-12fps
        │
        ▼
YuNet 人脸检测 ──► 每张脸：置信度、位置、5 个关键点
        │
        ├─ 鼻尖相对两眼中点的偏移 → 头部左右转动 yaw
        │     |yaw| ≤ 0.35 且人脸足够大 → 认为“正对屏幕”
        │
        ├─ SFace 提取 128 维特征 ──► 与主人档案求余弦相似度
        │     相似度 ≥ 0.40 → 主人；否则 → 陌生人
        │
        ▼
判定状态机（防抖）
   陌生人持续 ≥ trigger_seconds → 告警，进入 ALERT
   画面安全持续 ≥ clear_seconds → 自动解除
   手动解除 → 冷却 cooldown_seconds
        │
        ▼
告警动作
   1. 立即截取所有显示器画面（在遮罩出现之前）
   2. 缩到 12% → 高斯模糊 → 放大 → 压暗 45%
   3. 全屏无边框置顶窗口贴上模糊图 + 警告面板
   4. 顶部提示条 “检测到有人偷窥屏幕” + 提示音 + 托盘气泡
```

细节：

- **遮罩不会拍到自己**：遮罩窗口设置了 `WDA_EXCLUDEFROMCAPTURE`，截屏 API 看不到它，所以需要时能安全地重新截取“真实桌面”刷新背景；即使系统不支持该特性，首帧也在窗口创建前截取，绝不会递归拍到黑屏。
- **遮罩默认是“冻结”的**：抓一次当前屏幕做背景，内容已不可读。把 `overlay_refresh_seconds` 设为 `1~2` 可定期刷新（CPU 占用略升）。
- **多显示器**：按虚拟桌面几何铺满（本机 2560×1600 + 1920×1080 实测覆盖完整）。
- **判定线程与界面线程完全分离**：检测在线程里跑，界面只从队列收事件，避免 Tk 跨线程崩溃。

---

## 4. 目录结构

```
privacy/
├── privacy_guard/               # 程序包
│   ├── __main__.py              # 命令行入口（--check / --demo / --enroll-images）
│   ├── app.py                   # 主控：线程/事件/托盘/热键/登记窗口调度
│   ├── monitor.py               # 摄像头线程 + 判定状态机
│   ├── detector.py              # YuNet 检测 + 注意力估计 + SFace 比对
│   ├── overlay.py               # 全屏模糊遮罩、顶部提示条、截屏与模糊算法
│   ├── enroll.py                # “登记主人”图形向导
│   ├── owner.py                 # 主人特征档案（npz，余弦相似度）
│   ├── camera.py                # 摄像头打开/重试
│   ├── tray.py                  # 系统托盘图标与菜单
│   ├── settings.py              # 图形设置窗口 + 解除密码对话框
│   ├── verify.py                # “必须主人本人”人脸验证对话框
│   ├── calibrate.py             # 阈值校准窗口（测本人/他人相似度）
│   ├── security.py              # 解除密码的加盐哈希与校验
│   ├── hotkeys.py               # 全局热键
│   ├── config.py                # 配置读写与校验
│   ├── winutil.py               # DPI、多显示器、开机自启、提示音
│   └── paths.py                 # 路径约定
├── models/
│   ├── face_detection_yunet_2023mar.onnx        # 232 KB
│   └── face_recognition_sface_2021dec.onnx      # 37 MB
├── assets/
│   ├── privacy_guard_round.ico  # 圆形透明底图标（exe/快捷方式/窗口）
│   └── privacy_guard_round_512.png
├── tests/                       # 76 个自动化测试 + 测试图片/视频
├── docs/overlay_preview.png     # 遮罩效果图
├── docs/settings_preview.png    # 设置窗口截图
├── config.example.json          # 默认配置示例
├── privacy_guard.spec           # PyInstaller 打包配置
├── requirements.txt
├── setup.bat                    # 一键建虚拟环境 + 装依赖
├── build_exe.bat                # 打包免安装 exe + zip
├── build_installer.bat          # 打包安装包（Inno Setup 分支）
├── installer/privacy_guard.iss  # Inno Setup 安装脚本
├── tools/                       # 构建脚本（安装包、校验）
├── USAGE.md                     # 使用说明书（面向普通用户）
├── run.bat                      # 静默启动（推荐双击）
├── run_console.bat              # 带控制台启动，便于看日志
├── run.pyw                      # 供 run.bat / 开机自启调用
└── dist/PrivacyGuard/           # 打包产物（免安装，整个文件夹可拷走）
```

---

## 5. 安装与启动

> 📖 **完整使用手册（面向普通用户）见 [USAGE.md](USAGE.md)**：安装截图、托盘菜单、设置逐项说明、阈值校准、故障排查、卸载清理。

### 方式 A：安装包（推荐）

下载 `PrivacyGuard-Setup.exe`（[最新 Release](https://github.com/xici001/privacy-guard/releases/latest)），双击安装：

- 默认装到 `%LOCALAPPDATA%\Programs\Privacy Guard`，普通用户即可，无需管理员；
- 可选创建桌面快捷方式、开机自启；
- 可写入卸载信息，之后在「设置 → 应用」里可卸载；
- 首次启动约 10~20 秒解压（约 230 MB 程序文件）。

### 方式 B：免安装便携版

把 `PrivacyGuard` 文件夹整个复制到任意位置（U 盘也行），双击 `PrivacyGuard.exe`。

```
PrivacyGuard\
├── PrivacyGuard.exe     ← 双击启动（无控制台，托盘常驻）
├── _internal\           ← 运行时、OpenCV、模型（不要删）
├── config.example.json
└── README.md
```

- 首次运行会在 exe 旁边生成 `config.json`、`logs\`、`owner_profile.npz`；
- 想换机器：把整个文件夹复制过去即可，配置和主人档案一起带走；
- 环境自检：`PrivacyGuard.exe --check`，结果写入同目录 `check_report.txt`（窗口程序没有控制台）；
- 便携包也在 Releases 页：`PrivacyGuard-portable.zip`。

> exe 由 PyInstaller 生成，首次启动约 1~3 秒；部分杀软可能对"无签名的摄像头程序"敏感，需要时把文件夹加入白名单。

### 方式 C：从源码运行（开发者）

要求：Windows 10/11 64 位、Python 3.9+（本机在 Python 3.15.2 + OpenCV 5.1 上验证）。

```bat
:: 1) 首次安装依赖（只需一次）
setup.bat

:: 2) 启动（无控制台窗口，托盘出现圆形图标）
run.bat

:: 想边看日志边用：
run_console.bat
```

也可以手动：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m privacy_guard --check   # 环境自检
.\.venv\Scripts\python.exe -m privacy_guard           # 启动
```

模型已经放在 `models/` 里，离线可用。若模型缺失，`--check` 会明确指出。

---

## 6. 第一次使用

1. 双击 `run.bat`，托盘区出现盾牌图标；
2. 如果还没有主人档案，程序会自动弹「登记主人」窗口；
3. 正对摄像头，保持 40~80 厘米，缓慢改变表情/头部角度；程序自动采集 24 个样本（≥6 个即可保存）；
4. 点击「保存并启用」，窗口关闭，监控开始；
5. 托盘菜单 → 开机自启动，可设为开机后台运行；
6. 需要微调灵敏度或设置解除密码：托盘 → 设置…；
7. 想让识别更贴合你的摄像头：托盘 → 阈值校准…。

> 没有登记主人时程序**不会**对单个路人报警（否则会把你自己误判成小偷），此时仅在画面里出现 **2 张及以上正对屏幕的脸**时提醒。想要单人也能识别，请务必先登记。

不想用摄像头时可随时托盘「暂停 / 恢复监控」，暂停会释放摄像头（指示灯熄灭）。

---

## 7. 快捷键与托盘

| 操作 | 方式 |
|---|---|
| 暂停 / 恢复监控 | `Ctrl+Alt+P` 或托盘菜单 |
| 解除遮挡 | `Ctrl+Alt+U` 或点击遮罩按钮 |
| 登记 / 重登记主人 | 托盘 → 登记主人面部… |
| 阈值校准 | 托盘 → 阈值校准…（或启动加 `--calibrate`） |
| 图形设置 | 托盘 → 设置… |
| 实时预览 | 托盘 → 打开监控预览（或启动加 `--preview`） |
| 打开配置 / 日志 | 托盘菜单 |
| 开机自启 | 托盘菜单勾选，或设置窗口 → 系统 |
| 退出 | 托盘 → 退出 |

托盘菜单还有一行状态：`监控中 · 1 张脸` / `已暂停` / `正在遮挡 · 检测到偷窥` / `摄像头未就绪`。

### 图形设置

托盘 → 设置…，三个标签页：

- **检测**：主人相似度阈值、触发时长、自动解除、冷却、最小人脸、置信度；
- **遮罩与提示**：遮罩开关、压暗程度、模糊强度、背景刷新、提示音、气泡；
- **系统**：开机自启、解除密码、主人验证解除、热键说明。

![设置窗口](docs/settings_preview.png)

保存后立即生效（热键修改需要重启），并写回 `config.json`；「恢复默认」只改界面值，点保存才落盘。

### 解除遮挡密码（可选）

默认不设密码，点遮罩按钮或按 `Ctrl+Alt+U` 就能解除。如果担心别人顺手点掉遮罩：

1. 托盘 → 设置… → 系统 → 「设置 / 修改…」；
2. 输入 4~8 位数字密码并确认；
3. 之后点击遮罩按钮、按解除热键、托盘「立即解除遮挡」都会先弹密码框，3 次错误自动取消。

密码用随机盐 + SHA-256 保存（`dismiss_pin_hash` / `dismiss_pin_salt`），不是明文。忘记密码时，退出程序，把 `config.json` 里这两个字段删掉（或置空）即可重置。

> 这只是给“坐在你电脑前顺手点掉”的人加一道门槛：能改配置文件的人依然能清掉它，不要把它当加密安全边界。

### 必须主人本人解除（可选）

设置 → 系统 → 勾选「解除遮挡必须验证主人面部」。开启后点遮罩按钮或按解除热键时：

- 弹出「验证主人身份」小窗，实时显示当前相似度（如 `0.63 / 需要 ≥ 0.40`）；
- 连续两帧达标才放行，通过后自动撤掉遮罩；
- 8 秒内没认出主人 → 验证超时，遮罩保持；如果同时设了密码，可以点「改用密码」兜底；
- 未登记主人或摄像头不可用时，自动回退到密码/普通解除，不会把你自己锁在门外。

> 它验证的是“摄像头里是不是主人”，不是活体检测：拿主人照片仍可能通过。

### 阈值校准（用真实画面调 `owner_threshold`）

托盘 → 阈值校准…（或 `python -m privacy_guard --calibrate`）。窗口会独占摄像头并显示实时相似度：

1. 还没有主人档案时，先点「快速登记（4 秒）」，正对摄像头采集 12 个样本；
2. 像平时一样坐着，点「测量本人（5 秒）」；
3. 请另一位同事坐到摄像头前，点「测量他人（5 秒）」；
4. 窗口给出「本人低端 / 他人高端」和建议阈值，点「应用建议阈值」写入 `config.json`，立即生效。

建议值取两组分布中间（夹在 0.30~0.55）；如果两组重叠，会提示保持默认并建议改善光线/角度。只测本人时，会把阈值压到本人最低值以下并封顶 0.45；只测他人时，取他人最高值以上。

---

## 8. 判定规则（何时会 / 不会报警）

**已登记主人时：**

1. 有人正对屏幕（`|yaw| ≤ attending_yaw`）且不是主人 → 报警（陌生人独自坐在电脑前）；
2. 画面里出现 ≥2 张脸，且其中有不是主人的 → 报警（站在旁边斜着眼看屏幕的人，头部可能没正对镜头）；
3. 只有 1 张脸、没正对屏幕 → 不报警（多半是主人转头/路过，避免误报）；
4. 只有主人 → 不报警。

**未登记主人时：** 仅当 ≥2 张脸正对屏幕才提醒（避免把你自己当小偷）；想单人识别请先登记。

其他过滤器：

- 人脸宽度 < `min_face_px`（默认 70px）直接忽略，过滤远处路人；
- 陌生人需持续 `trigger_seconds` 才报警，避免闪现误判；
- 报警后若画面恢复安全 `clear_seconds`，自动解除；手动解除后静默 `cooldown_seconds`。

## 9. 配置说明

首次启动会在项目根目录生成 `config.json`（字段说明见 `config.example.json`）。改完保存后重启程序生效。


### 检测与判定

| 字段 | 默认 | 说明 |
|---|---|---|
| `camera_index` | 0 | 摄像头序号，多摄像头时试 1、2 |
| `frame_width` / `frame_height` | 640 / 480 | 采集分辨率，越大越准也越吃 CPU |
| `fps_limit` | 12 | 摄像头读取上限 |
| `detect_interval` | 0.12 | 每多少秒做一次检测 |
| `face_score` | 0.75 | YuNet 置信度下限，光线差可降到 0.6 |
| `min_face_px` | 70 | 人脸最小宽度，过滤远处路人；太灵敏会误报 |
| `attending_yaw` | 0.35 | 头部左右转动阈值，越大越宽松（0.1~0.9） |
| `trigger_seconds` | 0.4 | 陌生人持续多久才报警；调大减少误报 |
| `clear_seconds` | 2.5 | 画面安全多久自动解除 |
| `cooldown_seconds` | 5.0 | 手动解除后的静默期 |
| `auto_clear` | true | 无人后是否自动解除；设 false 则只能手动解除 |
| `owner_threshold` | 0.40 | 主人余弦相似度阈值；总被误判成陌生人时降到 0.35，反之升到 0.45 |
| `alert_without_owner` | false | 未登记主人时，单独一人也报警（不推荐） |

### 遮罩

| 字段 | 默认 | 说明 |
|---|---|---|
| `overlay_enabled` | true | 关闭则只弹提示不遮挡 |
| `overlay_dim` | 0.45 | 压暗比例 0~0.9 |
| `overlay_blur_scale` | 0.12 | 缩小比例，越小越糊（0.02~0.5） |
| `overlay_refresh_seconds` | 0 | >0 时定期重新截屏刷新背景（会有一点 CPU 占用） |
| `overlay_show_hint` | true | 是否在面板里显示解除提示 |

### 提示与系统

| 字段 | 默认 | 说明 |
|---|---|---|
| `toast_seconds` | 3.5 | 顶部提示条显示时长 |
| `sound` | true | 报警提示音 |
| `tray_balloon` | true | 托盘气泡通知 |
| `startup` | false | 开机自启（托盘勾选后自动同步） |
| `hotkey_toggle` / `hotkey_dismiss` | `<ctrl>+<alt>+p` / `<ctrl>+<alt>+u` | 全局热键，pynput 语法 |
| `log_level` | INFO | 日志级别，排查问题用 DEBUG |
| `show_preview` | false | 启动时是否显示预览窗（也可 `--preview`） |
| `dismiss_requires_owner` | false | 解除遮挡前必须通过主人人脸验证（设置窗口里也可勾选） |
| `dismiss_pin_hash` / `dismiss_pin_salt` | 空 | 解除密码的哈希与盐，建议用设置窗口修改，不要手写 |

### 资源占用（和 ComfyUI / 大模型共存）

本程序**完全不用 GPU 和 NPU**（OpenCV CPU 版，不加载 CUDA/OpenVINO），所以不会占显存；需要控制的是 CPU 与内存：

| 字段 | 默认 | 说明 |
|---|---|---|
| `cpu_threads` | 2 | OpenCV 运算线程数；**0 = 自动（核数/4，最多 4）**。本机 24 核默认只开 2 个，避免抢 ComfyUI 的核 |
| `low_power_mode` | true | 空闲降频：连续约 2 秒画面没人时，把检测频率和取帧率降到 `idle_fps_limit` |
| `idle_fps_limit` | 2.0 | 空闲时的帧率（帧/秒），越低越省 |
| `power_save_on_battery` | true | 使用电池时更积极降频 |
| `detector_input_px` | 320 | 送进人脸检测的**短边像素**，320 足够识别；256 更省（CPU 约再降一半） |
| `preview_fps` | 5.0 | 预览窗口的刷新上限（仅开预览时生效） |

一键最省：`PrivacyGuard.exe --low-power`（或 `python -m privacy_guard --low-power`），等于 1 线程 + 256 输入 + 1 fps 空闲。

实测（本机 Ryzen AI MAX+ 392，24 线程）：

| 配置 | CPU 占用（整机） | 进程工作集 | 说明 |
|---|---|---|---|
| 修改前（未限制线程、640 输入） | 约 2.5~4% | ~145 MB | CPU 时间每帧约 9ms，多核并行 |
| 默认（2 线程 / 320） | 约 1.5% | ~142 MB | 单人正对时每帧约 7ms |
| `--low-power`（1 线程 / 256） | 约 0.87% | ~138 MB | 每帧约 4ms，静止时 1 fps |

内存的主要部分是 OpenCV + SFace 模型本身的只读映射（约 900 MB 私有提交中大部分是可共享的模型页），不会随运行时间增长；程序还会每 60 秒把闲置工作集归还系统。跑 ComfyUI 大模型时建议：

1. 用 `--low-power` 启动，或在设置窗口把「运算线程数」设为 1；
2. 不在开会/渲染时开预览窗（预览每帧要多编码一张 JPEG）；
3. 需要完全让出摄像头和 CPU，托盘「暂停监控」即可（会释放摄像头）。

> 顺带说明：`cpu_threads` 不会影响 Intel TBB 那种“一导入就预创建线程池”的行为——OpenCV 的线程池在导入时就按最大线程数建好（本机约 27 个空闲线程），`cv2.setNumThreads()` 只限制**参与运算的线程数**。这些空闲线程几乎不占 CPU，实测整机占用 1% 以下。

---

## 10. 命令行

```powershell
python -m privacy_guard                      # 正常启动
python -m privacy_guard --check              # 环境自检（模型/摄像头/截屏/Tk/托盘）
python -m privacy_guard --preview            # 启动时带监控预览窗
python -m privacy_guard --simulate-alert     # 启动 1.5 秒后模拟一次告警，预览遮挡效果
python -m privacy_guard --calibrate          # 打开阈值校准窗口（真实摄像头）
python -m privacy_guard --low-power          # 最省模式：1 线程 / 256 输入 / 1fps 空闲
python -m privacy_guard --demo tests\data\demo_scene.avi   # 用视频回放判定逻辑（不弹遮罩）
python -m privacy_guard --enroll-images 某个照片目录        # 用照片离线登记主人
```

`--demo` 会打印每一次告警/解除的时间点，适合调阈值：

```
[帧24 t=2.4s] ALERT  检测到未登记面孔（1 张正对屏幕）
[帧66 t=6.7s] CLEAR  仅检测到主人
共分析 80 帧，告警 1 次，解除 1 次
```

> `--demo` 使用的是项目根目录的 `owner_profile.npz`。如果还没登记主人，单人素材不会触发（规则见第 8 节），可以先执行
> `python -m privacy_guard --enroll-images tests\data\one` 用示例照片建档再回放。

---

## 11. 测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

覆盖内容（76 项）：

- 配置读写、缺字段/坏 JSON/越界值兜底；
- 特征档案的余弦相似度、阈值判定、保存加载；
- 真实照片上的 YuNet 检测、SFace 身份区分（奥巴马照片登记，默克尔照片应判为陌生人）；
- 判定规则矩阵（主人独处/主人+陌生人/旁边斜视/未登记单人/未登记多人）；
- 判定状态机的触发/保持/自动解除/冷却；
- 监控线程：假摄像头喂帧，验证告警事件、主人不误报、暂停释放摄像头、实时相似度快照；
- 遮罩图像管线：尺寸、压暗、强模糊效果；
- 设置窗口的读写/恢复默认/越界收敛，解除密码的哈希、校验与配置往返；
- 主人验证对话框（高相似度放行、陌生人超时、无脸超时）；
- 阈值校准的建议算法（两组分布、重叠、仅本人、仅他人、边界值）；
- 资源占用：OpenCV 线程限制、自动线程数、OMP 环境变量、检测输入缩放与坐标映射、省电/内存接口；
- 端到端：生成“主人→陌生人→主人”的视频，跑 `--demo` 断言告警与解除。

---

## 12. 已知局限（请先读）

1. **不是活体检测**：拿照片或手机视频对着摄像头，SFace 仍可能通过。它会挡住“无意的偷看”，但挡不住有备而来的攻击。
2. **遮罩是软件层**：`Ctrl+Alt+Del`、切换用户、UAC 安全桌面、远程桌面、直接拔显示器等系统级操作无法拦截。真正的强隐私请配合 `Win+L`。
3. **检测有延迟**：摄像头取帧 30~100ms + 判定 `trigger_seconds`（默认 0.4s）+ 遮挡渲染约 0.2s，实际约 0.6~1 秒。
4. **侧后方的人**：YuNet 是近正面检测器，完全侧脸/背影可能看不到；探头看屏幕的人通常会被看到。
5. **摄像头常亮**：监控期间系统摄像头指示灯会亮，这是硬件行为。
6. **CPU 占用**：持续检测约 3~8%（本机 8 核），关闭预览、降低 `fps_limit` 可再省。
7. **单实例**：同一登录会话只允许一个实例；第二个实例会提示并退出。
8. **多显示器不同缩放**：遮罩按物理像素铺满虚拟桌面，极端 DPI 组合下可能有 1 像素偏差。
9. **画面不保存**：程序只保存主人特征向量、配置和文本日志，不保存任何摄像头截图或录像。
10. **解除密码只是门槛**：它能挡住顺手点掉遮罩的人，但能编辑 `config.json` 的人可以直接删掉密码字段；真正的强制隐私请用系统锁屏。
11. **主人验证不是活体**：用主人的照片对着摄像头也可能通过验证，它只防“顺手解除”，不防有备而来的攻击。

安全建议：

- `owner_profile.npz` 是你的生物特征模板，不要放到共享目录或上传网盘；
- 换人/重装请用托盘「登记主人面部…」重新采集；
- 若被反复误判成陌生人，优先调 `owner_threshold` 或重新登记（光线差异大时多采几个样本）。

---

## 13. 打包（exe / 便携包 / 安装包）

双击 `build_exe.bat`，或手动：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller privacy_guard.spec --noconfirm --clean
```

产物：

- `dist\PrivacyGuard\`：免安装目录，`PrivacyGuard.exe` + `_internal\`（运行时、OpenCV、模型）；
- `dist\PrivacyGuard-portable.zip`：同目录的压缩包，拷走解压即用。

说明：

- 配置、日志、主人档案写在 exe 旁边（便携），不写系统目录；
- 模型随包分发，离线可用；exe 未签名，首次运行可能被 SmartScreen 提示，点“仍要运行”；
- 图标来自 `assets/privacy_guard_round.ico`（圆形透明底，由 `D:\tool\图标\图标.jpg` 转换，避免快捷方式出现黑方块）；
- 移动文件夹后，开机自启需要重新勾选（注册表里存的是旧路径）；
- 打包体积约 230 MB（OpenCV + 模型占大头），压缩后约 90 MB。

### 13.1 免安装版（one-folder）

双击 `build_exe.bat`，或手动：

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller privacy_guard.spec --noconfirm --clean
```

产物：`dist\PrivacyGuard\`（exe + `_internal\`）与 `dist\PrivacyGuard-portable.zip`。

### 13.2 安装包（推荐分发给别人）

双击 **`build_installer.bat`**，或手动：

```powershell
.\.venv\Scripts\python.exe tools\build_installer.py
```

产物：`dist\inst\PrivacyGuard-Setup.exe`（约 127 MB，单文件）。

安装器是自解压式：不依赖 Inno Setup / NSIS，运行时提供图形界面，可选择安装目录（默认当前用户目录，免管理员）、是否建桌面快捷方式、是否开机自启，并写入卸载信息 + 生成 `uninstall.bat`。

- 构建时会把 `dist\PrivacyGuard\` 打成 `payload.zip` 作为资源嵌进 exe，所以**必须先跑 `build_exe.bat`**；
- 验证：`.\.venv\Scripts\python.exe tools\verify_installer.py`（临时目录静默解压 + `--check` 冒烟，不动注册表）。

如果本机装了 Inno Setup 6，也可以用 `build_installer.bat` 里的 Inno 分支（`installer\privacy_guard.iss`），产物在 `dist\inst\PrivacyGuard-Setup.exe`，功能等价、体积略小。

---

## 14. 常见问题

**托盘图标不见了**
Windows 会把新图标收进“隐藏的图标”折叠区，点任务栏小箭头找一下；也可以在任务栏设置里固定。

**摄像头打不开**
`--check` 看具体原因。常见是另一个程序（会议软件、相机）占用了摄像头，或笔记本有物理遮挡开关；程序会自动每 3 秒重试。

**总把我自己认成陌生人**
先看预览窗里的 `sim=` 值：低于 0.40 就会被判陌生人。处理顺序：① 重新登记，采集时光线与你平时一致；② 把 `owner_threshold` 降到 0.35；③ 避免强逆光；④ 戴眼镜/口罩时单独再登记一份。

**遮罩不消失**
鼠标点遮罩上的按钮，或按 `Ctrl+Alt+U`；也可以在托盘点「立即解除遮挡」。若鼠标键盘都被挡住，用 `Ctrl+Alt+Del` → 任务管理器结束 `pythonw.exe`。

**开机自启没生效**
托盘里取消再勾选一次；确认 `run.pyw` 和 `.venv` 没被移动。注册表项在 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `PrivacyGuard`。

**杀毒软件报毒**
`pynput` 会安装全局键鼠钩子，部分杀软对“键盘钩子”敏感。代码全在仓库里，可自行审计或把项目目录加白名单。

---

## 15. 第三方组件

- 人脸检测：[YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)，来自 OpenCV Zoo，Apache-2.0；
- 人脸识别：[SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface)，来自 OpenCV Zoo，Apache-2.0；
- 运行时：OpenCV、NumPy、Pillow、pystray、pynput、mss，均为各自项目的开源许可。










