# G31–G37 私人价格首次受限读取候选（真实授权未注册）

本候选不是准入。原共享科学 ASSETS、G30、M5 和六扩样不变；原12资产每日生产不变。metadata 的 BASIC_DIRECTORY、earliest 及 api_usage Basic 8/800 仅说明目录/时间/配额，不是实际账户价格权利。独立审查必须取得提供商实际账户对指定资产及 D1/H4 的合法私人/自动化行情权益、可留存范围与期限、同一账户身份绑定及独立审查凭证；现有证据不完整，不通过通用用户声明或账户存在替代。当前 REVIEWED_RIGHTS_SHA256 为空，真实首读在凭据、Drive及网络之前阻止。未来仅通过独立审核批准的私人信任配置注册受审核凭证的摘要（不将私人许可摘要写入公开Git）；原始权利证据只在合法私人保管环境，任何私有凭证、账户绑定或内容不得公开上传。账户凭据本身不应输出。

仅在同一云单写者及原生产互斥组内、现有健康报告备份且已获正式准入的情况下，才可使用 --manual --price-batch 1|2|3 --expansion-rights <合法私有凭据文件>。本版刻意不添加远程workflow输入，不允许自行派发。第一批最多6次OHLC+1次实时Basic usage，后两批各4次OHLC+1次usage；未准入资产跳过，每资产每周期仅一页，先验证metadata收据和有效期，再绑定实际账户密钥（私有HMAC，不输出），请求窗口不得早于供应商最先可用标签。失败/未知状态保留 attempted，跨日仍不重放。实际原始响应、规范化、哈希、时钟和私有权益摘要随已有库保存；不覆盖健康日报内容。若执行器突然中断或备份不确定，查最新实际账本，禁止盲重跑。

这不是扩大正式科学范围；首次价格证据合格后仍需独立检查原始响应和连续性、正式源承认、日常增量及报告接线才能加入正常扫描。当前生产价格、真实新增资产扫描、真实Drive均NOT_RUN。测试使用虚构grant和网络模拟，未注册任何正式权利、没有真实API或Drive调用。

## 日常生产候选接线（当前未部署）

专用私人Drive中唯一精确名称 `GDT-production-v1-expansion-policy.json` 是用户在独立审核实际供应商权益后才登记的操作配置，不属于公开Git或Secrets。只读接入既有私有folder/auth；软件不会生成、自动批准或修改登记。配置schema `GDT_PRIVATE_EXPANSION_REGISTRATION_V1`，含标准Base64的四个私有对象 grant_b64、provider_evidence_b64、retention_evidence_b64、review_evidence_b64。grant字段参见 `hybrid_personal_expansion_rights.validate_grant`；provider、retention必须是合法可保管实际凭证，review为独立审查明确 APPROVED_PRIVATE_PRICE_AND_RETENTION 的精确账户、范围、到期及证据摘要绑定，其schema参见 private_registration。摘要证明内容一致，不证明外部权利文件本身真实性；必须先由监管独立审核。在现有证据不足时不创建该配置。无需逐资产重复批准：同一已审核真实grant可一次覆盖七资产。

私有登记不存在、损坏、过期或权限不明时，旧12资产照常运行，新增标的NOT_RUN。首次有限页仍由同一既有workflow手动选择 price_batch=1/2/3，不能与metadata、恢复、initial seed混用；严格只在统一候选审核部署且真实私有配置登记后执行。保留健康日报，不重放已尝试首读；下一日只接入当前授权有效、已验证同账户、元数据及D1/H4两期现有真实capture原始响应与规范化逐行一致的资产。同一SQLite账本与已有native concurrency锁；旧12优先，新7最多14页，合计最多38页+usage，遵守共享额度及有限等待；不确定窗口重叠禁止重放。正常生产日报与回读报告显示已接入/NOT_RUN，证据及结果保持私人。历史授权换代需要明确复核旧capture在新许可下的合法留存，不自动提升旧记录。科学M5、六扩样与G30不受影响。真实运行、实际权利登记、Drive及部署仍NOT_RUN。

## 正常日报后的自动余额推进

正式日常入口自动执行：先原12及已合规接入资产的正常扫描、评分、中文日报和私人Drive备份；报告成功回读后才在同一每日/生产锁与免费额度账本内自动推进已登记资产的元数据及首次D1/H4。最多三个固定metadata批次及三个首次读取批次，全部阶段预算仍按原8/min、800/day及本地保守预留/有限等待，每阶段立即保存，报告内容及日状态不改。实际元数据高档、未知、额度不足或失败停止相应后续工作；没有注册不消耗额外额度。实际完成的捕获仅下一次正式日报纳入正常扫描，不重生成同日报。正常日报先完成且不增加逐批人工dispatch。无真实许可时仍NOT_RUN，不能把账号Basic或metadata验通过当成行情权利。G30、六扩样、M5及ETF冻结不变。后续资产须先从冻结目录确认身份、确证数据源/账户合法权限，再扩充固定批次与准入范围；当前其他冻结资产的实际数据源权益未证，不注册、不探价，不编造资产。生产ba0尚未替换、本轮真实API/Drive调用0。

### 元数据单独授权及合法登记最短操作

最新用户授权下，自动日报成功回读后，即使尚无行情价格注册，也可进行固定G31–37不含价格的元数据目录/最早标签验证；成功/已尝试记录不重放，同一免费额度。不含价格的元数据不等同账户权限，价格未登记保持NOT_RUN。全部metadata先完成，才考虑已独立审核且当前实际账户匹配的有限首次OHLC。其他资产无证权限不触碰。

实际合法权利文件齐全并经独立监管审核明确批准前，不创建价格登记。已审过的四个文件（grant、实际供应商权益凭证、实际留存许可凭证、独立审核决定）应放入私有0700目录，每文件0600。软件不生成审核决定，不以示例凭证或虚构证明批准价格权限。只需一次本地离线封装，不调用网络/Drive、不需要新Secret：
```bash
python -B -m src.collectors.hybrid_personal_expansion_rights \
  --grant "$HOME/GDT-Radar/private/rights/grant.json" \
  --provider-evidence "$HOME/GDT-Radar/private/rights/provider" \
  --retention-evidence "$HOME/GDT-Radar/private/rights/retention" \
  --review-evidence "$HOME/GDT-Radar/private/rights/review.json" \
  --output "$HOME/GDT-Radar/private/rights/GDT-production-v1-expansion-policy.json"
```
只有完全绑定才输出 PRIVATE_REGISTRATION_PACKAGE_READY_OFFLINE（不是生产授权或许可本身）；实际将该包安全存入既有专用私人Drive的唯一同名对象，须在真实独立审核及合法保管范围内由用户一次完成，绝不上传公开Git/Library。下一次已审核部署的正常云端程序自行读取登记并验证实际账户、Basic额度、元数据及首次capture；无需逐批人工dispatch。现真实权益凭证未知，不执行封装/上传。

### 固定69资产后续扩展与真实许可缺口

程序从 `config/production_instruments.json` 读取完整原注册表69项：37全球、24ETF、8备用；不自行增加研究标的。冻结规范第6.1及6.3规范化symbol交叉映射明确屏蔽科学第一阶段及六扩样共16项，G30无条件封存，ETF及备用未获授权不采。正常12资产保持优先；G31–37继续原已审批metadata/合法独立价格grant。G15 BTC/USDT、G16 ETH/USDT固定币对先做symbol_search，再由Twelve官方 /cryptocurrencies 明确exchange=Binance目录参考，同云唯一采集者及Basic额度、日报成功后才访问。两项目录证据不是实际账户价格许可。只有先前四件合法私有权益证据明确批准Binance现货、USDT、TWELVE_BINANCE_SPOT_UTC_V1、D1/H4和250根首次有限页，且账户绑定、Basic实际额度及精确reference验证后，才允许独立UTC页采集。通过原始响应身份、UTC、连续已完结标签及OHLC审核后保存到独立crypto_first_reads表，PRIVATE_CRYPTO_CAPTURE_PENDING_SOURCE_ADMISSION。尚未通过正式四周期/策略源接线，不能当作正式FX扫描或入榜；失败尝试不重放，不调用Binance外部接口。G01 DXY增加独立精确固定名称目录检索，只验证目录候选类型，源身份与实际许可仍未证，不读价格。官方Twelve WTI/USD为现货而非原目录NYMEX具体期货，不能替代G14；G02/G03收益率参考不当OHLC、G13/G14合约/源/实际权益未证保留NOT_RUN。公开Twelve历史QA的CORE及XAU均落冻结样本，不能用于此次扩大。ETF及8备用按原固定目录披露缺口，不自动替代主资产。

私人日报运行摘要 `catalog_coverage` 保存逐资产全部69项，区分科学冻结、G30封存、正常扫描输入范围（不是合格机会）、等待实际权益/捕获、仅目录候选、收益率参考不当OHLC、未证合约/源/ETF及备用；已持久化的metadata状态作为下一日报私人摘要附加观察。公开日志仍仅状态行，无价格、私有排名或其他数据。新增目录查询与已有G31–37一样记录保守账本及单次尝试，下一日报不重复；真实API、Drive及部署在本候选中均NOT_RUN。

### 日报后历史缺口补齐
仅在私人日报成功持久化后、且前段采集未阻断时，补齐当前已合法授权的D1/H4窗口中已成熟、从未请求过、位于最近已知行情之前的缺口。任何已发出或结果未知的范围（包括成功请求内供应商未返回的标签）不重放。日历仍使用原D1/H4及Sydney原始标签口径，不修改冻结最早日期或用FX逻辑替代crypto。不需额外采集者；直接使用已有Basic账户额度、保守预扣、缓存和SQLite备份。没有实际未尝试缺口时，不发起额度读取。原日报及归档字节保持不变。

### 已审核独立UTC现货源的私用计算与跨日增量
独立crypto读回必须当前合法私有登记、相同grant pin（或新审核明确指定prior_first_grant_sha256）、原始BLOB SHA256、规范化逐行完全一致和两期各250根连续已闭合UTC尾窗。使用真实独立Binance现货源ID；H4 UTC phase0，不套用FX Sydney phase3。在全部原候选证据及四模型门槛验证后仅保留现货long方向；短方向观测只用于诊断，不进入机会榜。未证成本/正式资格维持UNKNOWN，W1/MN从完整UTC D1组派生背景，预热不足不补分、不计未经证实的多周期贡献。
默认grant仍为首次250根有限读取。只有实际单一受审核授权明确 `incremental:true` 并具当前有效期，才在已存在首读前缀后合规请求新闭合UTC标签；新增不超过250根/页。旧首次grant复用必须新授权scope明确写入 `prior_first_grant_sha256` 且绑定实际保存的旧pin，不自动延长/更换已捕获旧增量授权。若当前经独立复核的续期明确允许保留既有增量，按下方续期操作登记原旧授权；不因续期重复采集。每页预扣、与有效旧尾相邻、原始/规范化验证、缺尾或未知阻断该周期，不重放，不越过缺口。已存在长期授权且前次已捕获资产，正常每日FX日采之后、核心计算前先增量刷新；首次仍日报后进行。实际账户权益/真实UTC行情及云端运行仍待正式验收。

### G02/G03 官方期限收益率（可选引用，非机会行情）
原冻结 `source_use_matrix.json` 已明确允许 Treasury 的 PRIVATE_DAILY_RADAR / REFERENCE_ONLY / ATTRIBUTED_REFERENCE_ONLY 自动来源，不允许伪造OHLC或参与正式评级。官方接口说明：https://home.treasury.gov/treasury-daily-interest-rate-xml-feed 。新候选在原12资产正规采集后、报告前可选择固定5秒单次官方月度参数查询（不占Twelve Data额度），NY日期之前原始官方参考，去重保存、未知请求同日不重放、修订不覆盖、错误不阻日报。私人中文报告标明2年/10年收益率、日期和U.S. Treasury归属，仅参考不作OHLC、评分、Attention、RR或榜单；G02/G03真实OHLC仍NOT_RUN。
生产候选默认不启用：只有用户集中审核批准后设置普通变量 `GDT_ENABLE_TREASURY_REFERENCE=true` 才使用 `--treasury-reference`，无需新Secret/账户，无额外费用；不是现役部署，本轮真实官方接口调用0。

### 合法续期时保留已证FX及UTC现货数据

合法权益到期后，正常源不得以旧授权新采集。当前独立审阅须明确重新授权保留历史；否则扩展资产停止使用，不影响原12资产正常日报。对原已证、仍合法保留的历史，当前 grant 可增加可选字典：

- retained_fx_grants：旧授权原件SHA256 → 该旧授权及当前授权都明确覆盖的 G31–G37 ID数组。
- retained_crypto_grants：旧授权原件SHA256 → 当前独立重新认可其既有增量的 G15/G16 ID数组。新旧必须均明示同一 Binance/USDT/UTC D1/H4 增量范围、同一账户，当前 scope 仍明确原首读不可变根 prior_first_grant_sha256。保留旧页不授权旧grant继续发请求。

当前独立 review 的对应字段须完全一致，且复核当前账户、当前实际提供商许可及留存许可的原始证据。仅能附真实旧授权原件，而不是复制其摘要或重新制造旧许可。旧原件逐一携带原生效时段，当前登记有效期仍需单独满足；程序按每页发生时所属原授权校验其真实原始响应与规范化内容，只有连续有效且未尝试的当前新尾才由新授权采集。旧grant内的更早引用不会递归自动生效。任何权限未知、损坏、原始首次根不一致、未闭合标签或旧尝试未知均保守阻断受影响范围，不重放。无真实账户/留存证据时，不生成或上传任何权益配置；此开发及模拟测试不授予真实许可。

用既有离线封装命令，随当前已独立审核的四个文件额外加入每份实际需保留的旧原件路径：`--prior-fx-grant <实际旧FX授权.json>` 或 `--prior-crypto-grant <实际旧UTC现货增量授权.json>`。可重复参数，混合时共用同一组 prior_grants_b64 原件。原登记格式无续期字段时兼容不变。程序不自动生成审阅决定、不联网、不上传、不覆盖同名输出文件。
