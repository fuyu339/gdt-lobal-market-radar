"""Manual metadata-only transfer preparation, NOT an automatic upload tool.

Default action prints a blank review template. A real local export requires
the user's direct Windows console, the stopped collector's private root and
a separately reviewed limited handoff. No raw quotes, data digests or keys
are exported. A received metadata file proves neither prices nor rights.
"""
from __future__ import annotations
import argparse,json,re,sys
from pathlib import Path
from datetime import datetime,timezone
from src.collectors import windows_twelve_data_local as local
from src.collectors.twelve_private_routing import TwelvePrivateEvidence
from src.collectors.twelve_private_qa_receipt import (MAX_METADATA_BYTES,ReviewedMetadataHandoff,
    extract_windows_metadata,validate_metadata)

FLAGS=("user_authorized","account_active","exact_dataset_rights","ai_service_no_training",
       "secure_credential","delete_control_verified","aggregate_retention_authorized",
       "same_owner_private_recipient","receipt_scope_reviewed","local_user_explicit_export",
       "provider_aggregate_retention_reviewed")
HASHES=("official_dataset_permission_sha256","private_deletion_control_sha256","owner_only_handoff_review_sha256")
def template():
    return {"schema":"GDT_TWELVE_METADATA_HANDOFF_REVIEW_1",
            "reviewed_at_utc":"", "verified_until_utc":"",
            **{f:False for f in FLAGS},**{h:"" for h in HASHES}}
def reviewed(obj):
    if type(obj) is not dict or set(obj)!=set(template()) or obj["schema"]!=template()["schema"]:
        raise ValueError("HANDOFF_REVIEW_SCHEMA_INVALID")
    if not all(obj[f] is True for f in FLAGS) or not all(type(obj[h]) is str and re.fullmatch("[0-9a-f]{64}",obj[h]) for h in HASHES):
        raise PermissionError("HANDOFF_REVIEW_INCOMPLETE")
    try:
        a=datetime.fromisoformat(obj["reviewed_at_utc"]);b=datetime.fromisoformat(obj["verified_until_utc"])
        if a.utcoffset()!=timezone.utc.utcoffset(None) or b.utcoffset()!=timezone.utc.utcoffset(None) or not a<=datetime.now(timezone.utc)<=b:
            raise ValueError
    except (ValueError,TypeError):raise PermissionError("HANDOFF_REVIEW_NOT_CURRENT") from None
    ev=TwelvePrivateEvidence(**{f:obj[f] for f in FLAGS[:7]})
    return ReviewedMetadataHandoff(ev,**{f:obj[f] for f in FLAGS[7:]})
def read_bounded(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_METADATA_BYTES:
        raise ValueError("HANDOFF_FILE_INVALID")
    with path.open("rb") as f:
        data=f.read(MAX_METADATA_BYTES+1)
    if len(data)>MAX_METADATA_BYTES:raise ValueError("HANDOFF_FILE_INVALID")
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError("HANDOFF_DUPLICATE_FIELD")
            out[k]=v
        return out
    return json.loads(data,object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action")
    sub.add_parser("template")
    v=sub.add_parser("validate");v.add_argument("receipt",type=Path)
    e=sub.add_parser("export");e.add_argument("--private-root",type=Path,required=True);e.add_argument("--review",type=Path,required=True)
    args=p.parse_args(argv)
    try:
        if args.action in (None,"template"):result=template()
        elif args.action=="validate":result=validate_metadata(read_bounded(args.receipt))
        else:
            # Not callable in the Dot cloud environment. No raw store handoff.
            if not local._is_windows() or not sys.stdin.isatty():
                raise PermissionError("LOCAL_WINDOWS_INTERACTIVE_REQUIRED")
            root=local._private_root(args.private_root)
            if args.review.parent.resolve()!=root:raise PermissionError("REVIEW_MUST_BE_IN_PRIVATE_ROOT")
            g=reviewed(read_bounded(args.review))
            phrase="I AUTHORIZE PRIVATE METADATA ONLY HANDOFF"
            # Prompt on stderr so stdout can be saved locally as JSON.
            print("Reviewed dataset rights and all copies' deletion control; type "+phrase,file=sys.stderr)
            if input().strip()!=phrase:raise PermissionError("HANDOFF_DECLINED")
            with local._lock(root):
                result=extract_windows_metadata(root/local.DB_NAME,grant=g)
        print(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=2))
        return 0
    except (ValueError,PermissionError,RuntimeError,OSError,EOFError,KeyboardInterrupt):
        # No untrusted path/body/exception or source value in logs.
        print('{"status":"HANDOFF_BLOCKED","M5":"LOCKED","formal_research":false}')
        return 2
if __name__=="__main__":raise SystemExit(main())
