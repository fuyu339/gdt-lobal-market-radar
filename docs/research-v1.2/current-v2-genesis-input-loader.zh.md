# 可选实际完整市场起点的私人生产入口

现有 current-inventory-trust.json 每资产合法 freshness pin 不变，可选：
genesis = {
  file: "review-genesis-<asset>.json",
  sha256: "<独立正式原市场起点review>",
  logical_snapshot_id: "<原事件逻辑snapshot>",
  registry_scope: "<原实际registry scope>",
  catalog_file: "review-genesis-catalog-<asset>.json",  # 可省略这两项
  catalog_sha256: "<独立已登记索引hash>"
}

必须由使用者合法保管及独立审核原实际官方首个可交易时间及之前市场不存在证据。
不从现有缓存第一根推定起点。原 verify_actual_official_genesis 仅支持已有 canonical
Binance Spot UTC source，实际source授权/完整首桶到当前/四周期warmup不齐备即UNKNOWN。
注册于当前 analysis_at 的原review才触发该入口；旧review不触发历史扫描，保留原滚动方案。
当前真实没有PA/G交易包仍可由官方原批准原始source及当前独立freshness确定资产/当前数据范围。
无需为每根时钟编造交易报价。所有时钟必须覆盖原first_qualified_prior_index开始到当前，
不得只取最近32根。可来自独立已注册原PreparedRequest中的exact clock，
或可选catalog索引（schema GDT_V2_OFFICIAL_GENESIS_CATALOG_INDEX_V1, references数组），
每项为既有 V2 materialization ref 并经过原已批准source/registry/独立review回读。
索引不提供权威。任何缺根、冲突、未来时钟或错误source scope均阻断，
在昂贵历史材料化前先检查全部required clock keys。
现有 stage_store review-*.json/request-*.json 白名单即可，未扩大公开或私人权限。

完整实际输入到达后交给原V2GenesisAssetInputs和固定 V2GenesisSlotInputSource。
原实际 evaluator 内部一次严格枚举完整要求及actual slot inputs，重新执行所有原冻结生命周期/评分；
不从先前报告自证，也不创建假的V1 replay proof。实际结果必须独立完成，后续由同一生产A消费者和状态层处理。
当前没有此类实际完整官方源及独立证据，未触发真实历史扫描、采集或交易，仍UNKNOWN。

必要测试：python -B -m unittest tests.test_current_genesis_input_loader -v
