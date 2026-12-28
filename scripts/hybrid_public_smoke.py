"""Code-only independent runtime import smoke, no owned prices or deployment.

Invoke under Python 3.12 in a clean public checkout with the exact locked
dependencies. No network, subprocesses or SQLite connections after startup.
The smoke verifies import paths and frozen candidate definitions only.
"""
from pathlib import Path
from hashlib import sha256
import importlib
import importlib.metadata
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

# Explicit closure for deferred imports used only during actual fusion or
# conditional density traversal, so import smoke fails before full CI if a
# projection omits any of these reviewed dependencies.
MODULES = (
    "src.production.structure.reaction_ledger_transport",
    "src.production.structure.density_auxiliary_role",
    "src.research_simplified.hybrid_density_roles",
    "src.production.structure.fusion_audit",
    "src.production.structure.full_fusion_audit",
    "src.production.structure.decision_impact",
    "src.collectors.hybrid_twelve_owner",
    "src.research_simplified.hybrid_current_kernel",
    "src.research_simplified.hybrid_g3456_kernel",
    "src.research_simplified.hybrid_math",
    "src.research_simplified.hybrid_nonhorizontal_roles",
    "src.research_simplified.hybrid_fibonacci_context",
    "src.research_simplified.hybrid_seven_obstacle_inventory",
    "src.research_simplified.hybrid_higher_obstacles",
    "src.research_simplified.hybrid_phase_paired_report",
    "src.research_simplified.hybrid_phase_archive",
    "src.research_simplified.hybrid_phase_daily_aggregate",
    "src.research_simplified.hybrid_stage_score_v12",
    "src.research_simplified.hybrid_schedule_audit",
    "src.research_simplified.hybrid_run",
)


def main():
    if sys.version_info[:2] != (3,12):
        raise RuntimeError("PUBLIC_SMOKE_PYTHON_3_12_REQUIRED")
    expected={}
    for line in (ROOT/"requirements.lock").read_text().splitlines():
        if line and not line.startswith("#"):
            name,version=line.split("==")
            expected[name]=version
    actual={k:importlib.metadata.version(k)for k in expected}
    if actual != expected:raise RuntimeError("PUBLIC_SMOKE_DEPENDENCY_LOCK")
    denied=0
    def no_io(event,args):
        nonlocal denied
        if (event.startswith("socket.") or event in {
            "urllib.Request","sqlite3.connect","sqlite3.connect/handle",
            "subprocess.Popen","os.system","os.exec","os.posix_spawn"
        }):
            denied+=1
            raise RuntimeError("PUBLIC_SMOKE_NETWORK_DB_SUBPROCESS_DENIED")
    sys.addaudithook(no_io)
    mods={}
    for name in MODULES:
        module=importlib.import_module(name)
        if not Path(module.__file__).resolve().is_relative_to(ROOT/"src"):
            raise RuntimeError("PUBLIC_SMOKE_EXTERNAL_CODE_PATH")
        mods[name]=module
    density=mods["src.production.structure.density_auxiliary_role"]
    if (not density.DEFINITION.resolve().is_relative_to(ROOT / "docs")
            or sha256(density.DEFINITION.read_bytes()).hexdigest()!=density.DEFINITION_SHA256):
        raise RuntimeError("PUBLIC_SMOKE_DENSITY_DEFINITION_PIN")
    mods["src.research_simplified.hybrid_math"].validate_definition()
    v12=mods["src.research_simplified.hybrid_stage_score_v12"]
    definition=v12.verify_definition()
    owner=mods["src.collectors.hybrid_twelve_owner"]
    if owner._RUNTIME_FACTORIES or definition["M5"]!="LOCKED" or denied:
        raise RuntimeError("PUBLIC_SMOKE_LIVE_OWNER_OR_IO")
    print(json.dumps({"schema":"GDT_PUBLIC_INDEPENDENT_IMPORT_SMOKE_V1",
        "status":"CODE_ONLY_IMPORT_AND_FROZEN_LOCK_PASS",
        "runtime":f"Python {sys.version_info.major}.{sys.version_info.minor}",
        "dependencies_verified":len(actual),"same_core_modules_imported":len(mods),
        "unexpected_io_attempts":denied,"current_source_runtime":"NOT_REGISTERED",
        "actual_market_run":"NOT_RUN","actual_daily_publication":"NOT_RUN",
        "M5":"LOCKED"},allow_nan=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
