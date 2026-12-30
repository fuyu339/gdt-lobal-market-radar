# 私人Drive可直接阅读的中文日报

原GDT专用私人Drive生产备份保存的是内容寻址二进制块、V2分段档及manifest；
此前没有可直接阅读的独立中文日报文件，必须还原完整V2。
本候选同时保留完整原私人报告/独立receipt/V2分段，不改变评分、算法、榜单、数据权限。
共享日常core从同一份已经计算并排序的报告生成一个≤128KiB紧凑UTF-8文本：
全球与ETF分别A/B/Attention TOP10、当前资产覆盖、缺证及条件布局/正式资格明确分开。
只摘录已选行及原证据绑定的参考路径，不重跑策略、不选择其余候选、不凑榜。

云端每日在完整原报告与数据备份实际commit/readback之后，
使用同一个既有GDT个人专用Drive及drive.file授权范围上传独立text/plain文件：
`GDT-production-v1-daily-view-YYYY-MM-DD.zh.txt`
日期采用Adelaide。实际启用后用户只需在之前授权的专用私人Drive目录登录查找当天文件，
直接预览或下载；Mac关机、AI不在线也不需要还原V2包才能阅读概要。
没有新账户、密码认证、Pages发布、公开日志或外部分享。Drive目录继续保持私有，
文本可能包含私人参考价格，不应公开分享。

直接文件字节必须与该日完整备份manifest中的小型摘要完全相同；同日重试只取原小块，
检查原SHA并重新独立回读，不重跑市场或日报、不覆盖不同的当天文件。
原报告成功而直接可读文件暂时失败时，原备份继续有效；返回独立状态
PRIVATE_DAILY_VIEW_UNAVAILABLE_BACKUP_PRESERVED；同日合法重运行可补取已有摘要。
旧备份不包含摘要时不冒充新文件，状态NOT_AVAILABLE_IN_COMMITTED_BACKUP。
真实Drive未在该专项执行。合成专用LocalStore测试文件明确标记非实际，不得发布为生产日报。

验证：python -B -m unittest tests.test_hybrid_private_daily_view tests.test_hybrid_personal_daily.PersonalDaily.test_init_requires_consent_and_success_hydrates_skip -v

日报归属日取每日生产事务的 Adelaide 日期，不使用计算结束时刻替换归属日；
实际分析时点仍单独列明，跨午夜延迟亦不伪装为实时。Mac本地备份重算的文本使用明确
“Mac本地备份参考日报（非云端实时日报）”标识，不能作为云端正式日期文件上传。
覆盖数取同一已生成报告中具有真实采集时钟、合法来源及源帧摘要的D1/H4范围，
同时列69资产目标、已读资产、两周期齐及未覆盖数量；参考收益率、目录标签、未运行占位
均不算OHLC覆盖，更不等于独立正式源最新验证。

B榜每条保留原选中候选的可靠评分分组依据、实际来源/截止/采集时间、未证条件，
及原同事件sealed conditional plan验证通过的触发、失效、参考布局和局部参考RR。
七类参考路径或早期G1/G2局部情景必须继续标注非实际止损、非正式有效目标、非成交；
正式净RR缺证保持UNKNOWN，不补分、不重新计算、不选择新排名。
