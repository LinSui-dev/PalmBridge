> 本文对应旧版。1.3.0-dev 需要先完成[多设备目录和共享额度授权](多设备配置.md)，四项凭据的来源仍可参考下文。

# Windows 备用中继与用量

**需要保证零费用时，请保持「启用备用中继」未勾选。** [Cloudflare 计费说明](https://developers.cloudflare.com/realtime/sfu/platform/pricing/)列出的每月 1,000 GB 由 TURN 和 SFU 共享，超出后每 GB 0.05 美元。本机无法限制整个账户。建议仅使用一个专用账户、一台电脑，避免其他用途。请勿把令牌、密钥或配置截图发到聊天或仓库。

## 首次配置

1. 退出托盘中的旧版本，解压完整 Windows 包，启动 PalmBridge.exe。打开「中继设置与用量」，选择 Cloudflare TURN。安卓端沿用现有版本。
2. 从同一个 Cloudflare 账户复制 Account ID。在 Realtime 的 TURN 页面找到 [TURN Key ID 和 Secret](https://developers.cloudflare.com/realtime/turn/generate-credentials/)。不要使用 Global API Key。
3. 在 Cloudflare 个人资料的 API Tokens 中创建自定义令牌，权限选 Account → Account Analytics → Read，资源范围只包含这个账户。填入「Analytics 只读令牌」。[用量查询说明](https://developers.cloudflare.com/realtime/turn/analytics/)
4. 保持中继关闭，点「保存并核对用量」。这一步只查询账户 TURN 数据，不验证 TURN 密钥。请与控制台核对账户、当月用量以及其他共享服务。核对失败时先检查令牌权限、账户和网络。
5. 若接受剩余风险，首次测试建议设 1 GB，勾选启用后保存，等状态显示就绪。这时才申请临时凭据。联通流量连接校园网电脑后观察计数。少量增长可能只是连接探测，持续增长才更可能是画面在走中继。传输方式默认 TLS 443，可对比 UDP 3478，重新连接后测试。
6. 随时点击停用可关闭本机中继通道。正在走中继的会话可能断开，需要重新直连。清除配置保留账本，若密钥泄露请在 Cloudflare 撤销密钥和令牌。

## 读懂计数

- 本机按 UTC 显示当月及最近 32 个自然日（含今天）的预留量。滚动上限为 1 至 300 GB，默认 300 GB。1 GB 按十亿字节计算。每个 TURN 帧按双向实际长度加 160 字节估计，按最多约 4 MB 一批提前记账。重启会舍弃未用预留量。直连画面不计入，TURN 探测计入。
- 账本位于 Windows 当前用户的 %LOCALAPPDATA%/PalmBridge/relay-usage.sqlite3，请保留同目录的初始化标记。凭据由 Windows DPAPI 加密保存到 turn.bin。不同电脑或 Windows 用户的本机统计独立。旧版手动配置升级后暂停，手动模式只有本机限制。
- 启用 Cloudflare 后约每 120 秒查询当月账户 TURN 出站量。达到 500 GB、查询失败、数据过期或本机预算不足时阻止中继。配置仍启用时会重试，条件恢复可再次使用。要持续关闭请主动停用。
- 云端数据可能延迟，无法覆盖 SFU、其他设备的即时用量或已签发凭据在其他地方的使用。本机估算与账单口径不同，接收到的数据可能已经计费。每月 40 小时若平均 5 Mbps，仅视频约 90 GB，实际以码率和中继时长为准。
