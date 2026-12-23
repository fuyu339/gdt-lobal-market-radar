"""Run unittest with explicit SQLite ownership/ResourceWarning checking.

Python 3.12 does not emit native Connection destructor ResourceWarning. This
audit also tracks native Connection subclasses and explicit close(), without
mocking SQL or committing/rolling back differently. Python 3.13 additionally
reports native destructor warnings through sys.unraisablehook under -W error.
No production DB or data is opened by this script itself.
"""
from __future__ import annotations
import argparse
import gc
import sqlite3
import sys
import traceback
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch


def audit(start_dir="tests",pattern="test*.py",verbosity=2):
    original=sqlite3.connect
    records=[]
    unraisable=[]
    old_hook=sys.unraisablehook
    root=Path.cwd().resolve()
    def audit_connect(*args,**kwargs):
        positional=list(args)
        base=positional[5] if len(positional)>5 else kwargs.get("factory",sqlite3.Connection)
        frame=traceback.extract_stack(limit=25)[:-1]
        # Store relevant project locations (not database values or paths).
        locations=[]
        for x in frame:
            try: rel=Path(x.filename).resolve().relative_to(root)
            except ValueError: continue
            if rel.parts and rel.parts[0] in {"src","scripts","tests"}:
                locations.append(f"{rel}:{x.lineno}:{x.name}")
        record={"closed":False,"locations":locations}
        class AuditConnection(base):
            def __init__(self,*inner,**inner_kw):
                super().__init__(*inner,**inner_kw)
                records.append(record)
            def close(self):
                result=super().close()
                record["closed"]=True
                return result
        if len(positional)>5:
            positional[5]=AuditConnection
        else:
            kwargs["factory"]=AuditConnection
        return original(*positional,**kwargs)
    def hook(info):
        unraisable.append((getattr(info.exc_type,"__name__",None),str(info.exc_value)))
        old_hook(info)
    gc.collect()
    sys.unraisablehook=hook
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error",ResourceWarning)
            with patch.object(sqlite3,"connect",audit_connect):
                suite=unittest.defaultTestLoader.discover(start_dir,pattern=pattern)
                result=unittest.TextTestRunner(verbosity=verbosity).run(suite)
                del suite
                gc.collect()
    finally:
        sys.unraisablehook=old_hook
    leaked=[r for r in records if not r["closed"]]
    print(f"SQLITE_CONNECTIONS_OPENED={len(records)}")
    print(f"SQLITE_CONNECTIONS_EXPLICITLY_CLOSED={len(records)-len(leaked)}")
    print(f"SQLITE_CONNECTIONS_NOT_EXPLICITLY_CLOSED={len(leaked)}")
    for r in leaked:print("UNCLOSED_SQLITE_ALLOCATION: "+" <- ".join(reversed(r["locations"])))
    print(f"UNRAISABLE_EXCEPTIONS={len(unraisable)}")
    for typ,msg in unraisable:print(f"UNRAISABLE: {typ}: {msg}")
    print(f"UNITTEST_SUCCESS={result.wasSuccessful()}")
    return 0 if result.wasSuccessful() and not leaked and not unraisable else 1


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start-dir",default="tests")
    p.add_argument("--pattern",default="test*.py")
    p.add_argument("--verbosity",type=int,default=2)
    a=p.parse_args()
    raise SystemExit(audit(a.start_dir,a.pattern,a.verbosity))
