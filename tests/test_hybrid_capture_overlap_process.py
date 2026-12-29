"""Actual two-process offline capture-range exclusion; no provider or key."""
from contextlib import closing
from pathlib import Path
import os,sqlite3,subprocess,sys,tempfile,time,unittest
from tests.test_hybrid_capture_process_interruption import NOW,PROOFS,RAW,setup
from src.collectors import hybrid_twelve_current as intake,hybrid_twelve_owner as owner
from src.research_simplified import hybrid_coordination as coord

def wait_file(path,seconds=5):
    deadline=time.monotonic()+seconds
    while not path.exists():
        if time.monotonic()>=deadline:raise TimeoutError('TEST_PROCESS_BARRIER_TIMEOUT')
        time.sleep(.01)

def worker(root,mode):
    # Pause inside the actual overlap query after SQLite has executed it.
    # The parent confirms that the write lock is already held at this point.
    original=sqlite3.connect
    class BarrierConnection(sqlite3.Connection):
        def execute(self,sql,*args,**kwargs):
            result=super().execute(sql,*args,**kwargs)
            if mode=='first' and sql.startswith('SELECT 1 FROM attempts WHERE'):
                (root/'query').touch()
                wait_file(root/'release')
            return result
    def connect(*args,**kwargs):
        return original(*args,**kwargs,factory=BarrierConnection)
    owner.sqlite3.connect=connect
    if mode=='second':(root/'second-start').touch()
    backend=coord.LocalCAS(root/'coord')
    p=intake.plan('G18','D1','2026-12-24' if mode=='first' else '2026-12-23','2026-12-25',now=NOW)
    def cred():
        (root/('credential-'+mode)).touch()
        return 'synthetic-test-key'
    def transport(*args):
        (root/('transport-'+mode)).touch()
        return RAW,NOW
    try:
        owner._run_capture(p,backend,'cloud',root/'db',PROOFS,transport,cred,clock=lambda:NOW,synthetic=True)
        return 0
    except ValueError as e:
        if str(e)=='OWNER_CAPTURE_SCOPE_ALREADY_ATTEMPTED':return 3
        raise

class CaptureOverlap(unittest.TestCase):
    def test_actual_processes_distinct_overlapping_scopes_single_intent(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t).resolve();setup(root)
            with closing(owner._open_database(root/'db',True)):pass
            cmd=[sys.executable,'-B','-m','tests.test_hybrid_capture_overlap_process',str(root)]
            procs=[]
            try:
                first=subprocess.Popen(cmd+['first'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                procs.append(first);wait_file(root/'query')
                # Actual separate connection cannot acquire the writer lock:
                # if the SELECT precedes BEGIN IMMEDIATE, this assertion fails.
                with closing(sqlite3.connect(root/'db/current-product.sqlite',timeout=0)) as db:
                    with self.assertRaisesRegex(sqlite3.OperationalError,'locked'):
                        db.execute('BEGIN IMMEDIATE')
                second=subprocess.Popen(cmd+['second'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                procs.append(second);wait_file(root/'second-start')
                (root/'release').touch()
                for proc,expected in ((first,0),(second,3)):
                    _,err=proc.communicate(timeout=10)
                    self.assertEqual(proc.returncode,expected,err.decode())
                self.assertTrue((root/'credential-first').exists())
                self.assertTrue((root/'transport-first').exists())
                self.assertFalse((root/'credential-second').exists())
                self.assertFalse((root/'transport-second').exists())
                state,_=coord.LocalCAS(root/'coord').read()
                self.assertEqual(len(state['attempts']),1);self.assertIsNone(state['active'])
                with closing(sqlite3.connect(root/'db/current-product.sqlite')) as db:
                    self.assertEqual(db.execute('SELECT status FROM attempts').fetchall(),[('CAPTURED',)])
                    self.assertEqual(db.execute('SELECT count(*) FROM captures').fetchone(),(1,))
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone(),('ok',))
            finally:
                for proc in procs:
                    if proc.poll() is None:proc.kill()
                    proc.communicate()
        print('TWO_PROCESSES_OVERLAP_SINGLE_INTENT_SINGLE_DEBIT_SINGLE_SYNTHETIC_TRANSPORT')

if __name__=='__main__':raise SystemExit(worker(Path(sys.argv[1]),sys.argv[2]))
