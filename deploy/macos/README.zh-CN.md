# MacBook混合雷达：个人分析软件操作手册

云端是唯一正常行情采集及生产写入端；MacBook保留本地备份和独立离线计算能力。程序运行不需要AI、Dot或ChatGPT。不执行交易订单，不公开私人行情。
现役和待审核候选必须分开：仅在独立监管及用户批准后升级精确提交，不覆盖已验证的私人状态。本仓库不含行情、报告、密钥或OAuth凭据。

## 已安装环境与本地独立备用日报

Apple Silicon ARM64、锁定Python 3.12.16及 `requirements.lock` 七项依赖。Mac默认私人目录为 `~/GDT-Radar/runtime`，位于Git工作树之外；现有已验收环境无需重装。使用真实已验收虚拟环境：

```bash
RUNTIME="$HOME/GDT-Radar/runtime"
PY="$RUNTIME/venv/bin/python"
"$PY" -V
"$PY" -m pip check
```

从用户批准的精确工程目录调用：

```bash
# 从既有已验收 LaunchAgent 读取真实备份目录，不改其配置。
# 不把虚拟环境所在 runtime 根目录当作生产备份 state。
STATE=$("$PY" -B -c 'from pathlib import Path; from deploy.macos.verify_private_core_offline import scope_from_plist; print(scope_from_plist(Path.home()/"Library/LaunchAgents/com.gdt.private-daily-backup.plist")[1])')
"$PY" -B deploy/macos/backup_report.py --state "$STATE" --day YYYY-MM-DD
```

日期为本地有效备份标记日，不一定是最后行情日。此入口在临时独立副本实际重算、对锁定版本及依赖进行校验，禁止联网，输出私人HTML路径和私有执行回执，不修改云端/本地原始备份，不复用旧日报候选当作新计算。数据-only备份也可单独计算。有效来源不足即显示覆盖缺口，正式净RR无证为UNKNOWN，报告明确为备份参考而非当期实时日报。正式A与B分列；实际正式当前库存、时效或交易资格缺证时，A保持UNKNOWN，B正常。真机正式独立计算仍须实际验收，Linux合成结果不替代真机。

默认基准12资产。扩展资产离线计算（可选）：依法核实实际权限后，将同一份审核过的私人登记包一次性保存于 `$STATE/rights/GDT-production-v1-expansion-policy.json`（目录0700，文件0600）。入口逐条验证本地授权、备份数据及原始SHA；权限无证/过期时继续基准12资产，标明扩展未运行，不从不明文件生成授权。Mac不联网采价，不需每天手动提供权益。

## 每日自动备份、同日较新代及异常处理

既有LaunchAgent每3600秒检查、登录时启动。Mac关机无须补做过往日期；打开后取最近有效代。每天常规检查并保留最近有效备份；如果当日较新生产代已出现，原良好备份保留、新代独立验证后更新本地标记。同一代不重复下载，不变的已校验文件本地复用。网络未知不等于云数据库损坏。检查方法（无需显示令牌）：

```bash
launchctl print "gui/$(id -u)/com.gdt.private-daily-backup"
tail -n 5 "$HOME/GDT-Radar/runtime/mac-backup.log"
```

`MAC_DAILY_BACKUP_OK` 表示已完成有效备份；`ALREADY_BACKED_UP_TODAY` 表示同一有效代已经备份；等待当前日报或网络异常时旧备份不会被覆盖。不要删除有效备份或在日志粘贴私人数据。

辅助恢复候选仍须用户批准启用。失败/超时且云端数据正常时，仅触发正常生产一次；明确丢失/损坏、原生GitHub任务闲置且本地备份有效才允许暂存恢复、云端回读后重算。有效较新云端数据优先；不可达不触发覆盖。原生GitHub CLI需已有授权且独立审查，未实际启用辅助恢复时可人工重启已授权正常生产，不新增采集者。首次切换辅助LaunchAgent只更新既有用户级配置，不重装Python，不修改现有Secrets。

## 安装与软件版本

新设备才需要 `bash deploy/macos/install.command`；现有Mac不重装。普通升级用经过审核的Git Bundle，在独立目录核验精确SHA及 `git fsck --strict`；旧版本保持。 `update.command` 仅核验bundle，不自动覆盖。 `backup.command` 和 `restore.command` 是独立本地SQLite备份工具，只向新的目标恢复，不覆盖已有文件。 `uninstall.command` 不自动删除私人库、有效备份或凭据。

旧的 `--current`、`--batch` 和 `--synthetic-demo` 为冻结研究入口，不代表普通个人生产，不用它们替代上述真实备份日报入口。合成演示永远不是行情。私人日常结果只在私人目录/专用私人Drive保存；公开Pages仅允许已经证实可公开的状态信息。

### 查看日报之后的新增采集与覆盖（只读）

在上文从已验收LaunchAgent取得的`$STATE`有效备份上查看最近合法续采阶段、供应商已观察额度、每资产/周期已保管的去重K线标签数量、失败及未运行原因：

```bash
"$HOME/GDT-Radar/runtime/venv/bin/python" -B deploy/macos/coverage_status.py \
  --state "$STATE" --day YYYY-MM-DD
```

不访问行情、Drive或凭据，不计算日报，不移动备份。当天日报的原始覆盖与后续新增的存量计数分列；阶段有效页行数和库内去重标签数不是同一个量，存量不等正式源准入或科学资格。历史旧备份无新阶段收据时显示无记录，不能解释为已知0次采集。50条近期阶段记录为展示窗口，库中旧记录仍保留。
