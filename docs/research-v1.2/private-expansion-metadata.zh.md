# 私人扩资产元数据候选（未部署、未真实调用）

G31–37仅元数据验证；原G18–29及G30/M5/六扩样锁定不变。此候选复用唯一正式云端runner、现有生产原生并发组、私人凭据及同一SQLite额度账本/production.lock。默认none，日常08:00/08:30原任务不受影响。只能手动选择批1（G31/32/33）、2（G34/35）、3（G36/37）；禁止与初始seed或恢复同时执行。必须先有健康已完成私人备份。

经精确候选审核部署后，唯一现有workflow可选metadata_batch（未执行）：
```bash
gh workflow run gdt-personal-daily.yml -R fuyu339/gdt-lobal-market-radar --ref main -f metadata_batch=1
```

第一批最多10次、后两批分别最多7次GET请求（一次usage+每资产精确symbol_search show_plan=true、earliest 1day、earliest 4h UTC）。共享现有实际Basic额度及滚动保守门禁；高等级/未知权限不能请求价格、不升级，未知结果不得重放该标的。元数据回执仅写入现有personal-quota.sqlite expansion_metadata表（含类型已核验的目录/最早标签、UTC/响应SHA），公开日志只显示整体状态。每次请求前记账，正常结束及已捕获失败均通过原备份链保存。若执行器突然中断或Drive保存未确认，不自行重新dispatch；先核对最新持久化额度/状态，再依用户批准的合法范围恢复，不能推断未确认的请求未发生。

现有私人日报和日期DB不重生成、不覆盖逻辑内容。恢复验证全部前一manifest报告字节后才消费额度，更新额度账本后同一生产锁下发布新备份代，原报告逻辑文件精确继承。已知新数据优先，代变化/坏备份/缺报告则停止。实际Drive与GitHub端到端仍待审核后真实验收。

即使全部BASIC_DIRECTORY与最早标签通过，也仅为目录/时间可用性证据，不代表价格合法权益。所有新标的价格状态NOT_RUN。实际核实后依用户批准范围另审精确、受限首读入口（每资产各一页D1/H4，真实权限和原始响应parity门禁），才允许加入日常生产。此版不扩大共享科学/采集ASSETS映射，不启用未核实新价格路由；因此不存在新标的正式或基础榜单提升。
