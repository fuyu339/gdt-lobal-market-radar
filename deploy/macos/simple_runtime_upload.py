"""Owner-only first runtime handoff. Does not create/modify credentials."""
import argparse,json,re
from pathlib import Path
from src.research_simplified.hybrid_simple_backup import DriveStore
def main():
    p=argparse.ArgumentParser()
    p.add_argument('--credentials',required=True,type=Path)
    p.add_argument('--expected-folder',required=True)
    p.add_argument('--runtime',required=True,type=Path)
    p.add_argument('--sha256',required=True)
    p.add_argument('--bytes',required=True,type=int)
    a=p.parse_args()
    try:
        print(json.dumps(DriveStore(a.credentials,a.expected_folder).runtime_upload(a.runtime,a.sha256,a.bytes,scratch=a.runtime.parent),sort_keys=True))
        return 0
    except Exception as e:
        code=e.args[0] if type(e)is ValueError and len(e.args)==1 and isinstance(e.args[0],str) and re.fullmatch(r'[A-Z0-9_]+',e.args[0]) else 'RUNTIME_UPLOAD_BLOCKED'
        print(json.dumps({'status':'BLOCKED','reason':code}));return 3
if __name__=='__main__':raise SystemExit(main())
