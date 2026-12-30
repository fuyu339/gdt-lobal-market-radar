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

## 原生正式 V2 执行桥

`OldFixedVersionReplayInput(slot,frames,clocks,initial_as_of,latest_decision_at,request,current_source_snapshot_id,native_calendar)` → `run_actual_fixed_original_version(inputs)`。调用者必须提供原始及每根闭柱独立审核时钟、原信号障碍、真实 typed GAdapterInput、当前合法源快照。此入口内部重做原版本首入验证，不接受独立传入的通过标志/结果。只有 CURRENT_FIRST_TRIGGER_VERIFIED 且非终结、原版身份、当前源与 tick 一致、实时报价归档及定时成本和确认时钟具备，才调用原 run_g_v2。旧原始版本 archive 替换临时 prior archive。缺报价、成本或确认仅返回技术证据，不产生正式资格；有早触发而未重建原事件则阻断，不复活。当前全库存/映射至正式A榜仍需上层接线及独立真实证据。

`rehearse_fixed_original_version_adapter` 为合成限定入口，使用同一原冻结事件序列及原生合成 V2 kernel，不能晋升真实A。

本次实际 Python 3.12.16：`python -B -m unittest tests.test_g_old_version_native_adapter -v` 首次2/3通过、一项fixture缺bar_start导致原合法源前置拒绝（不是门禁缺陷）；补齐fixture后仅复验该项1/1通过。旧版本 G1 合成原生 RR 实际执行，早触发拒绝，缺证保守，实际来源仍NOT_RUN。

### 当前事件绑定（单条，不等于完整库存）

`map_actual_fixed_old_g_candidate(slot,prepared,inputs,freshness_evidence,*,frames,asset,cutoff)` 为窄旧固定版本实际映射分支，普通 `_scope_g` i-1 门禁保持不变。先核对真实 PreparedRequest/四周期独立当前源与freshness，再由原旧版真实重算及 V2 原生适配器运行；原native事件ID、原target/障碍几何、原zone/version、原first signal、确认后小于6根及完整原assessment必须吻合。只有实际 ACTUAL_KERNEL_RUN 且source authority已证才返回原bound typed request到内存；不公开或序列化私有证据。若更早已有trigger/原始历史未知，仍不复活。输出canonical GCandidate仅可进入上层完整该日库存核验，绝不是完整A榜。

锁定Python3.12.16实际 `PYTHONPATH=tests python -B -m unittest tests.test_g_old_version_current_mapping -v` 1/1，测试0.085秒；合成真实原native mapper使用旧f40并确认i46，canonical event匹配，重freeze、合成晋级实际均拒绝。真实原source仍未验收，实际调用/API/Drive=0。首次旧fixture绝对import缺PYTHONPATH错误留档。

### 正式完整 Genesis slot 接线

原 `current_inventory_contexts._audit_recomputed_actual_requirements` 只在 GR/GB 明确原版本生命周期 seed 缺失时调用 `g_old_inventory_slot.audit_old_fixed_slot`；其他失败保守不改。旧原始角色从独立完整闭柱时钟目录回溯，原缺失/中断、原初始准入、全角色连续、首触等仍由独立旧版 verifier 真正执行。若原冻结版已更早触发，仅当本次完整 Genesis 先前对应同策略/周期/角色/版本/原signal的精确canonical event 已独立核验归类，才将后续slot记为**没有新出生**，不清空或重生旧事件。旧版首触待确认仅当前最新闭柱可记pending；跨日历史终态/转移未完整证明不做推断。当前正候选要求完整原生confirm至current的typed step、每根独立实际时钟及真实freshness，复用本来真实old freeze请求。原普通路径及科学门槛不变。

专项 `PYTHONPATH=tests python -B -m unittest tests.test_g_old_genesis_slot_wiring -v` 锁定3.12.16实际2/2通过，0.041秒。执行路径分派采用mock回执只验证不越门；旧原生synthetic early trigger真实运行且必须已核验同canonical旧记录才能相应无新出生。全部实际行情资格仍NOT_RUN，未网络请求。

### 旧固定版历史终态闭环（只证已知、无交易）

`g_old_terminal.old_technical_phase` 在原frozen version上逐根执行原GR确认/原advance_event，原GB使用既有独立B/C双时钟技术phase；实际入口只有此前已证原始首触/独立source、并回读终结前每根闭柱原时钟，才能记原preconfirmation终态或最新pending。不会以现价或年龄代替原状态。已确认后六根终止只能通过`prove_actual_old_sixth`真typed source、原始clock、完整六次报价/成本、连续原quote prefix、原始首障碍及标准`_clean_typed_confirmed_step`/GB `_step`显式原EXPIRED状态；边界顺序不明、缺任一quote/clock、历史报价修订仍UNKNOWN。普通GB立即前一柱冻结检查保持原默认，只有已独立验证旧版原生请求走窄旧索引参数。所有结果只是技术状态，无成交、收益或正式A自动资格。

锁定Python3.12.16新增专项 `PYTHONPATH=tests python -B -m unittest tests.test_g_old_fixed_terminal -v`：合成旧GR原三根未确认终止、旧GR/G-B原六根带真实typed fixture tape终止、缺/修订quote拒绝、旧GB原六根未回踩终止与既有i-1默认拒绝，实际3/3通过（0.689秒2项+0.255秒1项）；真实原始证据尚未取得，实际市场NOT_RUN。状态暂不支持超出原clean范围的非清洁真实价格边界或含不确定顺序的历史终止。

### 同一原始动态投影的保守旧版支持

原冻结 §12.9、§25.1、§30.3（`docs/specifications/v4.2-production-original.txt`）要求触区前既有区域和事件冻结。现有 `FrozenZone.lower/upper/frozen_idx` 及 `replay_g` 逐柱使用固定原边界；不可把持续变化的斜线投影重新解释为冻结水平，或凭当前模型反推历史首触。现有 `read_actual_v2_registry` 每次重新识别原native anchor/model、核对native projected_idx、role和bounds，`ZoneRegistry` 几何/物质变更创建新区版本。

窄增量仅允许同一独立实际审阅 trendline/channel 原v1、在全部原闭柱根 **native projected_idx、bounds、原anchor/model/hash/version、react identities、expiry、parent、原registry immutable version均不变**。例如W1自身未换完整native bar时，可跨D1/H4而`projected_at`随执行根变，仍同原冻结几何；每根`DynamicProjection.valid`及原独立actual clock审核必须完成。移动native index、价格边界、model、registry材料、已变版本或其他源不晋级。保持密集区仅中性、Fib共振、§13.2原正式独立角色当前producer仍只证明推动段completion、真实gap原role未证、转换重新准入/旧生命周期未证，不推测新规则。实际 moving model 如何以原版本逐根跟踪未有原native冻结契约，不重写科学。

Python3.12.16新增 `PYTHONPATH=tests python -B -m unittest tests.test_g_old_unchanged_dynamic -v` 2/2（0.072秒），合成trendline/channel同投影模型、移动投影差异、adjunct拒绝；合成old trendline原native G实际首触确认计算，非市场验证。没有实际独立source/registry/quote，正式A仍UNKNOWN。

### 独立真实旧版非clean已终止路径

与普通原G新增 `g_terminal_quote_v2.verify_closed_native_terminal`、原GR/GB typed step复用：旧版已经过原first-admission/同版本完整原钟、真old archive绑定、逐后确认闭柱独立源校验。允许真实首个清晰闭柱原状态 COMPLETED、INVALID、MISSED 及完整六根EXPIRED；只用原native状态与同一根**单侧**OHLC保护/目标、首个确切bid/ask冲突、原报价顺序及canonical transition的共同确认，不另造规则。短活动prefix和缺/迟到报价、both-hit、开柱或不明确顺序绝不晋升终止。后续packet不能复活。原普通六根clean入口保持默认严格。全部历史真实source仍必须独立重新核验，尚无实际A资格。

新增锁定Python3.12.16 `PYTHONPATH=tests python -B -m unittest tests.test_g_old_nonclean_terminal -v` 3/3（2项0.904秒及1项0.244秒）；原old frozen f40 GR/GB的native已确认后清晰保护/目标终态、首次参考价已到目标MISSED、short active/缺/迟报价/双边界及后续packet不复活；合成限定，零实际API/Drive。
