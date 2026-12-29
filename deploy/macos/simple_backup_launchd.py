"""Generate a user LaunchAgent; installation is an explicit owner action."""
import argparse,plistlib,os,sys
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,required=True);p.add_argument('--python',type=Path,required=True);p.add_argument('--state',type=Path,required=True);p.add_argument('--credentials',type=Path,required=True);p.add_argument('--database',required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--assist-recovery',action='store_true');p.add_argument('--expected-folder');p.add_argument('--github-repo');p.add_argument('--workflow');p.add_argument('--gh',type=Path)
    a=p.parse_args()
    if not all(x.is_absolute() for x in (a.repo,a.python,a.state,a.credentials,a.out)):raise ValueError('ABSOLUTE_PATH_REQUIRED')
    args=[str(a.python),'-B','-m','src.research_simplified.hybrid_simple_backup','pull','--state',str(a.state),'--credentials',str(a.credentials),'--database',a.database]
    if a.assist_recovery:
        if not all((a.expected_folder,a.github_repo,a.workflow,a.gh)) or not a.gh.is_absolute() or not a.gh.is_file() or not os.access(a.gh,os.X_OK):raise ValueError('NATIVE_RECOVERY_SCOPE_REQUIRED')
        args=[str(a.python),'-B','-m','src.research_simplified.hybrid_simple_mac_recovery','assist',
              '--state',str(a.state),'--credentials',str(a.credentials),'--expected-folder',a.expected_folder,
              '--database',a.database,'--extra-database','personal-quota.sqlite','--extra-database','daily-runs.sqlite',
              '--repo',a.github_repo,'--workflow',a.workflow,'--gh',str(a.gh)]
    obj={'Label':'com.gdt.private-daily-backup','ProgramArguments':args,'WorkingDirectory':str(a.repo),'RunAtLoad':True,'StartInterval':3600,'ProcessType':'Background','Umask':0o077,'StandardOutPath':str(a.state/'mac-backup.log'),'StandardErrorPath':str(a.state/'mac-backup-error.log')}
    fd=os.open(a.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:plistlib.dump(obj,f)
if __name__=='__main__':main()
