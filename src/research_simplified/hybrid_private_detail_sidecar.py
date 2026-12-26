"""Optional private complete candidate handoff archive, independent receipt.

Only a same-process registered source result under private-report rights.
No original report/receipt schema changes, no price reread, no public export.
Report may succeed even if sidecar write fails; never regenerate by rescanning.
"""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
import os
from . import hybrid_private_report as report
from src.collectors import hybrid_twelve_owner as owner


def _write_handoff(result,scope,output):
    # Scope already verified by the existing private owner converter.
    # This is not an externally supplied arbitrary JSON import interface.
    p=report._output_parent(output)
    hand=result['candidate_details'];rows=hand['candidates']
    if (result['lane']!='PRIVATE_CURRENT_PRODUCT' or hand['lane']!='PRIVATE_CURRENT_PRODUCT'
        or hand['publication']!='BLOCKED_PRIVATE_ONLY' or hand['M5']!='LOCKED'
        or hand['candidate_details_sha256']!=owner._digest(rows)
        or len(rows)!=len(scope['candidates']) or result.get('raw_price_rows_returned') is not False):
        raise ValueError('DETAIL_SIDECAR_OWNER_BINDING')
    payload={'schema':'GDT_PRIVATE_CANDIDATE_DETAIL_SIDECAR_V1','lane':'PRIVATE_CURRENT_PRODUCT',
        'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','roster_asset_id':result['roster_asset_id'],
        'period':result['period'],'current_market_label':result['current_market_label'],
        'actual_capture_at':result['actual_capture_at'],'candidate_details':hand,
        'strategy_status':scope['strategy_status'],'scope_reason':scope.get('scope_reason'),
        'storage_kind':'PRIVATE_AUTHORIZED_CANDIDATE_EVIDENCE_ONLY_NO_RAW_SERIES',
        'generated_at_utc':datetime.now(timezone.utc).isoformat()}
    b=report._json(payload);os.mkdir(p,mode=0o700);report._write(p/'candidate-details.json',b)
    h=sha256(b).hexdigest()
    if sha256((p/'candidate-details.json').read_bytes()).hexdigest()!=h:raise ValueError('DETAIL_SIDECAR_READBACK')
    receipt={'schema':'GDT_PRIVATE_CANDIDATE_DETAIL_SIDECAR_RECEIPT_V1','status':'COMPLETE_PRIVATE_DETAIL_WRITE',
        'lane':'PRIVATE_CURRENT_PRODUCT','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED','candidate_count':len(rows),
        'source_frame_sha256':hand['source_frame_sha256'],'candidate_details_sha256':hand['candidate_details_sha256'],
        'file_sha256':{'candidate-details.json':h},'actual_capture_at':result['actual_capture_at']}
    report._write(p/'receipt.json',report._json(receipt))
    return receipt

def _distinct(report_output,details_output):
    a,b=report._output_parent(report_output),report._output_parent(details_output)
    if a==b or a in b.parents or b in a.parents:raise ValueError('DETAIL_SIDECAR_DISTINCT_OUTPUTS')
    return a,b

def _attempt(result,scope,out):
    try:return _write_handoff(result,scope,out)
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError):
        return {'status':'PRIVATE_DETAIL_WRITE_FAILED_NO_RESCAN','publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED'}

def write_registered_scope_with_details(runtime_id,asset,period,output,details_output):
    a,b=_distinct(output,details_output)
    if runtime_id not in owner._RUNTIME_FACTORIES:raise PermissionError('CURRENT_OWNER_RUNTIME_NOT_REGISTERED')
    from .hybrid_owner_scan import run_registered_current
    result=run_registered_current(runtime_id,asset,period,return_private_details=True)
    scope=report._scope_from_owner(result)
    sidecar=_attempt(result,scope,b)
    receipt=report.write(report.build([scope],synthetic=False),a)
    return {'status':'PRIVATE_LIMITED_SCOPE_REPORT_WRITTEN','receipt':receipt,'private_detail_sidecar':sidecar}

def write_registered_batch_with_details(runtime_id,scopes,output,details_output):
    a,b=_distinct(output,details_output)
    requested=report._validate_batch_scopes(scopes)
    if runtime_id not in owner._RUNTIME_FACTORIES:raise PermissionError('CURRENT_OWNER_RUNTIME_NOT_REGISTERED')
    os.mkdir(b,mode=0o700);receipts=[]
    from .hybrid_owner_scan import run_registered_current
    def reader(asset,period):
        result=run_registered_current(runtime_id,asset,period,return_private_details=True)
        scope=report._scope_from_owner(result)
        receipts.append({'asset':asset,'period':period,'receipt':_attempt(result,scope,b/(asset+'-'+period))})
        return result
    result=report._batch(requested,reader,a,synthetic=False)
    result['private_detail_sidecars']=receipts
    return result
