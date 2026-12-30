# 正式V2私人证据运输接口（实际授权与真实行情证据仍须独立取得）

入口：`src.production.integration.formal_v2_transport.load_actual_evidence`。仅允许当前个人正式生产在独立确认的私人目录运行，不调用网络、行情API、交易或发布。目录绝对路径、0700、非Git、无链接，内部文件0600普通单链接、当前用户所有；source/registry SQLite 已完整checkpoint且无 WAL/SHM/journal。固定名 `source.sqlite`（现有冻结正式生产数据仓）、`registry.sqlite`（独立登记）以及 `request.json`（允许每个独立注册的安全文件名）和各角色review JSON。`trust.json` 或独立调用参数 trust_bytes 必须由可信独立监管渠道提供，并与请求运输来源分离；不得由请求生成、自签、从请求包的manifest提升。该接口仅核对运行方独立配置的字节级SHA，不替代独立许可或事实检验；源与时钟在正式适配器再次读取独立证明。

```text
trust.json: {schema:"GDT_PRIVATE_FORMAL_V2_TRUST_V1", requests:{
  "request.json": {packet_sha256:"<实际原字节SHA256>",reviews:{prior:"<独立review原字节SHA256>",signal:"<独立review原字节SHA256>"}}
}}
```

G请求 reviews 为 zone、obstacle、confirmation 三角色。每个SHA独立登记，不由候选自身声称。实际请求顶层精确键：
- schema=`GDT_PRIVATE_FORMAL_V2_REQUEST_V1`；lane=`ACTUAL_REVIEW_ONLY`；strategy=`PA`/`G`；universe=正式V2 Universe 数据类 asdict 结构；clocks；registry_scope；current_source_snapshot_id；market_as_of（当前完成K线时钟）；analysis_at（真实分析决策时钟）。
- clocks 包含PA prior、signal 或G zone、obstacle、confirmation。每个 `{universe, review_file, decision_at, source_snapshot_id}`，review文件名仅本目录合法JSON basename；独立登记的 review SHA 在 trust 中，而不是 sample packet。source_snapshot_id 为精确历史因果源快照；不得使用今日源假装历史时钟。Clock review 数据内容须遵守 `formal_v2_clock` 原生审核契约。独立实际 registry 读回、7类角色及四周期重建必须通过。
- PA 独有字段：signal_idx、direction、context、historical、as_of、quote_archive、timed_cost。context采用PAContext asdict，path_references各值EntryEvidence、quote为QuoteEvidence、cost_basis为CostBasis（components各项CostComponent）。historical采用HistoricalPAEvidence asdict，**省略 prior_clock/signal_clock**（由独立时钟注入）。真正历史 h.evidence_reference 必须符合内核独立审核两时钟组合 SHA。
- G 独有字段：g_request，GAdapterInput asdict，但**省略**frame.bars、zone.clock、obstacles.clock、quote.confirmation_clock、approved_structure_frames、synthetic_fixture、synthetic_scoped_receipt（由运行入口注入）；zone.zone 为 FrozenZone，obstacles.obstacles 为 Obstacle 列表，quote.quote 为G QuoteEvidence，quote 内 quote_archive、timed_cost 为独立可证明的真实记录；common为CommonEvidence。G原生archive proof、causal role index、archived_at、provenance和时钟需与V2独立快照实际匹配，不能由当前角色或报价倒填。
- quote_archive 使用 QuoteArchiveInput 各字段，只有 quotes 换成有序 `[ {at:ISO带时区,bid:正数,ask:正数}, ...]`，无OHLC，无任意DataFrame反序列化；原始报价来源、prefix hash、freshness、完整性须真实证据。timed_cost 为 TimedCostInput，basis 为 CostBasis、components 各项 CostComponent。当前、参考、确认、成本有效及知晓时钟由严格原生适配器核验。ACTUAL 不接收合成证据 lane。
- Universe 中所有数组自动恢复相应固定tuple、DynamicProjection、RoleConversionEvidence、ImpulseOriginEvidence、Fusion 等类型；仅允许固定字段映射，不使用 pickle/任意动态import/可执行对象。No JSON OHLC `frame.bars`，也不允许输入自构造 `approved_structure_frames`。当前正式数据使用独立 `_approved_current_source` 权利、快照、原始及批准数据库连接和精确UTC source nesting读回，历史各时钟由formal kernel独立读回。

```python
from pathlib import Path
from src.production.integration.formal_v2_transport import load_actual_evidence
# 必须由独立监管配置 trust_bytes 和 owner-private 目录，不能来自待核验请求。
with load_actual_evidence(Path('/absolute/private-evidence-dir'), 'request.json',
                          trust_bytes=independently_registered_trust_bytes,
                          analysis_at=actual_runtime_clock, assets=eligible_ids) as prepared:
    result = prepared.dispatch()
```

绝不在公共日志输出请求字段、文件名称、路径、任何价格、私人审核hash。未知/缺字段/坏hash/未获权利保持UNKNOWN，且不阻隔个人日报；不能将合成测试当作真实策略资格。当前真实 ACTUAL 源grant、正式quote/cost和独立审核文件仍需外部实际证据，上述接口不制造任何。测试：`PYTHONPATH=.:tests python -B -m unittest tests.test_formal_v2_transport -v`（合成PA/G实际内核执行，且真实RR字段仍None；实际lane/不受信任请求、任意caller OHLC及格式拒绝）。
