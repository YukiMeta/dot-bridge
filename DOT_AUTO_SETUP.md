# 发给自己 Dot 的部署指令

> 当前提供实验性 Linux 和 macOS 常驻运行时准备路线；macOS 新版真实服务以及新用户闭环仍待验收，不能宣称一键成功。

请在我明确授权后，作为部署助手读取首选 [BUNDLE_INSTALL.md](BUNDLE_INSTALL.md)（一套整包）、[RUNTIME.md](RUNTIME.md)，帮我把**当前这个 Dot** 接入我自己的微信。请使用我授权的终端和浏览器，按照以下检查点操作，否则准确报告阻塞，不另建模型或使用作者账号。

1. 在执行安装或购买宿主前，先按 [新用户验收清单](ACCEPTANCE.md) 核验目标 ChatGPT 工作区可创建、安装并使用私有自定义 MCP，支持关联本人 Tunnel 及目标 Dot 的 Events。缺少账号权限先报告阻塞。然后核验本人拥有常驻 Linux 宿主（VPS 或自己长期运行的 Linux 机器）或自己的长期开机 Mac、Python 3.11+、git、uv、Platform Tunnels Read/Manage/Use 对应权限、ChatGPT 私人自定义 MCP 插件和 Events 权限。Dot 临时计算机只能做准备与测试。如果我只有临时计算机，提供独立 VPS 方案并等待我确认主机；不自行购买。
2. 检出本项目，审阅 `prepare_runtime.py`、[RUNTIME.md](RUNTIME.md)，先运行 `python3 prepare_runtime.py --host-check`，只有 `host_ready_to_prepare:true` 才继续；若 Unix socket 或当前用户服务管理器不可用，停止宿主安装并换合适的授权环境，不绕过限制。再按我的授权准备独立上游源码和锁定依赖、运行测试。保留上游 MIT 许可与 NOTICE；不要把上游代码宣称为本项目原创。全量回归未通过不得宣称部署成功。
3. 遵循 [官方 Tunnel 指南](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)，优先复用本人已有的合适 Tunnel，确认与本人 ChatGPT 工作区关联、仅最小权限运行密钥。禁止在聊天、命令参数、截图或日志中展示密钥，使用官方安全输入及上游私有文件保存方法。不要默认取消网络限制，不得放宽安全配置来掩盖网络故障。
4. 优先由 `install_bundle.py` 生成一套新的 24 工具 MCP 配置（详见 [整包安装](BUNDLE_INSTALL.md)，授权归档目录后不需编辑 Tunnel YAML；首次启动前用同样安装参数附加 `--check-only`，确认 ready_for_start）；若只连接微信而不开启收件箱，也可以按固定版 [安装指南](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/INSTALL.md)生成新的独立私有状态目录（Linux systemd，macOS 参考 [MACOS_SETUP.md](MACOS_SETUP.md) 的 launchd 适配）。首次扫码由我本人确认。保留接收暂停，不替换已用的 OpenClaw/Hermes 绑定或停止既有服务，除非我明确批准切换。确保只有一个接收者。
5. 启动本人私有 Tunnel，确认 key ready、health 和 readiness；在 ChatGPT 的 Plugins 中配置本人私有 MCP（Connection: Tunnel），只本人可见。仅在经过验证的单人私人 Tunnel 安全边界内使用上游所述认证方式。采用整包安装时，使用安装器已经生成的单一 MCP Vault 入口（只添加一个插件）；详细工具说明见 [VAULT_SETUP.md](VAULT_SETUP.md)，确认发现 11+13 个工具和 `weixin.message`；否则为 11 个。扫码前必须在目标 Dot 中实际调用新实例的 `get_weixin_status` 并返回未绑定状态，本地 stdio 或另一 ChatGPT 会话不算通过。先按 [Dot 接入说明](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/DOT_SETUP.md) 检验实际回调域名并完成签名验证；精确允许确认的域名，绝不禁用公网 IP 或 TLS 校验。若期限参数没有暴露，保留实际有限期限与续约，不伪称永久订阅。
6. 在上述前提齐全后才恢复接收并建立唯一订阅。请我在微信中发送带唯一标记的文字，核验 Dot 读取、事件 ACK、回复 accepted 和手机实际出现一次对应回复。然后验证安全重启、重复去重、回调故障恢复，记录每个未通过的步骤；API accepted 单独不等于手机送达。启用 Vault 时，额外请本人发两张类似的无敏感测试图片、明确要求归档并分别标注，跨本地午夜且服务重启后取回选定的一张，核对手机收到的原件文件与宿主实际接收的原始文件 SHA-256 一致；分别记录退出登录、机器重启和订阅续期后的状态。不得用测试夹具冒充该结果。

收到 `weixin.message` 事件，读取该 ID，再按真实本人请求回复同一来信。短任务直接最终回复；长任务先简短确认，携带读取返回的 `processing_id` 与 `revision`，在五分钟租期内按需用 `report_weixin_progress` 续期。租期过期或 generation 失效时，先查已有发送状态与未完成待办，再仅对同一真实未完成来信重读获取新 generation；稳定使用每条回复的 `reply_key`，不重发 uncertain 的结果。响应时延按 [行为与可靠性指南](BRIDGE_BEHAVIOR.md) 分段诊断；本地汇总不等于 ASR 耗时、Dot 唤醒时间或手机送达。保持唯一订阅，不处理群聊、不代发给他人、不默认同步历史，不自动发送无来信推送。若用户未获得相应权限或未选择常驻主机，停在相应检查点并解释。

**macOS：** 上游官方安装器是 Linux/systemd。此项目的 [macOS launchd 实验适配](MACOS_SETUP.md) 已通过合成权限及生命周期测试；实际 Mac 新版服务和账号闭环仍待验收。不需要作者的 Mac mini，也不要求普通用户买 Mac。
