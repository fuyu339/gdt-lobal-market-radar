#!/bin/bash
# Local operator bootstrap. No network market calls or public publication.
set -euo pipefail
umask 077
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
if [[ "$(uname -s)" = Darwin ]]; then
  DEFAULT_STATE="$HOME/GDT-Radar/runtime"
else
  DEFAULT_STATE="$HOME/Library/Application Support/GDT-Radar"
fi
STATE=${GDT_MAC_STATE:-"$DEFAULT_STATE"}
if [[ -n "${GDT_PYTHON:-}" ]]; then
  PY=$GDT_PYTHON
elif command -v python3.12 >/dev/null 2>&1; then
  PY=$(command -v python3.12)
elif [[ -x "$HOME/.local/bin/python3.12" ]]; then
  PY="$HOME/.local/bin/python3.12"
elif [[ -x "$HOME/.local/bin/uv" ]]; then
  PY=$("$HOME/.local/bin/uv" python find 3.12 2>/dev/null) || { echo '请先安装并核验 Python 3.12。' >&2; exit 3; }
else
  echo '请先安装并核验 Python 3.12。' >&2; exit 3
fi
usage(){ echo "$*" >&2; exit 3; }
ensure_state(){
  [[ "$STATE" = /* ]] || usage '私人目录必须为绝对路径。'
  [[ ! -L "$STATE" ]] || usage '禁止符号链接私人目录。'
  "$PY" "$ROOT/deploy/macos/private_state.py" init "$STATE" "$ROOT"
}
check_python(){ "$PY" -c 'import sys,platform; assert sys.version_info[:2]==(3,12), "Python 3.12 required"; assert platform.system()!="Darwin" or platform.machine()=="arm64", "Native ARM64 Python required"'; }
require_environment(){
  check_python; ensure_state
  [[ -x "$STATE/venv/bin/python" ]] || usage '缺少独立Python环境；先执行 install.command。'
  "$STATE/venv/bin/python" -c 'import sys; assert sys.version_info[:2]==(3,12)'
}
run_core(){ (cd "$ROOT" && PYTHONDONTWRITEBYTECODE=1 "$STATE/venv/bin/python" "$@"); }
run_shared(){
  local interp="$PY"
  if [[ -x "$STATE/venv/bin/python" ]]; then interp="$STATE/venv/bin/python"; fi
  "$interp" -c 'import sys; assert sys.version_info[:2]==(3,12)'
  (cd "$ROOT" && PYTHONDONTWRITEBYTECODE=1 "$interp" -m src.research_simplified.hybrid_run "$@")
}
state_core(){ "$PY" "$ROOT/deploy/macos/private_state.py" "$@"; }
cmd=${1:-}; shift || true
case "$cmd" in
install)
  [[ $# = 0 ]] || usage 'install.command 不接受参数。'
  check_python; ensure_state
  [[ ! -L "$STATE/venv" ]] || usage '虚拟环境不可为符号链接。'
  "$PY" -m venv "$STATE/venv"
  # No source builds on 8GB machines; package availability remains a gate.
  "$STATE/venv/bin/python" -m pip install --only-binary=:all: -r "$ROOT/requirements.lock"
  "$STATE/venv/bin/python" -m pip check
  "$STATE/venv/bin/python" -c 'import pandas,numpy,scipy,yaml; print("DEPENDENCIES_IMPORT_OK")'
  echo '安装依赖完成；公开代码候选版，无私人数据或历史收据。执行 status.command 或 scan.command --synthetic-demo。'
  ;;
status)
  check_python; ensure_state
  if [[ $# = 1 && "$1" = --archive ]]; then
    run_shared archive-status --runtime mac --index-root "$STATE/data"
    exit $?
  fi
  [[ $# = 0 ]] || usage 'status.command 或 status.command --archive'
  printf '工程根目录：%s\n私人状态目录：%s\n' "$ROOT" "$STATE"
  uname -s -m; "$PY" --version
  if git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then git -C "$ROOT" rev-parse HEAD; else echo '源码为解压包：非Git工作树'; fi
  if [[ -x "$STATE/venv/bin/python" ]]; then echo 'VENV_PRESENT'; else echo 'VENV_NOT_INSTALLED'; fi
  if [[ "$(uname -s)" = Darwin ]] && command -v security >/dev/null; then
    if security find-generic-password -s com.gdt.radar.twelvedata -a "$USER" >/dev/null 2>&1; then echo 'KEYCHAIN_ITEM_PRESENT_NOT_USED'; else echo 'KEYCHAIN_ITEM_NOT_FOUND'; fi
  else echo 'MAC_KEYCHAIN_NOT_VERIFIED'; fi
  run_shared status --runtime mac
  ;;
start|scan)
  if [[ "$cmd" == scan && "${1:-}" == --backup-report ]]; then
    [[ $# == 2 && "$2" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo 'Usage: scan.command --backup-report YYYY-MM-DD' >&2; exit 2; }
    interp="$PY"
    if [[ -x "$STATE/venv/bin/python" && ! -L "$STATE/venv" ]]; then interp="$STATE/venv/bin/python"; fi
    exec "$interp" -B "$ROOT/deploy/macos/backup_report.py" --state "$STATE" --day "$2"
  fi
  check_python; ensure_state
  case "${1:-}" in
  --batch)
    [[ $# -ge 2 && $# -le 5 ]] || usage '用法：scan.command --batch G18:D1 G19:H4（最多4个明确范围）'
    shift
    args=()
    for scope in "$@"; do args+=(--scope "$scope"); done
    RUN=$(mktemp -d "$STATE/reports/batch.XXXXXXXX")
    rmdir "$RUN"
    run_shared batch --runtime mac "${args[@]}" --output "$RUN" --index-root "$STATE/data"
    echo "私人限定范围批次报告：$RUN/report.zh.html"
    ;;
  --current)
    if [[ $# = 2 && "$2" = --scheduled ]]; then
      run_shared scheduled --runtime mac
    elif [[ $# = 4 && "$4" = --report ]]; then
      RUN=$(mktemp -d "$STATE/reports/current.XXXXXXXX")
      rmdir "$RUN"
      run_shared current --runtime mac --asset "$2" --period "$3" --output "$RUN" --index-root "$STATE/data"
      echo "私人限定范围报告：$RUN/report.zh.html（非完整市场榜）"
    elif [[ $# = 3 ]]; then
      run_shared current --runtime mac --asset "$2" --period "$3"
    else
      usage '用法：scan.command --current G18 D1（或G19/H4，可加 --report）；--current --scheduled仅核验日更阻断。'
    fi
    ;;
  --synthetic-demo)
    [[ $# = 1 ]] || usage 'scan.command --synthetic-demo 不接受其他参数。'
    require_environment
    RUN=$(mktemp -d "$STATE/runs/synthetic.XXXXXXXX")
    run_core -m src.research_simplified.hybrid_public_entry synthetic-demo > "$RUN/result.json"
    echo "合成工程演示，不是真实机会：$RUN/result.json"
    ;;
  *) usage 'BLOCKED_ACTUAL_GENERIC_RADAR_NOT_IMPLEMENTED：尚未验收可泛化真实采集→策略入口。不会读取密钥、重新使用旧历史行情或发布。可选 --current G18 D1（未注册会阻断）、--batch 或 --synthetic-demo。公开代码包不含私人收据。';;
  esac
  ;;
schedule)
  [[ $# = 1 ]] || usage '用法：schedule.command --prepare 或 --validate（仅私有禁用预览，绝不加载）。'
  check_python; ensure_state
  case "$1" in --prepare) action=prepare;; --validate) action=validate;; *) usage '仅允许 --prepare 或 --validate。';; esac
  real_python=$("$PY" -c 'import os,sys; print(os.path.realpath(sys.executable))')
  "$PY" "$ROOT/deploy/macos/launchd_preview.py" "$action" "$ROOT" "$STATE" "$real_python"
  ;;
backup)
  [[ $# = 1 ]] || usage '用法：backup.command <私人行情data目录内SQLite文件名>'
  check_python; ensure_state; state_core backup "$STATE" "$ROOT" "$1";;
restore)
  [[ $# = 2 ]] || usage '用法：restore.command <备份文件名> <新的SQLite目标文件名>（不覆盖）'
  check_python; ensure_state; state_core restore "$STATE" "$ROOT" "$1" "$2";;
update)
  [[ $# = 1 ]] || usage '用法：update.command <经用户审核的本地Git Bundle绝对路径>；只核验，不自动覆写版本。'
  [[ "$1" = /* && -f "$1" && ! -L "$1" ]] || usage '无效bundle路径。'
  git -C "$ROOT" bundle verify "$1"
  echo '已验证Bundle可读及所需历史；请在新目录独立clone验证指定版本后切换，不覆盖当前工程或私库。'
  ;;
uninstall)
  [[ $# = 0 ]] || usage 'uninstall.command 不接受参数。'
  check_python; ensure_state; state_core uninstall "$STATE" "$ROOT";;
*) usage 'UNKNOWN_OPERATOR';;
esac
