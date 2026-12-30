# 正式当前市场数据时效核验（V2接口，不是新增实际许可）

历史源批准截至 `market_as_of` 不等于日报的 `analysis_at` 已有最新可知市场。该独立组件只接受真实现有正式批准源数据库和独立登记当前完整日历/版本证据。型别：

```python
from src.production.structure.formal_obstacle_v2_source import ActualAttentionRequest
from src.production.structure.formal_current_freshness import CurrentFreshnessEvidence,verify_actual_current_freshness
# 在正式owner-private目录读取真实注册证据原字节，SHA必须独立审查登记，不能由被审查对象自证。
r=verify_actual_current_freshness(
    ActualAttentionRequest(source_db,snapshot_id,instrument_id,execution_tf,market_as_of,analysis_at),
    CurrentFreshnessEvidence(review_bytes,registered_review_sha256),
    native_calendar=registered_native_fx_historical_calendar_or_none)
```

当前原始 review JSON 精确顶层字段：
- schema = `GDT_V2_INDEPENDENT_CURRENT_FRESHNESS_V1`
- config_hash（冻结生产config及合法权利matrix组合digest）、source_contract_sha256（已批准canonical calendar contract 的digest）、source_snapshot_id、instrument_id、source_id、market_as_of、analysis_at、reviewed_at（须等于actual analysis_at，带时区UTC，不允许事后自称历史时钟）
- independent_review_reference（独立读回证据编号）、official_calendar_url（精确canonical官方reference）、official_publication_url（合法来源的发布时间／状态审阅依据；独立监管在登记外部SHA前须真实核验来源）
- historical_calendar_sha256（原native FX独立审核日历pin，Binance原生UTC为null）
- source_prefix_digests 与 source_availability_digests（四周期精确价格和published_at、revision_published_at、retrieved_at绑定，须与真实现有数据库独立读回一致，缺字段不得自行填补）
- periods 对象四周期 MN/W1/D1/H4，各精确三字段 `last_observed_close`、`revision_review_reference`（在真实分析时点独立核验源最新修订，而非手写fresh=true）、`tail`（时间顺序数组）。每条尾部记录 `{start, end, kind, due_at, publication_status, reference}`。kind=BAR 或 CLOSED；BAR 必须给经独立证据证明的预期发布截止，不能用猜测延迟；CLOSED 只允许真实native FX独立官方闭市证据，due_at=null/status=NOT_APPLICABLE。Binance 24/7 UTC 禁止凭缺柱虚构闭市，严格H4、D1、周一UTC W1、月初UTC MN边界。

尾部从真实最新观测收盘 `last_observed_close` 连续、无重叠覆盖至 `analysis_at`。最后一个形成中bar可跨越分析时点，status=FORMING；已收盘且超出历史市场cutoff的bar，如独立证据确证尚未发布、due_at严格晚于actual decision，标为PENDING_PUBLICATION；其余已发布/到期/未知缺柱标为缺失。历史cutoff内有完整bar却没有源行是原批准历史冲突，拒绝，不当合法延迟。任何不完整尾部、缺少独立时钟/修订/权利、错误pin或非canonical源保守UNKNOWN。

结果分离：
- `LATEST_COMPLETE_SUPPORTED_BY_CURRENT_REVIEW`：合法闭市／下一bar形成中且没有漏掉任何完整bar，只有真实已批准源数据及独立当前审核都通过才可能 `actual_latest_market_verified=True`；这一标志不是正式策略、成本报价或A榜资格。
- `EXPECTED_PUBLICATION_DELAY`：经独立验证的已收盘未到期合法发布延迟，`latest_legal_available_verified=True` 仅在实际源及独立审核完整时成立，但 `actual_latest_market_verified=None`，不晋升正式当前市场。
- `MISSING_EXPECTED_COMPLETE_BAR` 或固定缺证状态：无最新正式资格，实际报告可继续B榜；没有合法源grant的现役资产继续UNKNOWN。非可执行provider composite MID不用于证明实际入场报价。

`verify_schedule_component()` 仅验证独立日历尾部契约，纯合成验证从不授予actual authority。当前工程没有新增真实授权、官方日历/修订回执或真实行情调用；不宣称任何新增实际freshness通过。测试 `python3.12 -B -m unittest tests.test_formal_current_freshness -v`。
