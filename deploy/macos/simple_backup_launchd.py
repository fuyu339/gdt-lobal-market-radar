"""Generate a user LaunchAgent; installation is an explicit owner action."""
import argparse,plistlib,os,sys,re,subprocess
from pathlib import Path
def prepare_assist_upgrade(existing,repo,expected_sha,gh,out,*,github_repo,workflow):
    """Only prepare a private plist from the user's already accepted agent.

    Does not install, unload, start, dispatch, collect or connect to Drive.
    Reuses the existing locally protected credential folder without printing
    its token, folder ID, private paths or program arguments.
    """
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from deploy.macos.verify_private_core_offline import scope_from_plist,DB,require
    from src.research_simplified.hybrid_simple_drive_oauth import read_local
    from src.research_simplified.hybrid_simple_backup import private,write
    require(type(expected_sha)is str and re.fullmatch('[a-f0-9]{40}',expected_sha),'EXACT_APPROVED_SHA_REQUIRED')
    require(type(github_repo)is str and re.fullmatch('[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',github_repo)
            and type(workflow)is str and re.fullmatch(r'[A-Za-z0-9_.-]+\.ya?ml',workflow),'NATIVE_RECOVERY_WORKFLOW_SCOPE')
    existing,repo,gh,out=map(Path,(existing,repo,gh,out))
    require(all(p.is_absolute() for p in (existing,repo,gh,out)) and existing.is_file()
            and repo.is_dir() and gh.is_file() and os.access(gh,os.X_OK),'ASSIST_PREVIEW_PATH')
    _,state=scope_from_plist(existing)
    require(state.is_dir(),'EXISTING_BACKUP_STATE_REQUIRED');private(state)
    require(out.parent==state and not out.exists() and not out.is_symlink(),'ASSIST_PREVIEW_PRIVATE_NEW_PATH')
    actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    dirty=subprocess.check_output(['git','-C',str(repo),'status','--porcelain','--untracked-files=no'],text=True)
    require(actual==expected_sha and not dirty.strip(),'EXACT_APPROVED_LOCAL_REPO_REQUIRED')
    obj=plistlib.loads(existing.read_bytes());args=obj['ProgramArguments']
    require(args.count('--credentials')==1 and args.index('--credentials')+1<len(args),'EXISTING_CREDENTIAL_SCOPE')
    creds=Path(args[args.index('--credentials')+1]);python=Path(args[0])
    require(python.is_absolute() and python.is_file() and os.access(python,os.X_OK),'EXISTING_PYTHON_REQUIRED')
    folder_id=read_local(creds)['folder_id']
    if '--expected-folder' in args:
        require(args.count('--expected-folder')==1 and args.index('--expected-folder')+1<len(args)
                and args[args.index('--expected-folder')+1]==folder_id,'EXISTING_FOLDER_SCOPE_CHANGED')
    # Preserve the approved label/schedule/log destinations and only update
    # the existing code path and action. No secret values are emitted.
    obj['WorkingDirectory']=str(repo)
    obj['ProgramArguments']=[str(python),'-B','-m','src.research_simplified.hybrid_simple_mac_recovery','assist',
        '--state',str(state),'--credentials',str(creds),'--expected-folder',folder_id,'--database',DB,
        '--extra-database','personal-quota.sqlite','--extra-database','daily-runs.sqlite',
        '--repo',github_repo,'--workflow',workflow,'--gh',str(gh)]
    write(out,plistlib.dumps(obj))
    require(scope_from_plist(out)==(repo.resolve(),state),'ASSIST_PREVIEW_SCOPE_PARITY')
    return {'status':'MAC_ASSIST_PREVIEW_READY_NOT_INSTALLED','production_sha':actual,
            'existing_agent_unchanged':True,'network_calls':0,'dispatch_calls':0}
def _preview_main(argv):
    import json
    p=argparse.ArgumentParser(description='Prepare only; existing user LaunchAgent remains unchanged')
    p.add_argument('--existing',required=True,type=Path);p.add_argument('--repo',required=True,type=Path)
    p.add_argument('--expected-sha',required=True);p.add_argument('--gh',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path);p.add_argument('--github-repo',required=True)
    p.add_argument('--workflow',required=True)
    a=p.parse_args(argv)
    try:
        print(json.dumps(prepare_assist_upgrade(a.existing,a.repo,a.expected_sha,a.gh,a.out,
            github_repo=a.github_repo,workflow=a.workflow),sort_keys=True));return 0
    except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as e:
        reason=str(e) if type(e)is ValueError and re.fullmatch('[A-Z0-9_]+',str(e)) else 'MAC_ASSIST_PREVIEW_BLOCKED'
        print(json.dumps({'status':'BLOCKED','reason':reason,'network_calls':0,'dispatch_calls':0},sort_keys=True));return 3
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
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='upgrade-preview':raise SystemExit(_preview_main(sys.argv[2:]))
    main()
