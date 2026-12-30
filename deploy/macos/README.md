
### 无网络备用日报
使用已经验证的现有本地备份，不启动云端采集，也不覆盖普通日报：
```bash
GDT_MAC_STATE="$HOME/GDT-Radar/runtime" bash deploy/macos/scan.command --backup-report YYYY-MM-DD
```
实际执行使用锁定 Python 3.12.16 和七项依赖；可读取健康数据-only备份，
局部不可用的资产/周期明确标记覆盖缺口。独立副本中真实重算，不修改原备份。
本地报告依据备份行情截止时间，不是当前08:30正式日报；未证正式净RR保持UNKNOWN，
扩展未有本地合法授权不扫描，不调用行情API、Drive或AI。
