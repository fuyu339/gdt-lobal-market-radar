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

## 正式日常程序与Mac独立计算实际接线

正常生产入口在原私人报告生成前调用 `hybrid_personal_formal_v2.evaluate`；同一入口以 `PreparedRequest.dispatch()` 执行冻结的PA/G适配器。真实RR路径需要全套实际源、时钟、28项方法/7类作用角色与完整障碍、真实报价/成本证据；实际传输不接受合成报文。对缺失、损坏、未登记、过期、不支持的源或单个请求拒绝保留UNKNOWN；不会阻止原B基础候选或正常日报。实际路径结果（若有）在私人日报单独列明原事件身份、可知决策时间、参考入场/保护/首障碍/目标及正式净RR；原冻结RR≥1.5是RR门禁，不等于全部正式交易资格、完整A榜、真实成交或全市场最新。实际未完成全市场资格时A榜明确不完整，不用B候选补齐，不更改原候选评分。

云端通过现有同一个GDT专用私人Drive，只读取固定 `GDT-production-v1-formal-v2-input-manifest.json` 和单独独立登记 `GDT-production-v1-formal-v2-review-pins.json`。前者schema `GDT_PRIVATE_FORMAL_V2_INPUT_MANIFEST_V1`，字段 `files` 为允许文件名→{bytes,sha256,segments:[[SHA256,length],...]}。必含 source.sqlite、registry.sqlite、request.json 或 request-*.json（可多个），以及实际需要的 review-*.json、calendar-*.json。每物理块沿用既有最多8MiB私有内容寻址块；完整独立回读到临时私有目录、校验长度及SHA。独立登记的trust JSON必须通过另一个对象单独提供，不能由请求清单或报文自动生成。已有私有证据分块/manifest和review pin文件要在合法数据留存、独立审核及实际批准后由同一已有专用私人存储提供；只有真实证据齐备才登记，不在公开Git/Library传输这些材料，不需要新增Secret、外部AI或第二行情采集者。正常日常程序没有该可选输入时直接UNKNOWN，无额外行情API。输入更新由独立审阅的最新实际登记决定，不将旧证据自动续权或覆盖既有可信证据；若现存固定同名对象内容不同，应由所有者经独立审核安全更换，不以程序隐式覆盖。

Mac独立备用可将同一真实经审核的完整证据放入既有私人运行目录 `~/GDT-Radar/runtime/formal-v2`；本地读回不联网，不改原备份。另提供独立实际计算命令（仅当实际合法证据已存在）：

```bash
"$HOME/GDT-Radar/runtime/venv/bin/python" -B -m src.research_simplified.hybrid_personal_formal_v2 \
  --evidence-dir "$HOME/GDT-Radar/runtime/formal-v2" \
  --asset G15 \
  --output "$HOME/GDT-Radar/runtime/formal-v2/new-formal-result.json"
```

G15仅为当前有实现的源日历范围的资产ID示例，账户实际权益和实际源仍未获全部证明；不得将示例执行为新增生产授权。输出必须是尚不存在的私人0600文件；CLI没有已证真实RR时返回3并保存UNKNOWN，仅打印状态，不打印私人证据。日常入口对缺证返回UNKNOWN但正常生成B日报。

**当前真实能力与边界：** 共享V2 PA/G实际适配、28项方法严格校验、独立原始/批准源读回、分离的历史/当前源快照、实际注册表和独立review pin、逐路径净RR证据以及实际输出/日报接线均已实现。Canonical Binance UTC现货验证路径不变；当前另实现V2专用明确原生FX日历审核输入（详见[原生日历契约](../formal_v2_native_fx_calendar.md)），必须合法正式源grant和canonical实际source/asset/config登记，并单独明确真实交易时段、H4非交易闭市区间及四周期完整嵌套、源真实发布/修订时钟，再按原始/批准数据库逐项回读。不能借用Crypto24/7日历或把私用Basic误作正式源授权。当前正式源config没有Twelve Data正式FX准入，真实完整授权、审核日历、源、事件档案及报价成本依然缺失。现役12 FX使用Composite MID普通私人B路径，无真实实际正式正例。现在软件接口不再因FX非UTC类别本身永久拒绝合法完整证据；但仍须实际权限证据、独立审核及明确实际source canonical配置，不自造权限或日历。

### 原正式全门槛决策的同路径接线

每条返回真实RR证据的路径还使用原 `decisions.assess_plan` 按同一内核生成plan及已核验asset执行完整原正式门禁（原12 common事实、独立策略、特殊资产风险、原评分证据/70分资格、因果/路径与RR同一回执）。输出单独 `original_decision`，真实 eligibility 和 score 只有在严格实际源/相同事件/完整RR回执验证后才可能有值；合成字段独立且所有实际资格仍None。正式RR>=1.5单独通过不能直接判正式资格，甚至同一合成G1 RR通过也可能仍缺其他门禁。全市场A榜仍按独立全覆盖证据不足时PARTIAL/NOT_RUN，不从部分路径证明虚构全榜或成交。
