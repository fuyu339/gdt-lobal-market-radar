"""Prepare/validate a private inactive launchd preview; never bootstrap/load."""
from __future__ import annotations
import json
import os
from pathlib import Path
import plistlib
import stat
import sys

LABEL='com.gdt.radar.private-daily'
FILENAME=LABEL+'.plist'


def _path(p):
    P=Path(p)
    if not P.is_absolute() or P.resolve()!=P:raise ValueError('CANONICAL_ABSOLUTE_PATH_REQUIRED')
    return P


def _private(p, mode, directory=False):
    s=p.lstat()
    test=stat.S_ISDIR if directory else stat.S_ISREG
    if not test(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=mode:
        raise ValueError('PRIVATE_MODE_REQUIRED')
    if not directory and s.st_nlink!=1:raise ValueError('PRIVATE_LINK')


def expected(repo,state,python):
    repo,state,python=map(_path,(repo,state,python))
    _private(state,0o700,directory=True)
    if repo in (state,*state.parents) or not (repo/'deploy/macos/scan.command').is_file():
        raise ValueError('STATE_OR_CHECKOUT_SCOPE')
    if not python.is_file() or not os.access(python,os.X_OK):
        raise ValueError('PYTHON_EXECUTABLE_REQUIRED')
    return {'Label':LABEL,'ProgramArguments':['/bin/bash',str(repo/'deploy/macos/scan.command'),'--current','--scheduled'],
            'WorkingDirectory':str(repo),'StartCalendarInterval':{'Hour':8,'Minute':30},
            'RunAtLoad':False,'Disabled':True,'EnvironmentVariables':{'GDT_MAC_STATE':str(state),'GDT_PYTHON':str(python)}}


def _dir(state):
    p=state/'schedule-preview'
    p.mkdir(mode=0o700,exist_ok=True);_private(p,0o700,directory=True)
    return p


def prepare(repo,state,python):
    state=_path(state)
    value=expected(repo,state,python);dir=_dir(state)
    p=dir/FILENAME
    data=plistlib.dumps(value,fmt=plistlib.FMT_XML)
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    validate(repo,state,python)
    return p


def validate(repo,state,python):
    state=_path(state);dir=state/'schedule-preview';_private(dir,0o700,directory=True)
    p=dir/FILENAME;_private(p,0o600)
    with p.open('rb') as f:
        if plistlib.load(f)!=expected(repo,state,python):raise ValueError('PREVIEW_TAMPER_OR_SCOPE')
    return p


def main(argv):
    if len(argv)!=4 or argv[0] not in ('prepare','validate'):
        return 3
    cmd,repo,state,python=argv
    try:
        p=(prepare if cmd=='prepare' else validate)(repo,state,python)
        print(json.dumps({'status':'INACTIVE_PREVIEW_VALIDATED','file':str(p),
            'scheduled_time':'08:30 local clock (Adelaide host timezone must be verified before enabling)',
            'actual_launchd_activation':'NOT_RUN','current_report':'NOT_RUN','publication':'DISABLED'},ensure_ascii=False))
        return 0
    except (ValueError,OSError,plistlib.InvalidFileException):
        print(json.dumps({'status':'SCHEDULE_PREVIEW_FAILED_CLOSED','actual_launchd_activation':'NOT_RUN'}))
        return 3

if __name__=='__main__':raise SystemExit(main(sys.argv[1:]))
