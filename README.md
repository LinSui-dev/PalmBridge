# PalmBridge

手机竖屏扫码配对，连接后横屏操作 Windows 主屏。针对远程办公、写代码和管理电脑，提供触控板、直接点击、局部缩放和中文输入。

**0.3.0 个人测试版。** 支持一台手机绑定一台电脑。旧版已实测同一校园网不同 WiFi 名称可以连接，联通流量到校园网直连失败。新版仍待真实网络和 30 km 场景验收。请仅在本人拥有或获得授权的设备上使用。

## 使用

1. 运行电脑端 PalmBridge.exe，保持当前 Windows 用户已登录且桌面解锁。首次启动显示有效期约三分钟的二维码，请勿截图分享。
2. 手机点击「扫码绑定」，允许使用相机，扫描电脑上的二维码。成功后自动换用新的设备密钥。再次连接只需点击「连接电脑」。
3. 默认单指移动光标，轻点左键，双指滚动或捏合。侧栏默认在右侧，支持换边和收起。点击「触控板」切换为直接点击，放大后慢滑可精确定位。详见[手机操作指南](docs/手机端操作指南.md)。
4. 断开后可再次连接。换手机前，在电脑端点「断开并重置配对」。点叉只隐藏到系统托盘。双击托盘图标恢复窗口，右键选择「退出程序」才会停止服务。只在手机端忘记设备不会撤销电脑授权。

## 连接条件

两端需能访问公共 MQTT 协调服务和 STUN 服务。信令使用 AES-GCM 加密，经 broker.emqx.io 的 WSS 8084 端口传递。服务可见主题和连接元数据。WebRTC 优先选择直连，电脑端可配置 TURN 后备。公共服务无可用性保证。

手机已配对且停留在前台首页时，会提前建立协调连接，空闲约 45 秒后释放。电脑未配置中继时，会定期预收集网络地址，待机准备阶段不抓屏。真正连接时才协商视频。支持后续补发网络地址，以及丢失应答后的有限重试。

### 手机用流量时无法连接

1. 若提示「无法联系协调服务」，检查 WSS 8084 是否可用。「未收到电脑应答」时先确认电脑在线、配对有效、系统时间准确。TURN 不能修复信令失败。
2. 如果收到电脑应答但直连失败，在电脑端打开「备用中继设置」。可从 [Open Relay 免费服务](https://www.metered.ca/tools/openrelay/) 获取自己的 TURN 地址、用户名和密码，注意额度和到期时间。请使用 TURN 凭据，不要填入平台 API Key。地址格式例如 `turns:example.org:443?transport=tcp`，示例地址不能直接使用。
3. 电脑端保存一次，之后每次连接由 ICE 自动选择可用路径，手机不用手动切换。凭据由 Windows DPAPI 加密保存在当前用户目录，无须发给他人。清除配置即可关闭中继。当前仅由 Windows 申请中继地址，手机网络若完全阻止 UDP 仍可能失败。没有内置可共用的账号。

### 串流

主屏最高保留 1920×1080，目标上限 30 帧/秒。优先协商 H.264，尝试 Intel Quick Sync，初始化或编码失败回退到软件编码。接收端不支持时可协商 VP8。实际延迟与画质受网络和硬件影响。

默认防止电脑自动睡眠，允许显示器关闭。主动睡眠后，可在同一局域网内通过「设备设置 → 局域网唤醒」填写电脑网卡 MAC 地址并发送唤醒包。需主板、网卡和网络支持，不能保证从外网唤醒。暂不控制 UAC 安全桌面或锁屏，不含音频、文件传输和剪贴板同步。

## 从源码构建

以下命令在 Windows 项目根目录执行。使用 Python 3.12、Node.js 20、JDK 21 或本机验证的 Android Studio JBR 25，以及 Android SDK 35。设置 JAVA_HOME 和 ANDROID_HOME。

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r windows/requirements.txt pyinstaller==6.22.3
.venv\Scripts\pyinstaller --windowed --name PalmBridge --collect-all aiortc windows/host.py
npm ci
Push-Location android
.\gradlew.bat assembleDebug assembleRelease lintDebug
.\sign-release.ps1
Pop-Location
```

电脑端须保留整个 `dist/PalmBridge` 目录。手机测试包位于 `android/app/build/outputs/apk/debug/app-debug.apk`。使用近期 Android System WebView，最低 Android 8。调试包仅供测试。同一密钥构建的调试包可直接覆盖更新。

正式签名包位于 `android/app/build/outputs/apk/release/PalmBridge.apk`。脚本使用 Android Build Tools 36.0.0，签名文件在 `%LOCALAPPDATA%\PalmBridge\signing`。密钥库为 release.p12，密码通过当前 Windows 用户的 DPAPI 保护。请在原账号可用时将密钥及可恢复的密码安全备份到仓库外，单独复制 DPAPI 文件不保证换机可用。切勿提交签名材料。

从调试版切换到正式签名版通常需卸载旧版，会清除手机配对。请在电脑旁操作，随后在电脑端重置配对并重新扫码。

## 验证与协作

```powershell
openspec validate --all --strict
.venv\Scripts\python -m unittest discover windows
.venv\Scripts\python windows/host.py --self-test
.venv\Scripts\python -m pip install playwright
.venv\Scripts\python windows/smoke.py
```

最后一项需先构建安卓资源，使用本机 Edge、模拟相机和合成视频，依赖公共协调服务。测试不会把输入发送到真实桌面。

- [工作记录及已知问题](docs/开发记录.md)
- [OpenSpec 变更](openspec/changes)
- 默认在 **dev** 开发和推送。**main** 仅在仓库所有者明确指定重大更新时同步。


## 授权

项目原创代码采用 [MIT License](LICENSE)，第三方组件沿用各自的许可证。
