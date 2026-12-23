# 单一 MCP 归档扩展（实验版，未真人闭环）

一个用户、一个自己的私人 Secure MCP Tunnel、一个微信绑定。通信仍使用固定版 MIT 上游；本项目新增 Vault 工具，与原有 11 项微信工具、同一 `weixin.message` 事件共用一个 MCP 入口。不安装额外 Agent，不需要模型 API。没有修改上游源码。

## 已实现的最小垂直切片

- `vault_save`：仅对本人明确要求保留的**当前来信附件**，按 UTC 日期复制原始字节至独立持久目录；保存名称、类型、标签、SHA-256、来源不透明 ID，默认不导入历史、第三方聊天、不自动归档、不保存秘密。标签由用户提供或确认（暂不支持自动 OCR/图像语义）。
- `vault_search`：日期、类型、关键词/标签的交集，返回至多 20 条候选；用短关键词，可分词查询，多个候选需本人确认，不擅自猜测。直接用 `time_zone` 指定用户真实时区（例如 `Asia/Hong_Kong`），按当地自然日搜索。未给时区则 UTC。升级前只有 UTC 日的历史记录会标为 `date_precision:day`，边界日保留可能候选，不能凭空确定具体时间。
- `vault_preview`：对一个已选中的归档图片候选，读取经过完整性校验、最长边 1600px、至多 1 MiB 的 JPEG 缩略图给同一个 Dot 辨认；不会发到微信，不修改归档原件。仅在本人查找需求相关时使用，不做批量浏览。
- `vault_return`：原件完整性校验后，本机以文件形式暂存并走既有回复队列，要求当前本人来信的处理租期和稳定回复键；不向其他人发送，不把原件经 MCP 上传云端。手机是否收到仍需确认；只能保证归档时收到的字节，不恢复微信之前压缩过的原片。
- `vault_status`：当前绑定者的归档计数和字节，不暴露路径；跨账号不共享；单文件上限 20 MiB，默认归档预算 1 GiB。预算不足则拒绝新归档，不静默清理。

归档文件按 `owner-scope/YYYY/MM/DD/SHA256` 放置，`vault.sqlite3` 保存索引，不依赖微信传输缓存的 7 日回收或 Dot 记忆。需要定期私有备份目录（含索引及文件）。没有图像识别、向量、自动总结、FFmpeg 工具、在线删除/导出、完整一键安装或长期稳定性证明；这些是后续功能。归档是本机私有权限而非自动磁盘加密；请勿保存敏感文件。用户可以暂停使用扩展；安全删除与迁移目前需本人在授权宿主操作，不能承诺安全擦除。切勿把归档目录放在 Git 仓库。

## 独立新安装的接入方法

首选 [BUNDLE_INSTALL.md](BUNDLE_INSTALL.md) 和 `install_bundle.py`，自动生成单一 MCP 入口，无需手工修改 YAML。以下仅为旧版独立新安装的手工接入备选。完成 [RUNTIME.md](RUNTIME.md) 中的固定上游准备、用户授权和**新**私人配置。仅在尚未启动的新安装，检查生成的 `tunnel.yaml`，保留官方 tunnel 客户端、现有控制面及单个 `main` 通道，只替换 `mcp.commands[0].command` 为下面完整命令（绝对路径以实际主机为准；包含空格时按 shell 规则引用）。不要修改已经运行的生产 profile，不创建第二 Tunnel 或第二微信消费者。

```sh
/ABSOLUTE/PROJECT/bridge-runtime/.venv/bin/python -B /ABSOLUTE/PROJECT/vault_runtime.py --upstream-dir /ABSOLUTE/PROJECT/bridge-runtime --config /ABSOLUTE/PRIVATE/bridge.json --vault-dir /ABSOLUTE/PRIVATE-ARCHIVE --enable-vault
```

归档目录必须由本人选择，和桥接状态目录分离、不包含或被包含于桥接状态目录，且不能是仓库目录。`--enable-vault` 是本机操作者显式开启该能力；每个归档仍需用户指定。新入口启动时要求固定 Git revision、无源代码修改，保留原有 Store、Events、微信 workers 和 SDK 安全约束。`vault_runtime.py` 不自行绑定、创建 Tunnel 或注册插件。

按 [DOT_AUTO_SETUP.md](DOT_AUTO_SETUP.md) 添加一个私有 MCP，验证同一 `tools/list` 出现 11 项通信工具 + 5 项 Vault 工具，同时可发现 Events。不要按四类功能安装四个插件。用户不需要给 Dot 任意 Shell 或全盘权限。

## 验收（目前为自动化夹具）

```sh
PYTHONPATH="$PWD/bridge-runtime" bridge-runtime/.venv/bin/python -B -m unittest -v test_vault_runtime.py
```

12 项合成测试：新增香港跨日、纽约夏令时边界、老库无损迁移、单图预览与拒绝损坏/跨归属/非图片等验证；另有原 8 项通过：真实固定版 Store + 官方 SDK 的工具发现和事件保留；默认不保存；保存后模拟 8 天、清理桥缓存、重启两个数据库，仍能按中文标签和日期检索，使用同一 MCP 从独立文件暂存到既有回复队列，队列文件字节完全一致；检查重复回复、账号隔离、错误参数、文件权限、符号链接拒绝、校验失败与配额。测试无真实账号、未联网，也未验证实际手机收件与独立扫码。

真人验收仍要求：1. 从海报打开 GitHub、独立常驻宿主准备。2. 本人创建/授权一个 Tunnel、添加一个 MCP。3. 本人微信扫码、续期订阅稳定、手机收到回复。4. 本人发无敏感图片，明确“收好，标签蓝色沙发”，隔日（并测试传输缓存过期）问“上周那张蓝色沙发”，确认收到归档文件；完整链路还需断网恢复、无重复发送、权限拒绝测试。若任何环节失败，报告真实失败点。不要声称已完全交付。
