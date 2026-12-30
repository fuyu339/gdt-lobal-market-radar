# 同日旧版健康备份的可读日报兼容

ba0原日常程序在同一天仅保存完整私人V2分段报告及run-summary、原report receipt，
没有独立可直接阅读的文本，也未记录单独的analysis_cutoff_utc。新候选在同日发现已有
READY_WITH_REPORT时不重跑行情、策略或完整日报。仅在新的正常小摘要不存在时，
可一次性完整验证同Adelaide日期的原backup manifest、PRIVATE_REPORT_READY run-summary、
原V2 pin、全V2段及原report receipt、逻辑内容hash、候选及原榜单。
新代码不修改旧原report；只流式读取原JSON已有入榜候选（最多20条），不重新评分。
如果旧版仅记录原日报生成时间，摘要明确标记生成时点，未知分析时点不伪造。
直接可读文本醒目标记“当日旧版已备份日报，非新候选重算”。

完整旧V2独立验证后，通过既有专用私人store先保存≤128KiB内容寻址小摘要，
以及同日不可变补充receipt，绑定原主manifest、原run-summary及V2 pin、原V2 manifest、
原报告receipt和小摘要SHA256。仅此之后尝试独立私有text/plain每日日期文件。
若直读文件写入失败，同日重试只验证旧原manifest/小pin/小摘要并复用该字节，
不再次还原整份原V2，不改原健康manifest、DB、report或已有不同日期文件。
原源不可恢复、非健康、跨日、未证或已有不同直接文件时明示不可用。
Cloud stdout、Pages及公开发布保持原状；实际Drive未执行。
