# GDT 专用 Drive 第二环境合成重启读回（仅手动，未远端验收）

第二套工作流 gdt-drive-synthetic-recovery.yml 使用同一个受控环境与互斥组。
只允许仓库所有者 fuyu339 手动 workflow_dispatch，在现有 public-ci/v4.2-code
分支，对准确经审查的 commit SHA 执行。匿名 Git 精确检出、contents: read；
无第三方 Action、原始日志、Artifacts、缓存、Pages、市场 API 或正式资格。
工作流固定调用共享 CLI 的 --ci --authorize-synthetic-probe --recover 分支；
没有新的探针写入、重新预约、普遍文件列举或删除路径。

## 先取得独立本地合成探针收据，再用云端全新 runner 读回

用户在 MacBook 已授权、获准的唯一 Drive 文件夹内完成本地合成冲突探针，
以实际成功状态及 receipt 为前置。收据默认保存在私人 runtime/secrets/
gdt-drive-synthetic-probe-receipt.json，必须保持原始字节，严禁发聊天、公开仓库或日志。
第一次若因未知原因失败，不重试写入、不生成新 receipt；先审查现有结果。

GitHub 环境 gdt-drive-synthetic-probe 应使部署分支仅允许 public-ci/v4.2-code，
按现有免费功能添加所有者审批及相应分支保护；只允许受信任的写权限和受审查工作流，
不得让 PR/fork 或其他外部代码调用 Secret。环境 Secret 比 repository Secret 范围窄；
若使用 repository Secret，必须先确认所有可访问该 Secret 的工作流及具有写权限的人均受控。
不能满足时停止，不发送凭据。

用户直接在 GitHub UI 或已安装且登录的 gh CLI 配置原两个 Secret
GDT_DRIVE_OAUTH_JSON、GDT_DRIVE_EXPECTED_FOLDER_ID。另需两个环境 Secret，
都不通过聊天，内容严格来自本地合成成功收据。以下 POSIX 命令不打印内容：

    P="$HOME/GDT-Radar/runtime/secrets/gdt-drive-synthetic-probe-receipt.json"
    test -f "$P"
    gh secret set GDT_DRIVE_SYNTHETIC_RECEIPT_JSON --env gdt-drive-synthetic-probe --repo fuyu339/gdt-lobal-market-radar < "$P"
    shasum -a 256 "$P" | awk '{print $1}' | tr -d '\n' | gh secret set GDT_DRIVE_SYNTHETIC_RECEIPT_SHA256 --env gdt-drive-synthetic-probe --repo fuyu339/gdt-lobal-market-radar

不从工作流输入任意 folder/file ID；仅从私有 receipt、与 OAuth 记录的一致的独立文件夹 pin，
及原始 receipt SHA256 确认 exact byte binding。读回 CLI 还须验证 Drive 文件夹的私人 ACL、
同一文件的直接 parent、获准 app 的 synthetic lane 及 winner SHA。
工作流只打印严格固定的安全结果（成功/失败、字节一致、时间、市场未运行），
不输出 raw stdout/stderr、任何 folder/file ID、凭据、receipt 本身或未知异常字符串。

60 秒仅为此次合成重启读取的发送/执行技术观察上限；
不等同实际额度账本的独立预约→发送门禁、真实 owner、provider usage、真实市场或正式部署。
第二 runner 必须在 MacBook 不依赖实时参与的情况下独立执行；目前未实际运行。

## 所有者直接安全 GitHub 推送（目前仍需本机授权）

**不得从完整私人研究目录推送，也不得使用私人 Git Bundle。**
使用仅含合规公开代码/历史且经独立审查的完整公开工程 Bundle；不要使用缺基础版本的增量包。
从交付凭证取得完整 bundle SHA256 与目标 commit SHA，下面的 BUNDLE、BUNDLE_SHA、APPROVED 是占位，
必须用实际交付值替换。只使用现有账户、已授权的正常 HTTPS Git 凭据（浏览器/现有 credential helper）；
不要把 Token 放到 URL、命令参数、聊天或文件。无 force push、无新仓库。

    BUNDLE="$HOME/Downloads/GDT-public-only-<交付版本>.bundle"
    BUNDLE_SHA="<交付的Bundle SHA256>"
    APPROVED="<交付的完整公开commit SHA>"
    printf '%s  %s\n' "$BUNDLE_SHA" "$BUNDLE" | shasum -a 256 -c -
    git clone --branch candidate-hybrid-coordination "$BUNDLE" "$HOME/GDT-Radar/public-ci-release-<交付版本>"
    cd "$HOME/GDT-Radar/public-ci-release-<交付版本>"
    git fsck --full --strict
    git bundle verify "$BUNDLE"
    test "$(git rev-parse HEAD)" = "$APPROVED"
    test -z "$(git status --porcelain)"
    git remote set-url origin https://github.com/fuyu339/gdt-lobal-market-radar.git
    git fetch origin refs/heads/public-ci/v4.2-code
    git merge-base --is-ancestor FETCH_HEAD HEAD
    git push origin HEAD:refs/heads/public-ci/v4.2-code

上述 git fetch、GitHub 登录、git push 只由用户本机执行；如远端 branch 进展导致
merge-base 不再通过，或者分支保护拒绝，则停止并报告，不覆盖、强推、删除分支，
不把私人对象混入。验收以远端真实 branch HEAD == APPROVED 为准。
GitHub 官方文档明确 workflow_dispatch 的工作流文件必须存在于默认分支，才能手动运行。
当前项目默认 main 与 public-ci 是不同分支。因此上面的分支 push 仅是第一步；
由用户明确授权只在 main 加入两个经审查的手动工作流文件，不 merge 整条开发/私人分支。
在完全独立的默认 main clone 中：

    PUBLIC="$HOME/GDT-Radar/public-ci-release-<交付版本>"
    git clone --branch main --single-branch https://github.com/fuyu339/gdt-lobal-market-radar.git "$HOME/GDT-Radar/public-main-workflows"
    cd "$HOME/GDT-Radar/public-main-workflows"
    test -z "$(git status --porcelain)"
    mkdir -p .github/workflows
    cp "$PUBLIC/.github/workflows/gdt-drive-synthetic-probe.yml" .github/workflows/
    cp "$PUBLIC/.github/workflows/gdt-drive-synthetic-recovery.yml" .github/workflows/
    git add .github/workflows/gdt-drive-synthetic-probe.yml .github/workflows/gdt-drive-synthetic-recovery.yml
    git diff --cached --name-only
    git diff --cached --check
    git diff --cached
    git commit -m "Register reviewed manual synthetic Drive probe and readback workflows"
    git push origin HEAD:refs/heads/main

提交前用户必须检查变动只为这两个工作流文件，且与受审核公开版本的内容一致；
如 main 有分支保护需要另行审批/PR，遵循原保护，不绕过。
从 GitHub Actions UI 选择 public-ci/v4.2-code 分支，填写 reviewed_commit=APPROVED，
执行独立 readback workflow（不要误选 main 参考；job 明确拒绝 main）。
实际真机数据范围、账本、行情/API、正式日报及 Pages 仍未验收；不对它们提前承诺。

官方来源：
https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch
https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow
