# Mac已有生产备份独立核算（另行实机验收）
只读验证现有ba0e325生产备份后，直接运行12资产核心（不重装、不调用API/Drive、不修改备份、不启动服务）。使用已安装LaunchAgent精确读取仓库/私人备份位置；要求Mac ARM64 Python3.12.16、已验收ba0e325干净代码及指定日期已有备份。输出只保留于私人状态目录，终端只呈现脱敏计数/状态；旧日报与新计算候选数、榜单计数对照，差异退出3待独立复核。该工具合成源校验测试通过，Mac真机独立核心计算尚未运行。

在监管审核候选源码后，将部署候选中的单文件提取到私人工作目录，不修改现有生产代码：
```
# 在已恢复审核候选仓中提取单文件；Mac现役仓不执行checkout
git show HEAD:deploy/macos/verify_private_core_offline.py > "$HOME/GDT-Radar/runtime/verify_private_core_offline.py"
chmod 600 "$HOME/GDT-Radar/runtime/verify_private_core_offline.py"
"$HOME/GDT-Radar/runtime/venv/bin/python" -B "$HOME/GDT-Radar/runtime/verify_private_core_offline.py" --day 2026-12-30
```
若现有LaunchAgent路径/名称不同，请监管以实际已安装plist位置传入 --plist；不输出plist中的其他参数，不重新配置。预计完整12资产耗时数分钟到十余分钟，以实测为准。此检查不要求Mac保持在线并不阻断云端明早任务。
