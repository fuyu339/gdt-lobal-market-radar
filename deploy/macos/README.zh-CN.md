# MacBook 混合雷达 · 公开代码候选包

本包仅包含公开代码、原有合规规范及已明确区分的合成测试；不含私人历史收据、数据库、当前市场报告或任何密钥。真实行情接入尚未授权/验收，不能发布真实日报。原冻结规则和原日报不受影响。公开评分定义仅移除内部审批标识并更新对应投影哈希，评分公式/权重70和G5/G6 60门槛不改变。

Apple Silicon ARM64，Python 3.12。此前已有工程可原样保留。首次在终端进入解压/clone后项目根目录：

```sh
export PATH="$HOME/.local/bin:$PATH"
bash deploy/macos/install.command
bash deploy/macos/status.command
bash deploy/macos/scan.command --synthetic-demo
```

第三条仅运行固定合成数据验证两段核心程序，生成本地私有JSON；不是市场机会。默认 `scan.command`、`start.command` 不请求联网，不读凭据；`--saved-report` 未包含私人收据、明确阻断。无需提供API Key。Mac真实运行需先核验账户权利、统一协调身份及实际新行情源。

一套Python核心，Mac工具只管理环境与本地状态，公开与私人数据路径隔离。项目默认私人状态目录在仓库外 `~/Library/Application Support/GDT-Radar`，不提交至GitHub。`backup.command` 和 `restore.command` 仅支持该目录内已合法取得的SQLite，备份文件及摘要独立排他创建、fsync并回读，未完成回执、伴随WAL/SHM/回滚日志或摘要不一致时拒绝恢复至新目标；不覆盖已有数据库。文件系统持久化失败时停止；不是云端备份。 update.command 仅校验用户审核的本地Bundle，在Git项目工作树内使用。uninstall.command 不自动删除私人库或账户凭据。公开源代码不改现有Pages和日报。

实际 Mac ARM64 pip 安装、真实行情、完整TOP10、08:30云端及Mac备份发布尚未验收。Linux工程测试不能替代真实设备验收。


## Public candidate core v2

Mac default private runtime is ~/GDT-Radar/runtime; an explicit GDT_MAC_STATE is still supported. The source-only candidate contains the same independently audited conditional horizontal/dynamic/impulse calculations and private report/index writer, without any actual private source data, authority or receipt. Current and batch real source runtime are unregistered and fail closed. Existing dependencies need not be installed again if already verified. Synthetic-demo only is not live data. The saved private report is intentionally NOT included.

    bash deploy/macos/scan.command --current G18 D1 --report
    bash deploy/macos/scan.command --batch G18:D1 G19:H4
    bash deploy/macos/status.command --archive

These current or batch invocations cannot create new actual reports until an independently authorized private runtime is registered. Archive status shows only prior verified private index metadata, never current opportunities. Public Pages publishing and 08:30 operation are NOT_RUN. No old reports, private history, API keys, claims of real validation, or auto-enrollment are provided by this code projection.

### 无网络备用日报
使用已经验证的现有本地备份，不启动云端采集，也不覆盖普通日报：
```bash
GDT_MAC_STATE="$HOME/GDT-Radar/runtime" bash deploy/macos/scan.command --backup-report YYYY-MM-DD
```
实际执行使用锁定 Python 3.12.16 和七项依赖；可读取健康数据-only备份，
局部不可用的资产/周期明确标记覆盖缺口。独立副本中真实重算，不修改原备份。
本地报告依据备份行情截止时间，不是当前08:30正式日报；未证正式净RR保持UNKNOWN，
扩展未有本地合法授权不扫描，不调用行情API、Drive或AI。

备份同日更新：当前日报完成后仍只读最新私人manifest；旧快照和日报保持，只有更新的有效云端generation才新备份。相同manifest不重复下载；更新manifest中的完全相同文件从已经校验的本地快照复制并复核SHA，仅新内容从私人云端下载；无法确认远端不等于云端损坏。
扩展资产离线计算（可选）：实际权益审核后，仅将同一份准确已审核私人登记包一次性保存在 `$GDT_MAC_STATE/rights/GDT-production-v1-expansion-policy.json`（目录0700、文件0600）。常规备用 `scan.command --backup-report` 会在本地独立验证当前授权、已备份数据及原始SHA，权益无证/过期仍继续基准12资产并标注未运行范围。绝不从不明文件生成权益，不由Mac联网采价，不需要每日人工操作，未获合法许可不要放置此文件。现有生产保护不变。
