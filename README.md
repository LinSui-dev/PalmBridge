# PalmBridge

用 Android 手机远程控制 Windows 10 / 11 电脑。竖屏扫码或输入电脑 ID，连接后自动横屏。手机支持 Android 8 及以上版本。

**[下载 v2.1.0-beta.1 预发布版](https://github.com/LinSui-dev/PalmBridge/releases/tag/v2.1.0-beta.1)** · **[下载 Qt 正式版 v2.0.0](https://github.com/LinSui-dev/PalmBridge/releases/tag/v2.0.0)** · [快速开始](#快速开始) · [手机操作指南](docs/手机端操作指南.md) · [构建开发版](#从源码构建) · [MIT](LICENSE)

## 版本选择

| 版本 | 适用场景 |
| --- | --- |
| [main · v2.0.0](https://github.com/LinSui-dev/PalmBridge/tree/v2.0.0) | 直接安装。Windows 使用 Qt，Release 提供 Windows 压缩包和 Android APK。 |
| dev · v2.1.0-beta.1 | 体验新版界面。Windows 使用 Tauri 2、Vue 3 和 TypeScript，远控引擎独立运行。Android 首页使用 Vue。请配套下载同一版本的 ZIP 和 APK。 |

### v2.1.0-beta.1 更新

- **连接**。本次预发布 APK 开启信令预连接、候选提前发送和本地地址并行解析实验。换网时先检查现有会话，尽量避免重复断开。
- **操作和画质**。减少积压的鼠标移动，缩短拥塞反馈间隔，修复静止画面在拥塞缓解后可能漏掉的高清刷新。
- **验证范围**。在含无响应本地地址的合成实验中，30 组建连测试的中位时间从 1,243 ms 降到 235 ms。该实验不含公网信令，不能预测实际跨网耗时。真实 TURN、移动网络及文字清晰度仍待验证。详见[测试报告](openspec/changes/plan-session-performance/results.md)。

**安装提示**。Windows 请从托盘退出旧版，解压完整目录再运行 PalmBridge.exe，需 WebView2 Runtime。Android 请先尝试覆盖安装。公开包不带个人目录地址和凭据，第一次连接推荐扫码。通过 ID 连接需要配置双方均可访问的[设备目录](docs/多设备配置.md)。建议在电脑旁完成升级，保留原配置和账本。

### 新版界面与操作

- 启动动画可点击跳过。电脑端窗口缩小，左侧显示连接状态和手机名称，弹窗底部的操作按钮分列两侧。
- 在手机首页右上角打开「本机设置」修改手机名称。下次连接时生效，留空使用系统型号。电脑会附加短编号以区分同名手机。修改名称不改变授权。
- 扫码优先请求高清后摄和连续对焦，实际效果取决于设备。设备目录收在高级设置中，扫码无需填写。已移除局域网唤醒。
- 在「中继服务」中对已启用并选用的服务单独检测连通性。自动模式按列表顺序选用首个可达服务。检测会消耗少量流量，不再按耗时排名。

## 从 1.x 升级

**请在电脑旁同时更新两端并重新配对。** 2.0 将单设备配对改为独立授权。旧版授权不会随新版撤销，请从托盘退出旧程序。不要删除电脑上的配置、签名文件和流量账本。

[下载 v2.0.0 正式版 Windows 压缩包和 Android 安装包](https://github.com/LinSui-dev/PalmBridge/releases/tag/v2.0.0)。公开安装包不含私人目录、TURN 凭据或签名密钥。首次使用推荐扫码。若需要通过电脑 ID 跨网查找设备，请先阅读[目录部署、共享额度与回退](docs/多设备配置.md)。

## 2.0 新功能

- **多设备管理**。手机免登记，电脑按设备授权和撤销，可选择只允许本次连接。
- **换网重连**。连接中断时保留横屏和缩放位置，自动尝试恢复。
- **可选中继**。支持 Cloudflare 和自备 TURN，提供用量记录及共享预扣。启用前请核对服务商账单与额度。

## 主要功能

| 使用场景 | 操作方式 |
| --- | --- |
| 精确选取文字 | 双指放大后慢滑，触控板自动降低灵敏度。手机即时绘制光标，电脑回传坐标校正位置。 |
| 充分利用小屏幕 | 侧栏默认靠右，可切换到左侧或收起。画面保持原始比例。 |
| 编辑文档和代码 | 支持中文输入、拖动选取、滚轮、复制粘贴和窗口切换。复制粘贴仅作用于电脑内部。 |
| 离开电脑后重新连接 | 一部手机可保存多台电脑，每台电脑可分别授权多部手机，同一时刻只接入一部。电脑端可驻留系统托盘，已绑定手机可一键重连。 |

## 快速开始

首次使用请在电脑旁完成配对。仅在本人拥有或获得授权的设备上使用。自行编译请参阅[从源码构建](#从源码构建)。

1. 解压后启动 PalmBridge.exe，在「本机」保存电脑 ID。无目录可留空地址，仅使用扫码。电脑保持已登录且桌面解锁。
2. 手机打开即用，无需登记。点输入框右侧扫码，或在「本机设置」填入与电脑相同的目录地址后，用电脑 ID 和固定密码连接。选择「记住此设备」可在列表一键连接。二维码相当于授权，切勿分享。
3. 默认单指移动、轻点左键、双指滚动或捏合。横屏「更多」可选自动、1080p 和 720p，换网重试时保留横屏视图。详见[手机操作指南](docs/手机端操作指南.md)。
4. Windows 点叉留在托盘，右键选择退出。已授权手机可单独撤销，修改密码时可选择撤销全部。手机端忘记只删除本机记录。

## 网络与连接

跨网连接取决于双方网络与防火墙。首次按 ID 查找需要访问目录。若目录不可达，优先扫码或使用已保存的授权。

两端需能访问公共 MQTT 协调服务和 STUN 服务。信令使用 AES-GCM 加密，经 broker.emqx.io 的 WSS 8084 端口传递。服务可见主题和连接元数据。WebRTC 优先选择直连，电脑端可配置 TURN 后备。公共服务无可用性保证。

手机已配对且停留在前台首页时，会提前建立协调连接，空闲约 45 秒后释放。电脑未配置中继时，会定期预收集网络地址，待机准备阶段不抓屏。真正连接时才协商视频。支持后续补发网络地址，以及丢失应答后的有限重试。

### 连接失败时如何排查

1. 若提示「无法联系协调服务」，检查 WSS 8084 是否可用。「未收到电脑应答」时先确认电脑在线、配对有效、系统时间准确。TURN 不能修复信令失败。
2. Windows 2.0 在「中继服务」中支持 Cloudflare TURN 和其他手动 TURN。默认仅直连。请先阅读[配置与流量保护](docs/多设备配置.md)，核对账户后再决定是否启用。v1.0.0 旧包不包含此功能。
3. 启用后手机无需手动切换。仅 Windows 申请中继地址，手机网络完全阻止 UDP 时仍可能失败。本机限制不能保证账户零费用。

## 画质与使用限制

主屏最高保留 1920×1080，目标上限 30 帧/秒。优先协商 H.264，尝试 Intel Quick Sync，初始化或编码失败回退到软件编码。接收端不支持时可协商 VP8。实际延迟与画质受网络和硬件影响。

默认防止电脑自动睡眠，允许显示器关闭。电脑睡眠后需先在本地唤醒。暂不控制 UAC 安全桌面或锁屏，不含音频、文件传输和剪贴板同步。

## 从源码构建

以下命令在 Windows 项目根目录执行。使用 Rust stable、适配 Rust 目标的 Windows 链接器和资源编译器、WebView2 Runtime、Python 3.12、Node.js 22.16+、JDK 21 或本机验证的 Android Studio JBR 25，以及 Android SDK 35。设置 JAVA_HOME 和 ANDROID_HOME。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r windows/requirements.txt pyinstaller==6.22.3
npm ci
powershell -NoProfile -ExecutionPolicy Bypass -File windows/build-tauri.ps1
Push-Location android
.\gradlew.bat assembleDebug assembleRelease lintDebug
.\sign-release.ps1
Pop-Location
```

电脑端解压 `dist/PalmBridge-时间戳.zip` 并保留完整目录，包含 PalmBridge.exe、WebView2 加载器和 core 目录。退出旧版托盘程序后再启动新版。`PalmBridge.exe --demo` 使用临时配置展示界面，不接受远控。不要在预览模式填入真实凭据。

Windows 构建脚本使用 Tauri 的 Cargo 配置和项目锁文件。复现预发布 APK 请在 assembleRelease 后添加 `-PperfTrial=true`，省略时关闭实验开关。公开打包前确认 assets/vendor 中不含个人 directory-pin.json。安卓 Gradle 构建自动执行 `npm run mobile`。前端模板分别在 `ui/desktop` 和 `ui/mobile`，自建目录请参考[多设备配置](docs/多设备配置.md)。

手机测试包位于 `android/app/build/outputs/apk/debug/app-debug.apk`。使用近期 Android System WebView，最低 Android 8。调试包仅供测试。同一密钥构建的调试包可直接覆盖更新。

正式签名包位于 `android/app/build/outputs/apk/release/PalmBridge.apk`。脚本使用 Android Build Tools 36.0.0，签名文件在 `%LOCALAPPDATA%\PalmBridge\signing`。密钥库为 release.p12，密码通过当前 Windows 用户的 DPAPI 保护。请在原账号可用时将密钥及可恢复的密码安全备份到仓库外，单独复制 DPAPI 文件不保证换机可用。切勿提交签名材料。

从调试版切换到正式签名版通常需卸载旧版，会清除手机配对。请在电脑旁操作，随后在电脑端重置配对并重新扫码。

## 验证与协作

```powershell
openspec validate --all --strict
.venv\Scripts\python -m unittest discover windows
npm run typecheck
npm run web
npm run mobile
.venv\Scripts\python -m pip install playwright
.venv\Scripts\python windows/smoke.py
```

旧 Qt 入口 `windows/host.py` 保留用于回归对照，新版桌面包不依赖 Qt。

使用 Node 22.16+ 运行 `node directory/test.mjs` 校验目录，运行 `.venv/Scripts/python windows/multi_smoke.py` 测试多对多。双端联调需先构建安卓资源，使用本机 Edge、模拟相机和合成视频，依赖公共协调服务。测试不会把输入发送到真实桌面。

- [工作记录及已知问题](docs/开发记录.md)
- [OpenSpec 变更](openspec/changes)
- 默认在 **dev** 开发和推送。**main** 仅在仓库所有者明确指定重大更新时同步。

## 授权

项目原创代码采用 [MIT License](LICENSE)，第三方组件沿用各自的许可证。
