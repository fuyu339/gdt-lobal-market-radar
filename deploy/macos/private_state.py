"""Private local state manager. No credentials, network or publication."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
from datetime import datetime, timezone

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,126}\.(?:sqlite|sqlite3|db)\Z")


def private_dir(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError('PRIVATE_DIR_REQUIRED')
    st = path.stat()
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077:
        raise ValueError('PRIVATE_OWNER_MODE_0700_REQUIRED')
    return path


def init(state, repo):
    if not state.is_absolute() or any(x.is_symlink() for x in (state, *state.parents)):
        raise ValueError('UNSAFE_STATE_PATH')
    state = state.resolve(); repo = repo.resolve()
    if state == repo or repo in state.parents:
        raise ValueError('PRIVATE_STATE_MUST_BE_OUTSIDE_REPO')
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_dir(state)
    for name in ('data', 'runs', 'backups', 'reports'):
        p = state / name; p.mkdir(mode=0o700, exist_ok=True); private_dir(p)
    return state


def file_name(s):
    if not NAME.fullmatch(s) or '..' in s:
        raise ValueError('SQLITE_FILENAME_REQUIRED')
    return s


def source(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('PRIVATE_DATABASE_REQUIRED')
    st = path.stat()
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077 or st.st_nlink != 1:
        raise ValueError('PRIVATE_FILE_MODE_OR_LINK')
    return path


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''): h.update(chunk)
    return h.hexdigest()


def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)


def verify_immutable_backup(path, expected):
    # A saved snapshot is a single immutable SQLite file, not a live database
    # with an unpinned WAL/journal. No recovery sidecar may influence restore.
    source(path)
    if any(Path(str(path)+suffix).exists() or Path(str(path)+suffix).is_symlink()
           for suffix in ('-wal','-shm','-journal')):
        raise ValueError('BACKUP_NOT_IMMUTABLE')
    if not re.fullmatch(r'[0-9a-f]{64}',expected) or digest(path)!=expected:
        raise ValueError('BACKUP_DIGEST_MISMATCH')


def write_sidecar(path, value):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as f:
        f.write((value+'\n').encode('ascii'));f.flush();os.fsync(f.fileno())
    fsync_dir(path.parent)


def sqlite_snapshot(src, target, *, expected_source_sha=None):
    source(src)
    if expected_source_sha is not None:
        verify_immutable_backup(src,expected_source_sha)
    if target.exists() or target.is_symlink(): raise ValueError('TARGET_EXISTS')
    fd, tmp = tempfile.mkstemp(prefix='.gdt-snapshot-', dir=target.parent)
    os.close(fd); temp = Path(tmp)
    try:
        with closing(sqlite3.connect(src.as_uri() + '?mode=ro', uri=True, timeout=5)) as incoming:
            with closing(sqlite3.connect(temp, timeout=5)) as outgoing:
                incoming.backup(outgoing, pages=128)
                if outgoing.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise ValueError('SQLITE_INTEGRITY_FAILED')
        if expected_source_sha is not None:
            verify_immutable_backup(src,expected_source_sha)
        # Commit only a closed, integrity-checked, durable snapshot. Link
        # atomically without overwrite; persist the directory entry and the
        # removal of the private temporary alias before reporting success.
        with temp.open('rb') as f: os.fsync(f.fileno())
        expected=digest(temp)
        os.link(temp, target)
        temp.unlink()
        fsync_dir(target.parent)
        if digest(source(target))!=expected:
            raise ValueError('SNAPSHOT_READBACK_MISMATCH')
        return expected
    finally:
        temp.unlink(missing_ok=True)


def main(argv):
    cmd, raw, repo, *args = argv
    state = init(Path(raw), Path(repo))
    if cmd == 'init': return 0
    if cmd == 'backup':
        n = file_name(args[0]); src = state/'data'/n
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        out = state/'backups'/f'{stamp}-{n}'
        expected=sqlite_snapshot(src, out)
        sidecar=out.parent/(out.name+'.sha256')
        write_sidecar(sidecar,expected)
        # Completion requires independently rereading both committed files.
        if source(sidecar).read_text(encoding='ascii')!=expected+'\n':
            raise ValueError('BACKUP_SIDECAR_READBACK')
        verify_immutable_backup(out,expected)
        print('PRIVATE_SQLITE_SNAPSHOT_OK',out.name)
    elif cmd == 'restore':
        n, dst = map(file_name, args)
        src = source(state/'backups'/n); sidecar = source(state/'backups'/(n+'.sha256'))
        expected=sidecar.read_text(encoding='ascii').strip()
        verify_immutable_backup(src,expected)
        sqlite_snapshot(src, state/'data'/dst,expected_source_sha=expected)
        print('PRIVATE_SQLITE_RESTORE_OK_NEW_FILE',dst)
    elif cmd == 'uninstall':
        print('仅卸载虚拟环境；数据库、报告、备份、源代码及Keychain均保留。')
        if input('明确确认请输入 REMOVE-VENV：') != 'REMOVE-VENV': raise ValueError('CANCELLED')
        p=state/'venv'
        if p.exists():
            private_dir(p); shutil.rmtree(p)
        print('VENV_REMOVED_DATA_RETAINED')
    else: raise ValueError('UNKNOWN_STATE_OPERATION')
    return 0


if __name__=='__main__':
    try: raise SystemExit(main(sys.argv[1:]))
    except (ValueError,OSError,sqlite3.Error,IndexError,EOFError):
        # Do not print raw data/paths/SQLite diagnostics or secrets.
        print('PRIVATE_STATE_FAILED_CLOSED', file=sys.stderr); raise SystemExit(3)
