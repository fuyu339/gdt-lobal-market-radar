import os,sqlite3,subprocess,unittest
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.collectors import hybrid_personal_history_metadata as metadata,hybrid_personal_expansion_rights as rights,hybrid_personal_history_preflight as pre
from src.research_simplified import hybrid_personal_expansion_after_report as ar,hybrid_simple_backup as b
from tests import test_hybrid_personal_history_metadata as fmeta
from tests import test_hybrid_personal_history_lifecycle as flife

class Combined(unittest.TestCase):
    def test_metadata_after_healthy_report_only_no_price_and_v1_reuse(self):
        f=fmeta.Metadata();f.setUp();self.addCleanup(f.doCleanups);h=f.f;h.checkpoint();before=b.latest(h.store,'current-product.sqlite')[1]
        original=metadata.execute_after_report
        def route(*args,**kw):return original(*args,**{**kw,'now':lambda:h.t,'send':f.send,'sleep':h.advance,'monotonic':lambda:h.clock})
        env={'GDT_ENABLE_HISTORY_V2':'true','GDT_ENABLE_HISTORY_METADATA':'true','GDT_HISTORY_V2_DEADLINE_UTC':'2026-12-31T13:00:00+00:00'}
        with patch.dict(os.environ,env),patch.dict(pre.ASSETS,{'G31':'GBP/CAD'},clear=True),patch.dict(metadata.ADDITIONAL_FX_METADATA,{},clear=True),patch.object(metadata,'execute_after_report',route),patch.object(ar.collector,'now',lambda:h.t):
            r=ar.advance(h.state,h.store,h.data,[h.report],lambda:fmeta.KEY,None,lambda *a,**k:(_ for _ in ()).throw(AssertionError('ordinary stage duplicate')),database='current-product.sqlite',extra_databases=('personal-quota.sqlite',))
        self.assertEqual(r['status'],'HISTORY_METADATA_BATCH_REPORT_PRESERVED');self.assertEqual(r['stages'][0]['status'],'HISTORY_V2_NO_REVIEWED_REGISTRATION');self.assertEqual(r['stages'][1]['new_metadata'],5);self.assertEqual(r['stages'][1]['price_requests'],0);self.assertFalse(any(k=='/time_series' for k,_ in h.calls))
        after=b.latest(h.store,'current-product.sqlite')[1];self.assertEqual(before['files']['report.txt'],after['files']['report.txt'])
        with closing(sqlite3.connect(h.data/'personal-quota.sqlite')) as q:
            self.assertEqual(q.execute("SELECT status FROM expansion_metadata WHERE asset='G31'").fetchone()[0],'METADATA_COMPLETE_PRICE_RIGHTS_UNVERIFIED')
            self.assertEqual(rights.metadata_window(q,'G31','1'),{'D1':'2020-01-01','H4':'2020-01-01 00:00:00'})
    def test_workflow_deadline_actual_slot_time_not_nominal(self):
        import yaml
        file=Path(__file__).resolve().parents[1]/'.github/workflows/gdt-personal-daily.yml';text=file.read_text();wf=yaml.safe_load(text)
        step=next(s for s in wf['jobs']['private']['steps'] if s.get('name')=='Choose Adelaide nominal daily slot')
        with TemporaryDirectory() as d:
            env={**os.environ,'EVENT':'workflow_dispatch','NOMINAL':'30 21 * * *','GITHUB_OUTPUT':d+'/output','GITHUB_ENV':d+'/env'}
            before=datetime.now(timezone.utc);subprocess.run(['bash','-c',step['run']],env=env,check=True);after=datetime.now(timezone.utc)
            deadline=datetime.fromisoformat(Path(d+'/env').read_text().strip().split('=',1)[1]);self.assertGreaterEqual((deadline-before).total_seconds(),85*60);self.assertLessEqual((deadline-after).total_seconds(),85*60);self.assertEqual(Path(d+'/output').read_text(),'run=true\n')
        self.assertEqual(wf['jobs']['private']['timeout-minutes'],90);self.assertIn('GDT_ENABLE_HISTORY_METADATA: ${{ vars.GDT_ENABLE_HISTORY_METADATA }}',text);self.assertIn('GDT_ENABLE_HISTORY_V2: ${{ vars.GDT_ENABLE_HISTORY_V2 }}',text)
