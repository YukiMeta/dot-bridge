# 一次添加：一个私有 MCP，扫码连接自己的 Dot（实验版）

这条是新的**整包**安装路线。它仍采用真实固定 MIT 微信运行时，并在同一个 MCP 里提供 Vault 的 13 个工具；不依赖作者的 Mac、Tunnel 或微信账号。当前安装器只能生成新的独立配置和系统服务，还没有验证新用户实际扫码、手机收发或宿主重启。开通账号和扫码必须由本人操作。先读 [RUNTIME.md](RUNTIME.md) 与 [VAULT_SETUP.md](VAULT_SETUP.md)。

## 0. 先检查本人账号的权限（避免白买主机）

按 [新用户验收清单](ACCEPTANCE.md) 核对：本人当前 Dot 可用，目标 ChatGPT 工作区确实能创建并使用私人自定义 MCP、选择自己的关联 Tunnel，且目标 Dot 支持 Events；Platform Tunnel 的 Read/Manage/Use 权限是另一项。权限与账号/工作区有关，不保证任意个人计划可用。只需检查可用性，不需购买主机、扫码或生成密钥。若账号缺少任一关键能力，先解决这一项。

## 1. 把海报发给 Dot，由 Dot 准备常驻宿主

使用本人已授权、常联网的 Linux 或 macOS 主机（Linux VPS 也行，勿购买未批准的主机）。检出本仓库并检查上游、安装器和 [许可](LICENSE)。依次执行：

```sh
python3 prepare_runtime.py --host-check
# 仅当 host_ready_to_prepare:true 后继续：
python3 prepare_runtime.py --fetch
python3 prepare_runtime.py --test
```

宿主预检只检查 OS、Python/git/uv、私有临时 Unix socket 可用性及当前用户服务管理器，输出不含路径、账号或密钥。临时 socket 会删除，不启动服务、不联网。退出 2 时查看失败项，先换合适常驻宿主或修复环境，勿绕过沙箱。即使通过也不代表已经验证宿主常驻、账号联通或手机送达。

从 [官方 tunnel-client 发行页](https://github.com/openai/tunnel-client/releases/latest) 下载当前主机架构的二进制并核验官方 SHA256。确认网络可达微信和 OpenAI。不要通过改安全设置绕过 DNS/代理错误。独立 Linux 已通过 [真实未扫码 QR 预检](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51236280297)，详情见 [QR_PREFLIGHT.md](QR_PREFLIGHT.md)；真实账号绑定还没有验收。

## 2. 用户授权一次 OpenAI Tunnel，Dot 生成整包

本人创建或选择自己的合适 Tunnel，运行密钥使用上游 `scripts/save_runtime_key.py` 安全录入，保留为本人专用 `0600` 文件。不要把密钥或扫码信息发给 Dot 对话、命令参数或仓库。安装器只需要密钥文件的位置。

本人确认新的独立归档目录、本机私有权限和服务常驻范围后，由 Dot 在宿主运行如下命令。占位路径和 Tunnel ID 由本人官方界面提供，而非照抄：

```sh
python3 install_bundle.py \
  --tunnel-bin /ABSOLUTE/OFFICIAL/tunnel-client \
  --tunnel-id YOUR_VERIFIED_TUNNEL_ID \
  --key-file /ABSOLUTE/PRIVATE/tunnel-runtime-key \
  --vault-dir /ABSOLUTE/NEW-PRIVATE-ARCHIVE \
  --enable-vault
```

生成独立的 `wechat-gpt-bridge` CLI、`bridge.json`、唯一 `main` 通道的 `tunnel.yaml`，以及 Linux user systemd 或 Mac LaunchAgent。状态和归档必须全新；任何旧目标拒绝覆盖。Linux 默认服务 `wechat-gpt-bridge.service`，Mac 默认 `com.wechat-gpt-bridge`，不使用上游服务名。配置中的 Vault 命令由安装器合成；不再需要用户编辑 YAML。其路径、权限和一通道已做合成测试，不会启动服务。`key_ready:false` 时先让本人安全配置密钥，不启动。

在**第一次启动之前**，用完全相同的安装参数附加 `--check-only`：检查四个生成文件与期望内容一致、目录权限、空状态/归档和密钥文件权限。仅输出布尔值与期望工具数量，不读取密钥内容、不修改文件、不启动服务。若 `ready_for_start:false` 或退出码为 2，先解决失败项，不另建实例。仅用于新装尚未启动的宿主，不能证明在线、签名、会话或手机送达，也不能用于已经开始使用的归档。

## 3. 加一次 MCP，然后扫码微信

Dot 在本人授权后启动刚才生成的**新**服务（此时尚无绑定）以支持工具发现。Linux 默认目录用 `systemctl --user daemon-reload` 然后 `systemctl --user start wechat-gpt-bridge.service`；Mac 使用 `launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/com.wechat-gpt-bridge.plist"` 后检查是否启动，必要时 `launchctl kickstart "gui/$(id -u)/com.wechat-gpt-bridge"`（不使用 `-k`）。如选自定义服务目录，用安装器返回的路径及相应系统管理方式。启动后用上游 `scripts/check_runtime.py --command` 指向新安装的 `wechat-gpt-bridge` CLI，传入本人新实例的 `--key-file`、`--state-dir` 和 `--config` 路径（不是旧桥接路径）；检查 key_ready、tunnel_healthy、tunnel_ready 后再添加 MCP。切勿公开完整输出，其中可能包含私人运行状态。启动失败查 health/ready，不创建第二实例。本人另行选择是否开机自启；Mac 登录后才能常驻，Linux 用户服务在退出登录后的行为需要实测。

在本人 ChatGPT 的 Plugins 中只添加一次私人 MCP（Connection: Tunnel），确认 11 个微信工具 + 13 个 Vault 工具和 `weixin.message`。只在本人私有授权边界内启用，禁止复制给别人使用自己的 Tunnel 或配置。[官方 Tunnel 指南](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。

**扫码前必须真正安装这个插件并在目标 Dot 里调用 `get_weixin_status`**，取得来自新实例的实际未绑定状态（`bound:false`），而非模拟文字或另一聊天窗口的结果。有 24 个工具及 Events 但 Dot 无法调用时，先排查安装、工作区、Tunnel 与权限；不要提前扫码。[官方连接和测试指南](https://developers.openai.com/plugins/deploy/connect-chatgpt)。

随后由 Dot 停止刚创建的新服务，运行已生成的普通 CLI 的 `login-start`、用固定上游 `scripts/render_login_qr.py` 在本机显示新二维码，由本人微信扫码；`login-poll` 确认后清理临时二维码。保留接收暂停，确保与现有微信绑定没有第二消费者。详见 [上游固定登录指南](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/INSTALL.md)。

在确认回调域名和签名验证、单消费者及本人授权后，按 [DOT_AUTO_SETUP.md](DOT_AUTO_SETUP.md) 启动唯一接收与订阅；若需要停止新服务再执行 `resume --confirm-single-consumer`，由 Dot 操作新服务，不触碰旧服务。按实际授权设置已验证回调域名，绝不禁用 TLS / 地址检查；按真实订阅期限续约。

## 4. 真正验收

使用 [新用户验收清单](ACCEPTANCE.md) 逐项记录。用户在手机微信发唯一标记的文字并确认同一 Dot 自动回复恰好一次；发送两张无敏感类似合成图片并明确请求保存、不同标签，换日且服务重启后查询与返还正确原件；核对手机接收文件与宿主实际收到的文件 SHA-256 一致、重复消息处理以及订阅续期，分别记录退出登录和机器重启后的常驻行为。API accepted 和测试夹具都不是手机收到。没有远端主机授权、账号授权或本人扫码时，准确标明阻塞，只完成无需本人的步骤。

本地执行 11 项安装器合成测试：Linux、macOS 生成一通道一个服务、路径与权限、旧状态拒绝、旧配置不覆盖、目录冲突/符号链接拒绝、密钥权限及代理验证。另验证启动前只读检查、配置篡改、缺失密钥、符号链接、旧状态及未安装时不创建文件。未触发定时服务、账号绑定或联网。另新增生成命令的真实 stdio 测试：在 GitHub Linux runner 启动未绑定进程，此前版本 15 个工具与 Events 的真实未绑定启动已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51228233779) 通过。归档预览和本地日期搜索版 16 个工具也已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51231333574) 通过。可撤销归档版 18 个工具已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51240732459) 通过；本地视频取帧版 19 个工具已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51245548533) 通过；选定原件导出版 20 个工具已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51250050708) 通过；本人确认的溯源笔记版 22 个工具已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51254699554) 通过；笔记可撤销和导出版 23 个工具已在 [GitHub Actions](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51259322851) 通过；本地文本分段阅读和检索版增至 24 个工具，重新执行进程测试。即使 CI 通过，仍须在真实持久宿主完成扫码和手机验收。
