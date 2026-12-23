# 实际微信接入：独立运行时试装 (experimental)

当前仓库自己的产品原型不是完整微信服务。为了让收到海报的用户能真正开始接入，我们新增独立上游运行时路径，而非要求访问作者私人服务。

## 源码与许可

- 通信运行时：[cd233ljx/wechat-dot-bridge](https://github.com/cd233ljx/wechat-dot-bridge/tree/3a7595d17dae95afadbda5cbc22573fff96727a9)，固定 commit `3a7595d17dae95afadbda5cbc22573fff96727a9`，MIT。它实现真实 iLink HTTP、二维码绑定、SQLite 持久队列、MCP 工具与签名事件，以及 Linux systemd 安装器。
- 上游及第三方代码保留原版权、许可与 [NOTICE](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/NOTICE.txt)，不把上游 MIT 代码改成我们的非商业许可证。此仓库自有新增内容按 [LICENSE](LICENSE) 授权。
- 这不是对作者私人试验服务的源码发布、部署版本证明或新用户闭环证明。上游 [历史验收](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/history/REAL_VALIDATION.md) 记录其维护者本人真实文字闭环，不能代替你自己的验收。
- [腾讯协议参考](https://github.com/Tencent/openclaw-weixin)；[OpenAI Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)；[MCP Events](https://developers.openai.com/plugins/build/mcp-events)。

## 宿主架构

微信 iLink ⇄ 长期运行的 Linux 主机（消息轮询、SQLite、私有附件、事件 worker、回复队列） ⇄ OpenAI 私有 Tunnel / 签名 webhook ⇄ 本人已有 Dot。Tunnel 客户端与桥接服务在同一可信边界，不开放公网 MCP 入口。Dot 的临时计算环境用于安装辅助、测试或任务推理，不是唯一运行时、状态库或备份。

用户可用常驻 Linux VPS，或参考 [macOS 实验适配](MACOS_SETUP.md) 使用自己的长期在线 Mac。不要要求作者的 Mac mini。普通 PC 休眠会断开服务；短时云沙箱不能代替生产宿主。服务器必须实测到微信服务和 OpenAI 回调的网络可达性。部署成本、账号访问能力和地域可达性由用户决定，不保证免费。

## 从零开始

**优先使用 [BUNDLE_INSTALL.md](BUNDLE_INSTALL.md)** 的整包安装器，自动生成一个 Tunnel profile、一个 MCP（24 项工具：11 项通信 + 13 项 Vault）和一套新服务；以下保留原 11 项通信工具的底层参考流程。

可以把 [DOT_AUTO_SETUP.md](DOT_AUTO_SETUP.md) 发给自己的 Dot，由它在授权后按检查点协助安装。

在**准备持久部署的 Linux 主机**上，确认 git、Python 3.11+ 和 uv。先确认本人现有 Dot、OpenAI Platform Tunnel 相关权限、ChatGPT 私人开发者插件及 MCP Events 权限。仅有 ChatGPT 订阅并不保证所有这些能力开放。

1. `python3 prepare_runtime.py` 显示计划；`python3 prepare_runtime.py --fetch` 下载固定上游源码。不读取个人历史，不启动服务。
2. 检查 `bridge-runtime/LICENSE`、`NOTICE.txt`、源码、锁文件和配置；本人同意后 `python3 prepare_runtime.py --test`。此命令并非安装生产服务。测试失败就明确报告。
3. 依 [固定版安装文档](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/INSTALL.md) 在本人 Linux 环境准备私有配置、独立状态目录及官方 Tunnel 客户端。凭据仅在本机可信输入，绝不贴给 Agent、GitHub 或聊天。
4. 本人从新账号扫码绑定或明确选择自己的既有绑定；保持接收暂停。不得在另一个接收服务仍运行时复用相同绑定。
5. 在本人 ChatGPT 创建仅自己可用的私人 Tunnel MCP 插件，按 [Dot 接入文档](https://github.com/cd233ljx/wechat-dot-bridge/blob/3a7595d17dae95afadbda5cbc22573fff96727a9/docs/DOT_SETUP.md) 核验实际回调主机、TLS、安全校验及唯一 `weixin.message` 订阅。不要关闭私网地址阻断、签名或 TLS 校验；DNS 错误优先诊断可信公网解析结果。
6. 在绑定与订阅验证完成、且不存在第二接收者后，按文档启动接收，并让本人用微信发唯一标记的文字。必须在原手机看到一次对应回复，才是成功；然后验收重启、网络中断和重复事件。不自动代用户向第三人回复。

## 当前试验结果

在独立 Linux 测试环境，固定版本源码检出及锁定依赖安装成功。MCP、事件、DNS、登录、安装、存储、处理状态与停机恢复相关的 142 项定向测试均通过。全套 404 项中 2 个失败、14 个报错、1 个跳过；日志显示运行时 Unix socket 被当前受限测试环境拒绝，导致运行与调度验收不能完成。此环境不是可用于生产部署的证明。随后在独立的 GitHub Actions Ubuntu runner 重新运行全量 404 项：[实际 CI 日志](https://github.com/YukiMeta/wechat-gpt-bridge/actions/runs/51084355880)，403 项通过、1 项可选测试跳过、0 项失败；[CI 工作流](https://github.com/YukiMeta/wechat-gpt-bridge/pull/6) 已合并。真实独立账号扫码、微信手机送达及生产宿主重启测试仍是发布门槛。

## 独立记忆（首个可测试切片）

常驻节点的传输状态不是面向使用者的长期记忆产品。已新增 [Vault 实验扩展](VAULT_SETUP.md)：本人逐条授权保存原件、日期/标签检索和同一 MCP 原件回传队列；旧传输缓存过期后仍能检索合成原件。整包安装器已提供实验性自动准备；支持选定原件和本人确认笔记的回收、恢复和导出，以及 Obsidian 兼容快照。独立用户真人闭环、自动结构化总结、日/周合并、加密备份仍待验收或实现；不导入人际微信聊天，不默认读收藏或历史。响应与租期恢复请参见 [行为与可靠性指南](BRIDGE_BEHAVIOR.md)。

