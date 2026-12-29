"""Configuration freezing for the chronological held-out interval."""
from pathlib import Path
import hashlib
import json

def configuration_hash(root, config):
    """Hash relevant code and configs (not data/results/credentials)."""
    root=Path(root)
    h=hashlib.sha256()
    h.update(json.dumps(config,sort_keys=True,ensure_ascii=False).encode())
    paths=[p for directory in ("src/indicators","src/structure","src/patterns","src/strategies",
                               "src/execution","src/backtest","src/statistics","src/experiments","config")
           for p in (root/directory).rglob("*") if p.is_file() and p.suffix in (".py",".json")]
    for file in sorted(paths):
        h.update(str(file.relative_to(root)).encode());h.update(file.read_bytes())
    return h.hexdigest()

def freeze_oos(record_path, *, config_hash, snapshot_identity, acknowledgment):
    """Refuse opening the held-out segment with changed config or data.
    Must be called before any OOS signal scan, not after observing outcomes.
    """
    if acknowledgment!=config_hash:
        raise ValueError("OOS acknowledgment must equal exact pre-frozen configuration hash")
    path=Path(record_path)
    record={"config_hash":config_hash,"snapshot_identity":snapshot_identity,
            "status":"FROZEN_BEFORE_OOS_SCAN"}
    if path.exists():
        existing=json.loads(path.read_text(encoding="utf-8"))
        if existing!=record:
            raise ValueError("OOS previously opened under other configuration/snapshot: validation pollution")
        return record
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8") as stream:
        json.dump(record,stream,indent=2,sort_keys=True)
    return record
