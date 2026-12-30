# Formal V2 optional native FX calendar ABI

No provider, source entitlement, instrument definition or live data is added by
this engineering change. It does not make the existing Twelve Data Basic private
market composites formal-quality evidence. Existing UTC/Binance / V1 behavior
is unchanged. The following is a prospective **separately admitted source**
extension. No new network request or market-data dissemination occurs.

Prerequisites (all independently reviewed, not inferred from price rows):
* Canonical `production_instruments` exact instrument/FX asset, source
  candidate, known native timezone and price unit, and required four periods.
* Canonical `production_sources.sources[SOURCE].formal_native_fx_calendars[ID]`
  with exact `timezone`, `price_unit`, `contract_id`, `adjustment_type`,
  `official_reference` (reviewed official HTTPS source). This must be part of the
  approved config hash. Do not add fake entries.
* Exact canonical formal legal source grant and passed quality in
  `source_use_matrix`; approved original/raw and normalized snapshot in lawful
  private database, matching full canonical config+matrix and actual clocks.
* Independent native calendar receipt, from permitted source and review, bound
  to that exact immutable source snapshot, canonical hash, source contract,
  cutoff and actual decision. No quote/cost, role history, or rank authority is
  conferred by a calendar.
* Separate trusted registration in existing private `trust.json` for each
  calendar SHA256, alongside the independent formal role review and request
  pins. Request or calendar's own hash claim is not registration.

Schema `GDT_V2_INDEPENDENT_NATIVE_FX_CALENDAR_V1`: exact keys
`schema,config_hash,contract,source_snapshot_id,cutoff,decision_at,reviewed_at,
independent_review_reference,coverage_start,periods,h4_closures`.
`contract` is the exact emitted canonical contract from
`formal_native_fx_calendar.canonical_contract` (includes source/asset/symbol,
timezone, unit, contract, adjustment, official reference and version).
`periods` maps each MN/W1/D1/H4 to every independently expected complete native
bar [aware_start, aware_end, trade_date YYYY-MM-DD] over the reviewed prefix.
`h4_closures` contains [aware_start, aware_end, independent_review_reference]
for every explicitly reviewed inactive interval. H4 bars plus closures must
exactly partition `coverage_start` through `cutoff`, without overlapping or
invented missing sessions. Actual raw/approved rows must equal these complete
intervals/metadata and have actual publication and revision chronology.
Each completed higher bar must equal the complete H4 set within its interval;
no split H4 candle, missed trading slot between higher periods or aggregate
OHLC disagreement. A partial highest-timeframe candle is not admitted.

Actual packet extension: add `current_calendar_file` to request and
`calendar_file` to each existing clock role. Existing separate trust request
entry gains `calendars` with SHA256 for exactly `current` and all roles:
PA prior/signal; G zone/obstacle/confirmation. Each independently pinned formal
clock review also includes `native_calendar_sha256` equal to its calendar
pin. No calendar pin supplied inside the request can self-authorize. Files
remain bounded private 0600 JSON under existing private 0700 scope. Independent
review retains the actual time when these source/clock/role facts were known;
no retrospective timestamp rewriting.

Absent a reviewed canonical source contract, verified formal grant, independent
calendar registration, exact schedule, source readback and complete H4 nesting,
the actual formal V2 path remains UNKNOWN. Existing private B candidates/report
are independent. Synthetic fixtures in the tests demonstrate calendar matching
and gaps only; no real market/permission/qualification is asserted.
