# 独立正式行情源当前完整性接线

已有私人current-inventory-trust.json每资产freshness file及sha独立登记仍沿用。
原正式源native calendar需要时可选同时注册calendar_file及calendar_sha256；
只允许现有私人calendar-*.json白名单，不扩大行情权限。
程序直接从已登记freshness原件取得当前asset、物理source snapshot、市场/分析clock，
读取原approved source.sqlite并调用原 verify_actual_current_freshness。
无需PA/G、正式A、报价、成本或Attention具备资格。四周期全部应有当前完整闭柱且本次所有资产
均实际验真才使overall actual_latest_market_verified=true。
合法最新可得但供应商发布延迟与市场最新实证分开；未登记、过期、缺证、来源不同仍未证。

若同一实际Attention运行已经产生完全同owner pin、物理source snapshot、DB、native calendar
及当前分析clock的原实际verifier receipt，可复用其内部typed对象以避免重复实际source检查；
不读取报告JSON来认定已验。

私人报告单独增加正式source覆盖、每资产状态/周期证据及安全计数；
B provider-tail仍是原D1/H4标签诊断，不因正式source存在而声称B使用的数据已验。
此指标不授予A或交易资格。无行情API、无Drive新增写入或公开行情。
实际源未在本专项提供，保守negative/source-only路径与聚合测试不构成真实市场验证。
验证：python -B -m unittest tests.test_current_source_report_freshness tests.test_optional_formal_lanes_isolation -v
