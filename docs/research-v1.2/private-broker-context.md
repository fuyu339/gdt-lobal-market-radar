# 私人日报可选经纪商参考参数
当前 Twelve Data 只提供复合 MID OHLC；不是券商可成交报价。旧正式 PA/G 适配器还要求独立核验的完整信号时点障碍档案、初始触发报价链、双边报价及有效费用时钟。仅用户手工配置不能补齐这些权威证据，不将任何情景结果升级为正式净 RR。

可选文件：与私人 current-product.sqlite 同目录的 broker-cost-reference.json，权限 0600，须经用户自行提供、保持私有。没有文件时默认未知，不阻断生产，不需要增加任何部署授权或改变既有生产版本。正常候选引擎只读；不联网，不自动拷贝/备份该文件。以下是字段模板（null 为未填写，不是可用参数；禁止自行猜测）。每项按该品种每单位头寸的价格单位填写，而非金额、百分比；六项都需要明确是否适用及来源证据，缺项不能默认零。instrument_id 为本系统品种身份（例如 EURJPY；不是 G18），direction long/short 分开。时间带时区。证据哈希为本人留存经纪商资料文件 SHA256；不是本系统认证签名。

    {"schema":"GDT_PRIVATE_OWNER_BROKER_REFERENCE_V1","entries":[{
     "instrument_id":null,"direction":null,"broker":null,"evidence_sha256":null,
     "quote_at":null,"quote_valid_through":null,"received_at":null,
     "cost_effective_at":null,"cost_valid_through":null,"bid":null,"ask":null,
     "components":{
      "spread":{"win":null,"loss":null,"applicability":"APPLICABLE","evidence":null},
      "commission":{"win":null,"loss":null,"applicability":null,"evidence":null},
      "slippage":{"win":null,"loss":null,"applicability":null,"evidence":null},
      "financing":{"win":null,"loss":null,"applicability":null,"evidence":null},
      "overnight":{"win":null,"loss":null,"applicability":null,"evidence":null},
      "tax":{"win":null,"loss":null,"applicability":null,"evidence":null}}
    }]}

NOT_APPLICABLE 必须由实际规则支持并明确两端费用为0。输入仅用于情景（RESEARCH_ESTIMATE），以方向较不利的参考/当前侧报价和完整非嵌入价差成本保守计算。动态投影未复核、较近障碍未知、无正向空间、过期或缺损输入均扣留，不作正式交易资格判断；净 RR 1.5 比较只属于情景。无需提供账户密码、令牌等。
