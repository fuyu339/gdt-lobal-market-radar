"""Bounded worker parity using deterministic synthetic prices, never production."""
from datetime import datetime,timezone
from math import sin,cos
import unittest,time,pandas as pd
from src.collectors import hybrid_personal_crypto as crypto
from src.research_simplified import hybrid_personal_core as core,hybrid_phase_paired_report as paired,hybrid_stage_score_v12 as model
class ParallelActualCore(unittest.TestCase):
 def test_nonzero_exact_scope_score_board_parity(self):
  clock=datetime(2026,12,30,6,tzinfo=timezone.utc);cap=clock.isoformat()
  def source(asset,period):
   idx=pd.date_range(end='2026-12-29T00:00:00Z',periods=250,freq='D' if period=='D1' else '4h');vals=[]
   for i in range(250):
    c=100+.003*i+4*sin(i/5.7)+cos(i/2.3);o=c+.35*sin(i/2.1);vals.append((o,max(o,c)+.3,min(o,c)-.3,c,True))
   f=pd.DataFrame(vals,index=idx,columns=['open','high','low','close','is_closed']);return {'asset':asset,'period':period,'crypto_source':crypto.CLOCK,'frame':f,'price_texts':[f'{v:.6f}' for row in vals for v in row[:4]],'captured_at':cap,'receipt_sha256s':['a'*64],'cutoff_diagnostic':{'nominal_status':'FIXTURE_ONLY','latest_market_verified':False}}
  assets=tuple(crypto.ASSETS)[:2];self.assertEqual(len(assets),2)
  jobs=[(a,{p:source(a,p) for p in ('D1','H4')},clock,('OWNER_BROKER_CONTEXT_MISSING',{})) for a in assets]
  t=time.perf_counter();serial=list(core._scan_jobs(iter(jobs),1));serial_elapsed=time.perf_counter()-t
  t=time.perf_counter();parallel=list(core._scan_jobs(iter(jobs),2));parallel_elapsed=time.perf_counter()-t
  self.assertEqual(serial,parallel)
  self.assertFalse(any(err for _,_,err in serial));scopes=[s for group,_,_ in serial for s in group];self.assertEqual(len(scopes),4)
  a=paired._build(scopes,synthetic=False,model_definition_sha=model.DEFINITION_SHA256,now=clock);b=paired._build([s for group,_,_ in parallel for s in group],synthetic=False,model_definition_sha=model.DEFINITION_SHA256,now=clock)
  self.assertGreater(len(a['pair_rows']),0);self.assertEqual(a,b);self.assertTrue(all(x['detail']['formal_trade_eligible'] is None for x in a['pair_rows']))
  print('PARALLEL_SYNTHETIC_EXACT',len(a['pair_rows']),'serial_seconds',serial_elapsed,'parallel_seconds',parallel_elapsed,flush=True)
 def test_invalid_worker_count_rejected_without_reading_jobs(self):
  for n in (0,3,True,'2'):
   with self.assertRaisesRegex(ValueError,'PERSONAL_CORE_WORKERS'):list(core._scan_jobs((),n))
 def test_private_custody_fx_parent_read_and_two_worker_report(self):
  import json,hashlib
  from tempfile import TemporaryDirectory
  from pathlib import Path
  from datetime import timedelta
  from tests.test_hybrid_personal_batch import Fake
  class ManyFX(Fake):
   def send(self,path,params,key):
    raw,t=super().send(path,params,key)
    if path=='/time_series':
     z=json.loads(raw);daily=params['interval']=='1day';fmt='%Y-%m-%d' if daily else '%Y-%m-%d %H:%M:%S';step=timedelta(days=1) if daily else timedelta(hours=4)
     hi=datetime.fromisoformat(params['end_date']);lo=hi-step*249
     self.assert_fixture_window=lo>=datetime.fromisoformat(params['start_date'])
     if not self.assert_fixture_window:raise AssertionError('FIXTURE_WINDOW_TOO_SHORT')
     values=[]
     for i in range(250):
      x=100+.003*i+4*sin(i/5.7)+cos(i/2.3);o=x+.35*sin(i/2.1)
      values.append({'datetime':(lo+step*i).strftime(fmt),'open':f'{o:.6f}','high':f'{max(o,x)+.3:.6f}','low':f'{min(o,x)-.3:.6f}','close':f'{x:.6f}'})
     z['values']=values;raw=json.dumps(z).encode()
    return raw,t
  with TemporaryDirectory() as d:
   root=Path(d);f=ManyFX();f.t=datetime.now(timezone.utc)-timedelta(hours=3);capture=f.run(d,assets=('G18','G19'))
   self.assertEqual(capture['status'],'PERSONAL_CAPTURE_COMPLETE')
   pin=hashlib.sha256((root/'current-product.sqlite').read_bytes()).hexdigest()
   clock=datetime.now(timezone.utc)
   serial=core.run(root,('G18','G19'),root/'serial',analysis_at=clock)
   parallel=core.run(root,('G18','G19'),root/'parallel',workers=2,analysis_at=clock)
   self.assertEqual(serial['scopes'],parallel['scopes']);self.assertEqual(serial['errors'],parallel['errors']);self.assertFalse(parallel['errors'])
   self.assertEqual(len(parallel['scopes']),4);self.assertGreater(parallel['total_candidates'],0)
   a=json.loads((root/'serial'/'paired-report.json').read_bytes());b=json.loads((root/'parallel'/'paired-report.json').read_bytes())
   # Actual generation timestamps deliberately remain actual, not the shared analysis clock.
   self.assertEqual({k:v for k,v in a.items() if k!='generated_at_utc'},{k:v for k,v in b.items() if k!='generated_at_utc'})
   self.assertEqual(hashlib.sha256((root/'current-product.sqlite').read_bytes()).hexdigest(),pin)
   self.assertEqual(parallel['runtime_metrics']['workers'],2)
   self.assertTrue(all(x['detail']['formal_trade_eligible'] is None for x in b['pair_rows']))
   print('PARALLEL_SYNTHETIC_FX_ACTUAL_REPORT',parallel['total_candidates'],'serial',serial['runtime_metrics']['core_total_seconds'],'parallel',parallel['runtime_metrics']['core_total_seconds'],'child_peak_rss',parallel['runtime_metrics']['peak_child_process_RSS_bytes'],flush=True)
 def test_cli_opt_in_only_normal_expanded_lane(self):
  from tests.test_hybrid_personal_daily import PersonalDaily
  from src.research_simplified import hybrid_personal_daily as d
  from unittest.mock import patch
  from contextlib import redirect_stdout
  import io
  h=PersonalDaily();h.setUp();self.addCleanup(h.doCleanups)
  args=['--state',str(h.root/'first'),'--credentials',str(h.root/'credentials'),'--manual','--expanded-private','--core-workers','2']
  with patch.object(d.backup,'DriveStore',return_value=None),patch.object(d,'run_expanded',return_value={'status':'PRIVATE_DAILY_COMPLETE'}) as run,redirect_stdout(io.StringIO()):
   self.assertEqual(d.main(args),0);self.assertEqual(run.call_args.kwargs['core_workers'],2)
  with patch.object(d.backup,'DriveStore') as store,redirect_stdout(io.StringIO()):
   self.assertEqual(d.main(args+['--metadata-batch','1']),3);store.assert_not_called()
