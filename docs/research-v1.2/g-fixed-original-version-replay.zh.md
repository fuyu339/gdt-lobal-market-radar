# GR/GB 长期固定水平原版本首触/突破核验（实际证据待取得）

原冻结 `src.production.g.replay_g` 明确从真正 `zone.frozen_idx+1` 扫描GR首次触区（12个完整柱内；无触后EXPIRED），GB首次收盘超过原ATR/tick突破buffer（没有任意重新冻结的起点）。新信号前一根不能假作旧zone第一次合法准入；同一旧event不能重放或复活。

实际入口：`src.production.integration.g_original_version_replay.verify_fixed_original_version_replay(slot, frames, clocks, *, initial_as_of, latest_decision_at)`。

范围先只覆盖独立可证的固定水平原始version=1（非动态、转换、冲击/辅助）及真实原父级≥3.5/角色同向。必须有以下**独立实际**证据（不新增真实来源、凭据、授权、API或交易）：
- 原 `CandidateSlot` exact id、当前prior和signal两原证据ID及原prefix摘要；完整四周期真实approved源框架由实际严格V2读取（非caller自报）。
- clocks 精确映射每个执行周期闭柱ISO UTC，从原首次准入前一根直至当前signal，全部 `V2SnapshotClockEvidence`，原独立review SHA及真实 source/registry，实际审阅必须在下一潜在触区柱开始前，不能倒填。源连续/闭柱、revision/availability和原版本同时独立重算。初次确认必须位于独立前一根与原首次准入根之间；该前一根原raw ID完全不在审核库存。更早确认、同版本回归而非首次、已失效/版本变更、当前重新几何识别/动态投影等尚缺正式因果证据均保守UNKNOWN。
- 实际独立核对首次融合registry同raw ID原生首个版本1、first_known_at与version_known_at均等于原first registry root，后续每闭根完整独立核对固定水平原member ID、version、role、几何、原known/created/confirmed、star、parent、融合registry material及原版本始终相同。不能只查当前与旧两端：原registry `observed_presence_suffix` 明确同一material版本可能缺席后再出现，且断档本身不证明有效年龄。
- 先用原G kernel、初次真实frozen_idx、独立已知此前全部闭柱，**不传当前障碍**，只判断首次触/突破是否已发生 earlier。一旦已有此前trigger，只返回 `ORIGINAL_G_EARLIER_TRIGGER_EVENT_HISTORY_REQUIRED` 与原event ID、原signal time，保留为未证原历史事件，绝不按照今日障碍推断此前target/confirmation/终态、绝不在当前新生。只有真实原历史事件生命周期重算才可继续处理该事件。
- GR早已12闭柱无touch过期，或者真实当前首触原P/S/strict-approach失败、真实当前无首次触/突破，则是对应窄范围技术负槽 `NO_BIRTH_TECHNICALLY_VERIFIED`，不把UNKNOWN当负；不等全市场库存。
- 当前才出现原真正首次trigger：调用原signal根独立完整障碍、实际批准source原tick及全根合法tick grid，用真正旧frozen_idx重算原G结果；`CURRENT_FIRST_TRIGGER_VERIFIED` 返回真正首次原 `GZoneArchive`（原first独立clock，非当前i-1 archive）、实际signal `GObstacleArchive`（signal独立clock）、原 `GEvent` 和两clock绑定；已有严格 `run_g_adapter` 可以消费这些精确旧origin/signal archives，仍须完整原正式quote、成本、确认、评分、生命周期绑定等，不直接授正式A。

本模块不接管原first admission guard的其它路径。尚缺当前实际原首次完整根、独立中间根、旧原事件历史的调用仍UNKNOWN，不伪造历史空seed。当前实际数据/时钟许可证均未取得，不宣称真实新增任何G机会。

锁定3.12.16定向合成 `PYTHONPATH=.:tests python3.12 -B -m unittest tests.test_g_original_version_replay -v`：GR、GB双方向较老fixed origin且首次trigger在当前；早先有trigger保留并阻断当前；GR真正无touch期满不复活及GB当前无突破证明窄负槽；实际缺旧clock拒绝且未进入source调用。全部合成不授actual，0 API/Drive。
