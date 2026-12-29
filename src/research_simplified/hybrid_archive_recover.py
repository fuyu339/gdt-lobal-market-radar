"""Shared Mac/cloud offline recovery of an interrupted report index append."""
import argparse,json,sqlite3
from .hybrid_report_archive import recover

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive-kind',choices=('legacy','paired-v1.2'),default='legacy',
                   help='Explicit report schema; never infer from an untrusted artifact.')
    p.add_argument('--report',required=True)
    p.add_argument('--index-root',required=True)
    p.add_argument('--receipt-sha256',required=True,
                   help='Previously retained trusted receipt SHA256; never infer from orphan.')
    p.add_argument('--synthetic',action='store_true',help='Isolated synthetic archive only.')
    a=p.parse_args(argv)
    try:
        if a.archive_kind=='paired-v1.2':
            from .hybrid_phase_archive import index
            indexed=index(a.report,a.index_root,expected_receipt_sha256=a.receipt_sha256,
                          synthetic=a.synthetic)
            r={**indexed,'recovery_scope':'EXISTING_PAIRED_REPORT_APPEND_ONLY',
               'receipt_sha256':a.receipt_sha256,
               'current_report_freshness':'NOT_ESTABLISHED','actual_0830':'NOT_RUN',
               'requests':0,'credential_accesses':0,'score_recalculations':0}
        else:
            r=recover(a.report,a.index_root,expected_receipt_sha256=a.receipt_sha256,
                      synthetic=a.synthetic)
        rc=0
    except (ValueError,OSError,KeyError,TypeError,RuntimeError,sqlite3.Error):
        r={'status':'ARCHIVE_RECOVERY_BLOCKED_OR_UNKNOWN','requests':0,
           'credential_accesses':0,'score_recalculations':0,'actual_0830':'NOT_RUN',
           'publication':'BLOCKED_PRIVATE_ONLY','M5':'LOCKED'}
        rc=3
    print(json.dumps(r,sort_keys=True))
    return rc

if __name__=='__main__':raise SystemExit(main())
