# 当前Attention及正式PA/G私有完成组件引用

现有 Attention `universe`、正式PA/G `universe`及各 `clocks[role].universe`
均向后兼容原完整Universe类型。可选精确引用 `GDT_V2_MATERIALIZATION_REFERENCE_V1`
字段：completion_file、instrument_id、execution_timeframe、logical_snapshot_id、
source_snapshot_id、market_as_of、decision_at、registry_known_at、registry_scope。
completion_file必须是现有私人manifest白名单内request-*.json，既有owner trust.json
须独立固定完成组件及原review。引用本身没有权限或独立证明。

Attention仍单独运行，无需报价、成本或交易路径；原 attention trust 的review字节及pin、
原实际来源/时钟/registry scope与完成组件必须相同。完成组件缺证时维持UNKNOWN。
正式请求顶层引用必须与本策略原signal（PA）或obstacle（G）引用完全相同；
历史prior/confirmation等每个引用均验证原scope、原实际source snapshot、各自真实时钟及原review。
源数据库及registry仍只读，原已通过完整Universe路径不变。实际批准资料和完整独立review
未取得前不可触发正式A资格。stage_store现有request-*.json及review-*.json白名单已支持，
不新增文件范围；仅Attention旧完整Universe包无需交易trust，新的完成引用须单独注册。
