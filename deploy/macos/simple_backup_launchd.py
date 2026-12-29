"""Generate a user LaunchAgent; installation is an explicit owner action."""
import argparse,plistlib,sys
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,required=True);p.add_argument('--python',type=Path,required=True);p.add_argument('--state',type=Path,required=True);p.add_argument('--credentials',type=Path,required=True);p.add_argument('--database',required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    if not all(x.is_absolute() for x in (a.repo,a.python,a.state,a.credentials,a.out)):raise ValueError('ABSOLUTE_PATH_REQUIRED')
    args=[str(a.python),'-B','-m','src.research_simplified.hybrid_simple_backup','pull','--state',str(a.state),'--credentials',str(a.credentials),'--database',a.database]
    obj={'Label':'com.gdt.private-daily-backup','ProgramArguments':args,'WorkingDirectory':str(a.repo),'RunAtLoad':True,'StartInterval':3600,'ProcessType':'Background','StandardOutPath':str(a.state/'mac-backup.log'),'StandardErrorPath':str(a.state/'mac-backup-error.log')}
    with a.out.open('xb') as f:plistlib.dump(obj,f)
if __name__=='__main__':main()
