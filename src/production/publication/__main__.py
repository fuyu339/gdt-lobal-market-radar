"""Guard a separately reviewed derived-only release bundle, not a publisher.

python -m src.production.publication --bundle VETTED_DIR --output CLEAN_DIR
No private report or database is opened. No network/deployment.
"""
from __future__ import annotations
from datetime import datetime,timezone
from pathlib import Path
import argparse,json,os,shutil,tempfile
from . import Purpose,State,ScopeGrant,SnapshotEvidence,PublicExport,_verify_export,_id,render_public_html
from ..data.entitlements import load_matrix,verify_public_entitlements

def verify_release_bundle(bundle,*,publication_as_of,output=None,source_matrix=None):
    root=Path(bundle)
    if not root.is_dir():raise ValueError("REVIEWED_RELEASE_BUNDLE_MISSING")
    required=("report.json","index.html","manifest.json","release_evidence.json")
    for n in required:
        p=root/n
        if p.is_symlink() or not p.is_file():raise ValueError("REQUIRED_RELEASE_FILE_MISSING_OR_LINK:"+n)
    p=json.loads((root/"report.json").read_text(encoding="utf-8"))
    manifest=json.loads((root/"manifest.json").read_text(encoding="utf-8"))
    evidence=json.loads((root/"release_evidence.json").read_text(encoding="utf-8"))
    expected={"schema_version","release_approved","approval_reference","content_sha256","grants","snapshots"}
    if set(evidence)!=expected or evidence.get("schema_version")!="v4.2-public-release-evidence-1" or evidence.get("release_approved") is not True or not _id(evidence.get("approval_reference")):
        raise ValueError("EXPLICIT_RELEASE_APPROVAL_OR_SCHEMA_MISSING")
    if evidence["content_sha256"]!=manifest.get("content_sha256"):
        raise ValueError("RELEASE_APPROVAL_NOT_BOUND_TO_CONTENT")
    def grant(v):
        return ScopeGrant(**{**v,"purpose":Purpose(v["purpose"]),"state":State(v["state"])})
    grants=tuple(grant(v) for v in evidence["grants"])
    snapshots=tuple(SnapshotEvidence(**v) for v in evidence["snapshots"])
    export=PublicExport(p,manifest["content_sha256"])
    _verify_export(export,grants,snapshots,publication_as_of)
    if source_matrix is not None:verify_public_entitlements(p,source_matrix)
    html=render_public_html(p)
    if (root/"index.html").read_text(encoding="utf-8")!=html:
        raise ValueError("PUBLIC_HTML_DIFFERS_FROM_SANITIZED_EXPORT")
    result={"status":"PUBLIC_BUNDLE_VERIFIED_NOT_DEPLOYED","content_sha256":export.content_sha256,
            "market_computed_count":p["market_computed_count"],"reference_computed_count":p["reference_computed_count"],
            "staged":False}
    if output is not None:
        dest=Path(output)
        if dest.exists():raise FileExistsError("CLEAN_PUBLIC_OUTPUT_ALREADY_EXISTS")
        dest.parent.mkdir(parents=True,exist_ok=True)
        temp=Path(tempfile.mkdtemp(prefix=".public-verified-",dir=dest.parent))
        try:
            # Do NOT copy whole bundle or its private license audit. Render
            # exactly two sanitized files from the checked data.
            (temp/"report.json").write_text(json.dumps(p,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            (temp/"index.html").write_text(html,encoding="utf-8")
            os.rename(temp,dest)
            result["staged"]=True
        finally:
            if temp.exists():shutil.rmtree(temp)
    return result

def cli(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle",required=True)
    p.add_argument("--publication-as-of",default=datetime.now(timezone.utc).isoformat())
    p.add_argument("--output")
    args=p.parse_args(argv)
    result=verify_release_bundle(args.bundle,publication_as_of=args.publication_as_of,output=args.output,source_matrix=load_matrix())
    print(json.dumps(result,ensure_ascii=False))
    return 0
if __name__=="__main__":raise SystemExit(cli())
