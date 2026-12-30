# 正式 V2 当前事件库存跨日状态 (不是V1历史回放)

仅 `evaluate_and_checkpoint_v2(path,frames,asset,**actual_evaluator_args)` 可执行真实分支。使用固定原始证据 typed evaluator 独立重算完整 genesis/source/clock/slot、当前原规则决策，随后同一进程严格核对 typed proof、canonical roster、原 assessment、完整 slot 状态与证据 pin。无外部结果JSON输入。复用每日运行数据库 `daily-runs.sqlite`，新 V2 两表与既有 V1 表隔离，无新增存储服务；原 SQLite 事务及私人备份兼容。当前候选保存真实 typed zone、障碍、原 clock 审核 SHA 引用；所有终结、待定、当前、无出生的 canonical slots 保留完整语义键、原始证据 ID、版本与时间，不伪造缺失的历史转移日志。物理源快照变化不等于原旧语义证据改变。

跨日需实际重算全原始历史。以语义键（策略/周期/原signal/prior/rule/direction/zone/version）核对旧完整库存，旧slot遗漏、原审阅/zone proof/canonical event ID改变、时间倒退、终态复活均拒绝推进头；失败/partial保留旧头。读取 `load_v2_seed_reference` 永远 current_verified=False、historical_transition_log_verified=False；仅作再审核/独立重算参考。当前所有历史原source、独立审阅仍未真实取得，不宣称正式A或真实跨日通过。

锁定Python3.12.16验收：`PYTHONPATH=tests python -B -m unittest tests.test_formal_v2_inventory_state -v`。两项完整合成保存/同日幂等/失败保头、跨快照旧事件状态测试5.931s通过；新增非空原几何及缺独立时钟拒绝测试5.683s通过。最后一个测试首次因旧fixture绝对import需PYTHONPATH=tests而报错，保留日志，未修改原fixture。真实API/Drive=0，M5锁定。
