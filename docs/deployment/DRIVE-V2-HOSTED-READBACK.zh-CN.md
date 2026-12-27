# V2 独立 GitHub Runner 私人合成读取（待实际批准分支部署）

此处只读验证 Mac V2 预写 pin 和重启后 observation 两份原始 canonical JSON。它不创建 Drive 文件、不调用市场 API、不访问 V1 文件、不宣称原始竞争或原始 60 秒证明。当前测试为 mock，实际 GitHub Runner 必须另行排队执行才可计为真实云端通过。不要把这里的测试误认为额度账本/生产门禁通过。

## 条件（缺一即停）
- Mac V2 已实际只读恢复预提交的原槽位并由独立新进程回读同一稳定版本和精确字节；原竞争/写入成功数/原60秒允许仍为 UNKNOWN，绝不重放；本地 `gdt-drive-synthetic-attempt-v2.json` 和 `gdt-drive-synthetic-recovery-receipt-v2.json` 均存在且为 0600 私人记录。不可导出任何凭据或私人 ID 到聊天。
- 已经公开发布**审核后的确切两条分支提交**，远端 `main` 含同名工作流（手动分支触发依赖默认分支）且 `public-ci/v4.2-code` 指向确切审核 SHA。此前 staged 3ff4455 不包含此新 V2 工作流，不可使用该旧包直接启动本流程。
- 在唯一现有公共仓库 Settings → Environments → `gdt-drive-v2-readonly`，检查/设置 Selected branches and tags **只允许 public-ci/v4.2-code 这一 branch**，不允许 tags 或其他分支。为该环境启用必须审批的 owner reviewer，若 owner 是唯一 reviewer，必须允许 owner 审批自己的手动运行，并禁止管理员绕过保护。不得将这些字段放在仓库级或组织级 Secrets；不要启用付费功能。配置不明即停。
- 旧环境 `gdt-drive-synthetic-probe` 必须继续为空；六项新名字不得存在于仓库级 Secrets。禁止启动旧写入工作流。
- 现有 GH CLI 登录必须已是仓库 owner，不能用他人 token 或索取新的账号；GUI 路径同样必须是本人登录。

在上述条件实际确认后：
- 优先使用现有 GH CLI，`gh api user --jq .login` 必须返回 `fuyu339`。在发布包内以已验证的脚本检查远端审核 SHA、环境分支限制及 owner reviewer 后再设置环境 Secret，不需读取或输出 Secret 值。
- 或用 GitHub UI 在该环境的 Environment secrets 中添加/更新以下 6 个字段，不要改仓库级权限。前三项 JSON 为 Mac 私人原始文件完整内容（保持 canonical 字节，无额外换行）；两个 SHA 为原文件精确哈希（小写 64 位）。不要把内容复制到聊天或日志。

| 环境 Secret | 来源 |
| --- | --- |
| GDT_V2RO_OAUTH_JSON | ~/GDT-Radar/runtime/secrets/gdt-drive-oauth.json |
| GDT_V2RO_EXPECTED_FOLDER_ID | 上述同一凭据内 folder_id（只读、本机） |
| GDT_V2RO_PIN_JSON | ~/GDT-Radar/runtime/secrets/gdt-drive-synthetic-attempt-v2.json |
| GDT_V2RO_PIN_SHA256 | attempt JSON 原始字节 SHA256 |
| GDT_V2RO_OBSERVATION_JSON | ~/GDT-Radar/runtime/secrets/gdt-drive-synthetic-recovery-receipt-v2.json |
| GDT_V2RO_OBSERVATION_SHA256 | recovery observation JSON 原始字节 SHA256 |

若用已有且已登录的 gh CLI，官方支持 `gh secret set SECRET_NAME --repo fuyu339/gdt-lobal-market-radar --env gdt-drive-v2-readonly < LOCAL_FILE`，无需在命令行或屏幕显示实际值。严禁 set -x；不调用已有 Secret 读取接口。对 hash 字段，可在本机用 `shasum -a 256 LOCAL_FILE` 获取哈希，但不要传给聊天；仅直接提供给环境 Secret。若 GH CLI 不存在，使用已有 GitHub UI，不创建新账号或购买服务。

随后仅用本人在 GitHub Actions 手动运行 `GDT authorized V2 private synthetic independent readback (manual only)`，选择 `public-ci/v4.2-code`，reviewed_commit 输入**已实际推送审核过的40位 SHA**，批准环境执行。现阶段没有实际 SHA 已推送，故不执行。只返回固定、安全的最终 JSON，例如 `V2_HOSTED_INDEPENDENT_READBACK_OK`（报告耗时、byte_exact、version_verified、current_read_within_60s；无原始竞争证明），或 BLOCKED/UNKNOWN。不能以绿对勾当作实际 08:30 日报、市场运行或跨主机争用通过。

参考官方文档：
- https://docs.github.com/en/actions/reference/workflows-and-actions/variables
- https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets?tool=cli
