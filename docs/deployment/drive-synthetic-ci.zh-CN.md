# 专用 GDT Drive 合成探针的 GitHub CI 手动入口（未推送/未运行）

- 只支持现有仓库 fuyu339/gdt-lobal-market-radar，公开代码分支 public-ci/v4.2-code。
- 无任何真实数据、私人文件夹 ID、Token、API Key 或报告内容写入此公开工作流。
- 只接受仓库所有者手动 workflow_dispatch；actor/triggering_actor 必须为 fuyu339，并要求填写准确经独立审查的 40 位 commit SHA，与事件 SHA 完全相同。不是自动定时任务，不响应 PR、push、外部 repository_dispatch 或复用工作流。
- GitHub 只读 contents 权限，匿名精确检出、Git fsck，系统 Python3.12，禁止任何第三方 Action 读取 Secret。不上传缓存、工件、不部署 Pages，不调用 Twelve，不进行真实市场计算。
- 探针的已审核共享 Python 入口必须存在；仅从用户配置的 GDT_DRIVE_OAUTH_JSON 读取租约和授权记录。scope 必须严格等于 drive.file。真实文件夹 ID 只从安全记录读取，并与用户单独设置的 GDT_DRIVE_EXPECTED_FOLDER_ID Secret 严格比对；代码/工作流不硬编码。
- CLI 输出先在内存捕获，工作流只打印经严格白名单验证的合成冲突结果/计时，绝不打印原始 stdout/stderr 或凭据；真实 Drive 仅限获准专用文件夹的合成探针，真实行情、账本、日报不得用于试写。

## 用户与工程师最少实际操作

1. 在 MacBook 私人运行目录，以已经审核的一次性 OAuth 工具跟随 Google Picker，确认只授权专用私人 GDT 文件夹。成功获得模式0600的本地凭据文件后才继续。不向聊天、邮件或其他服务提供凭据。
2. 工程师必须先审核并推送无秘密、无私有文件夹ID、无受限数据的公开代码及工作流。现有 main 默认分支只含少量文件；GitHub workflow_dispatch 要求工作流文件存在于默认分支。**单独推送开发分支不保证可手动触发**。需要所有者明确安全地将这一已审查工作流文件部署至默认分支；实际执行时仍严格限定 public-ci/v4.2-code。不能强推或改仓库属性。
3. GitHub 仓库管理员创建/保护 gdt-drive-synthetic-probe environment，并只允许已审查分支，按可用免费功能设置用户审批；核查无不可信的仓库写权限、工作流不得接受来自外部代码或 PR 的秘密访问。优选 environment 独立 secret 而非全仓库 secret；如果按用户批准使用 repository Secret，先确认仓库中全部拥有 Secrets 可见性的工作流以及所有写权限均受控（仓库 Secret 不天然限一个工作流）。不能满足则不上传 Secret。
4. 用户自行设置 GDT_DRIVE_OAUTH_JSON Secret，使用现有 GitHub UI 或（如已安装并登录）gh; 不将文件打印至终端/聊天。示例命令（环境 Secret 更窄，符合第3项时才使用）：
   gh secret set GDT_DRIVE_OAUTH_JSON --env gdt-drive-synthetic-probe --repo fuyu339/gdt-lobal-market-radar < "$HOME/GDT-Radar/runtime/secrets/gdt-drive-oauth.json"
   另外由用户在相同环境中直接设置 GDT_DRIVE_EXPECTED_FOLDER_ID，值为已批准文件夹的准确 ID，不放进代码或日志。若使用 repository Secret，去掉 --env 参数，但仍遵守第3项。凭据仅由用户直接设置；如授权范围变动，立即撤销 Google OAuth 授权并删除 CI Secret。
5. GitHub Actions 手动运行此工作流，选 public-ci/v4.2-code 分支并输入当前经审查的准确 commit SHA。查验实际运行ID、源commit和最终安全状态。CLI 状态只证合成工程探针，不证真实额度账本持久化、独立 owner、API、真实日报。
6. 用户将此专用 Google Drive 权利授权仅给 GDT 使用；如果该 OAuth client 为 External / Testing，Google 可能在7天后使刷新令牌过期。应在获得足够官方许可的前提下由用户配置长期合适的 consent 状态或重新授权。无法维持时 fail closed，不扩大 scope。

当前仅工作流本地静态检查。实际 Secret、远端分支保护、合成写入/回读/争用及恢复、独立无 Mac 运行及 60s 真正预约到请求发送仍 NOT_RUN。没有新增费用、账户、真实交易。
