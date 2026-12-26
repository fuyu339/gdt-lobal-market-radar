"""No-network, fixed synthetic owner -> paired stage V1.2 report smoke.

This CLI runs the same current kernel and writer used in reviewed private
scans. It never initializes an actual runtime, calls a provider, or publishes.
No arbitrary data argument, credentials, or simulated clock for actual data.
"""
import argparse
from datetime import datetime,timezone,timedelta
from hashlib import sha256
import json,os,socket,sys,tempfile,time
from math import sin,cos
from pathlib import Path

def _deny_network(ev,args):
    if ev in ('socket.connect','socket.connect_ex','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyname_ex','socket.gethostbyaddr','socket.sendto','urllib.Request','http.client.connect'):
        raise PermissionError('OFFLINE_NETWORK_DENIED')

def run():
    sys.addaudithook(_deny_network)
    try:socket.getaddrinfo('example.invalid',443)
    except PermissionError:pass
    else:raise RuntimeError('NETWORK_GUARD_MISSING')
    from src.collectors import hybrid_twelve_owner as owner,hybrid_twelve_current as intake
    from src.research_simplified import hybrid_coordination as coord,hybrid_owner_scan as scan,hybrid_phase_paired_report as report
    from src.research_simplified import hybrid_stage_score_v12 as score
    with tempfile.TemporaryDirectory(prefix='gdt-cloud-synthetic-') as td:
        root=Path(td).resolve();db=root/'db';ledger=root/'coord'
        for d in (db,ledger):d.mkdir(mode=0o700)
        # Previously fixed, not a new positive candidate search: the current
        # source-ownership control's 250-bar wave, interpreted as D1 owner data.
        now=datetime(2026,12,26,10,tzinfo=timezone.utc);first=datetime(2025,11,1,tzinfo=timezone.utc)
        h='a'*64
        backend=coord.LocalCAS(ledger);backend.compare_exchange(None,lambda _:coord.initialize(owner='cloud',at=now.isoformat(),rolling_attempts=[],independently_verified_ledger_sha=h,public_head=None,independently_verified_public_head_sha=h))
        rows=[]
        for i in range(250):
            c=100+sin(i/5)*3+i/100;o=c+cos(i/3)*.1
            rows.append(dict(datetime=(first+timedelta(days=i)).date().isoformat(),open=f'{o:.8f}',close=f'{c:.8f}',high=f'{max(c,o)+.5:.8f}',low=f'{min(c,o)-.5:.8f}'))
        plan=intake.plan('G18','D1',rows[0]['datetime'],rows[-1]['datetime'],now=now)
        raw=json.dumps({'status':'ok','meta':{'symbol':'EUR/JPY','interval':'1day'},'values':rows}).encode()
        owner._run_capture(plan,backend,'cloud',db,{'rights_receipt_sha256':h,'canonical_owner_receipt_sha256':h},
            lambda *_:(raw,now),lambda:'synthetic-no-real-key',clock=lambda:now,synthetic=True)
        current=scan.run_synthetic_owner(db,'G18','D1',return_private_details=True)
        if current.get('lane')!='SYNTHETIC_ONLY' or current.get('actual_market') is not False or current.get('branch_errors')!={}:raise RuntimeError('SYNTHETIC_CURRENT_SCOPE_NOT_COMPLETE')
        out=root/'report'
        receipt=report.write_same_process([current],out,synthetic=True,model_definition_sha=score.DEFINITION_SHA256)
        seal=receipt['file_receipt']
        if seal['lane']!='SYNTHETIC_ONLY' or seal['M5']!='LOCKED' or seal['publication']!='BLOCKED_PRIVATE_ONLY':raise RuntimeError('REPORT_SCOPE')
        for name,h in seal['file_sha256'].items():
            if sha256((out/name).read_bytes()).hexdigest()!=h:raise RuntimeError('REPORT_READBACK')
        result={'status':'STANDALONE_SYNTHETIC_CURRENT_PAIRED_REPORT_VERIFIED','actual_market_run':'NOT_RUN','actual_0830':'NOT_RUN','API_calls':0,'source_market_reads':0,'M5':'LOCKED','publication':'BLOCKED_PRIVATE_ONLY','model_sha256':score.DEFINITION_SHA256,'synthetic_scope':'ONE_ASSET_D1_ONLY_ETF_NOT_RUN','synthetic_candidate_count':receipt['safe_summary']['total_candidate_count'],'synthetic_displayed_assets':receipt['safe_summary']['displayed_assets_by_model']['new'],'report_files_verified':len(seal['file_sha256']),'report_file_sha256':seal['file_sha256']}
        # No files leave the ephemeral process; the summary is synthetic.
        return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.parse_args()
    start=datetime.now(timezone.utc);t=time.monotonic()
    result=run();result.update(execution_start_utc=start.isoformat(),execution_end_utc=datetime.now(timezone.utc).isoformat(),execution_seconds=time.monotonic()-t)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,allow_nan=False))
    return 0

if __name__=='__main__':raise SystemExit(main())
