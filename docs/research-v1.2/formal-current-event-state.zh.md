# 正式当前事件库存持久化：普通SQLite，复用私人日报现有备份
仅独立当前正式producer实际完整重算后，才保存该资产正式库存。路径必须是已存在且当前用户独占的私人 `daily-runs.sqlite`（0600普通单链接、父目录0700、非Git、绝对路径）。无新数据库、无实际API/Drive写入、无新采集者。已有云唯一生产写入和事务/备份路径保留，Mac仅可在独立临时副本中重验，不允许写原备份或由备用计算写云状态。

```python
from src.production.lifecycle.formal_current_inventory_state import produce_and_checkpoint, load_seed_reference
# 已获批准且由现有云单一写入者在正式日常备份前执行：
checked, receipt = produce_and_checkpoint(existing_private_daily_runs_sqlite, owner_private_evidence_directory,
                                           assets=registered_assets, analysis_at=actual_decision_clock)
# 使用 checked 同一次实际producer结果进行 A 评级；不要再调用producer重复计算。
# receipt只允许私有保存；公开日志不得输出私人hash、身份、原始计划。
seed = load_seed_reference(existing_private_daily_runs_sqlite, instrument_id)
# seed["current_verified"]始终False；必须重验真实源/当下时钟/完整原始事件。
```

入口不接受自行拼写的inventory/result JSON。内部调用固定actual-current producer（source、合法权限、当前完整时效、原独立生命周期/事件+旧seed、原完整PA/G runner 必须通过）。当前旧seed/carrier及完整实际生产证据仍未齐，不宣称有完整正式库存。只有同一资产当前市场独立证实、原formal replay与原独立live inventory、PA/G actual runner 完整，原期别30条replay收据全部完整且source/price证据和frozen原zone版本/事件SHA齐全，才写一个append-only checkpoint。仍不替代正式net RR、四周期等原标准。每资产可独立标UNKNOWN；部分资产成功不等整个A盘完成。

两张追加表（原 `runs` 行保持不变）：
- `formal_inventory_checkpoint_v1`：decision_at、原资产和source scope、rules、原period replay收据及其独立验证绑定、原事件历史和技术状态/zone_version/frozen birth版本与原验证凭证、当前内容SHA、上个checkpoint SHA。逐资产事务原子提交，原已验证记录不覆盖。私有，仅随原生产SQLite backup/restore。
- `formal_inventory_observation_v1`：当日完整或未知状态、固定原因、保留的旧checkpoint SHA；partial不覆盖完整head。

跨日恢复必须重新执行原独立实际producer，不以复原JSON/数据库head声称当前资格，不直接用原 `recover_existing_event` 消费自填证据。旧active必须由独立完整replay带回、原绑定/zone版本/历史前缀一致；新已验证bar仅推进，重复旧钟绝不重放。缺旧active seed或历史证据即保留旧head并把该资产从当前A评价中剔除，等待独立源重新验证。旧终止即使不在新的30bar窗口仍留存，其相同ID不能变状态或复活，原已完成历史照存；事件“技术状态”不表示交易真实成交。跨日真实旧原始独立审查材料仍需由合法证据生产者保存和读取（该状态表保存原replay receipt SHA及原frozen证据，不冒充缺失raw envelope新授权）。

测试：`python3.12 -B -m unittest tests.test_formal_current_inventory_state -v`。明确 `rehearse_checkpoint` 仅接受SYNTHETIC资产，用原 `replay_initial_30` 真正运行完整30bar，写独立合成lane，真实seed读取永不见该数据。合成完整/失败不覆盖/跨日继续旧active/终止不复活验证不等实际市场或Mac真机验收。
