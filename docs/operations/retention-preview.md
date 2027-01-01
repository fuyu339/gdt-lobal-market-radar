# V2 split-root offline rehearsal (not a cleanup or production candidate)
This is a deliberately isolated LocalStore-only adapter. No cloud workflow,
production runtime or existing manifest reader is changed. It stages independent
DB-only and report-only immutable roots over existing hash-addressed chunk
references, confirms all three SQLite files via integrity checks, checks the
logical report date, original private report receipt, bounded V2 pin and exact
compact report binding, and reconstructs full V2 archive before storing either
new root. Both roots are verified again on readback. A partial split root from
interruption is not authorization to delete anything. Neither API implements
deletion. The local plan verifies each new root and reports calendar days,
weekly/monthly/yearly representative roots and last seven distinct valid DB
days; the 10GB target is a soft reporting budget only. Explicitly no delete
candidates are returned; every old root, readback receipt, recovery proposal,
unknown object and shared chunk is preserved. Local unique physical bytes are
an inventory measurement, not Drive quota.

To graduate to production: integrate dual-root readback into cloud hydration,
Mac pull/recovery and all same-day/legacy view receipt consumers; validate
actual private report & DB snapshots independently and across successive
natural jobs; add full paginated folder inventory, object pin/ownership checks,
complete graph reachability covering legacy manifest/readback/recovery/runtime
roots, writer-lock and revalidation before cleanup. Explicitly preserve
necessary recovery basis, all valid licensed history, and unknown roots.
Obtain exact upgrade and cleanup approval after independent verification.
Legacy roots cannot be removed merely because their date is old; compact
readable report, V2 backup pins and recovery proposals can still reference them.

New focused local synthetic tests only:
  PYTHONDONTWRITEBYTECODE=1 python3.12 -m unittest tests.test_hybrid_retention_preview -v
No actual market, production credentials, private Drive, publish or deletion.
