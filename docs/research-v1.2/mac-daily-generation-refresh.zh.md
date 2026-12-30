# Mac 每日备份：先开机、后云端生成日报

正式版 ba0e325 与当前候选的旧行为：当地午夜后 LaunchAgent 可以先下载上一交易日的最新有效备份，并把当天的 marker 标记完成；08:30 后的新日报不会再被取回。该问题不代表先前 12 月 30 日的实际备份失败。

修复候选只改变个人生产数据库 current-product.sqlite 的本地备份：
- 已校验的当前逻辑日 PRIVATE_REPORT_READY 则继续每天一次，后续不重复下载。
- 较旧日期或 PRIVATE_DATA_ONLY：保留有效本地备份，等待新的云端不可变 manifest。相同 manifest 返回 MAC_BACKUP_AWAITING_CURRENT_REPORT，零数据库重复下载。
- 云端新一代完整校验后才替换当地日 marker；保留旧 snapshot 和原 marker 历史。未知网络、较旧云端列表、完整性失败或中断不清除有效旧备份。
- Mac 辅助恢复仍单独验证真实云端数据库及 GitHub 状态；等待当前日报并非数据库损坏。

验证使用 LocalStore、SQLite 与固定逻辑日，未调用云端/API、未修改当前 LaunchAgent。正式版保持不变，后续统一候选审核后部署。复验：
```sh
python3.12 -B -m unittest tests.test_hybrid_personal_backup_daily_freshness tests.test_hybrid_simple_backup tests.test_hybrid_personal_recovery_entry tests.test_hybrid_simple_mac_recovery -v
```
