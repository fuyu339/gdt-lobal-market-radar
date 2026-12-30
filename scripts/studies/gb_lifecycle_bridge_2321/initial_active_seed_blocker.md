# Initial active seed: exact causal requirement, not an empty-seed inference

Scope: original v4.2 production, no market data, no new rules. The code path is
`historical_inventory.bind_verified_replay` → `runner._replay_receipts` →
`lifecycle.recovery.replay_initial_30`. This is a source audit and bounded
synthetic counterexample, not a production initial-state receipt.

## Existing frozen clocks and limits

Original specification §21.6–21.8, §22, §30.4–30.7 and corresponding original
kernels establish the following distinct lifetimes in **complete execution bars**:

| Path | Earliest tracked condition | Original clock |
|---|---|---|
| PA E1 | Standard signal, first available quote | First quote, no retrospective original entry; missing first quote remains UNKNOWN. |
| PA E2, E3 body/range, E4, E5–E7 | Standard signal | Breakout/retracement entry ≤3; original PA kernel tracks through signal+6, not an automatic +3+6 clock. |
| PA E8 | Two alternative paths | OCO hypothetical observation, eligibility FALSE; not an additional formal event. |
| PA+ | Existing PA event | Two consecutive closes in next ≤3; enhancement label only, not a new birth/second six-bar clock. |
| G-R (G1/2) | Original region admission/watch → first touch P/S | 12 to first touch, then ≤3 for half-body confirmation, then ≤6 after confirmation. An upper **known-clock** span from region admission is 21, from P/S 9. |
| G-B (G3/4) | Original region admission/watch → B | Pre-B search in original code is not duration-bounded; B→C ≤6, then C+6. A known B is bounded by 12 after B, not after admission. |
| G5/G6 early | Candidate-only | Not formal event seed types. |

The final allowed bar processes events before expiry; no seventh tracking
bar, no time consumed by holidays, and no restart of an older version.
Unknown ordered paths may retain unresolved status rather than good terminal
evidence. In canonical V1, `ACTIVE` includes UNKNOWN/PATH_UNKNOWN,
`advance_event` retains an unresolved PATH_UNKNOWN across later bars,
and expiry expressly excludes these statuses. Revisions create a new version
and retained history; a reconstructed numeric age does not recover it.

Sources: original `src/production/pa/__init__.py` lines 479–605,
680–691, 824–900; `src/production/g/__init__.py` lines 502–526,
588–653, 691–737; `src/production/lifecycle/__init__.py` lines 9–130.
The GB additive two-phase projection does not rewrite V1 persisted state.

## Why the initial-state adapter cannot safely execute yet

1. `replay_initial_30` initializes active/all_events to empty unconditionally,
   and its birth and transition validation requires the prior frozen source
   prefix to have been committed. It does not accept a typed upstream active
   lifecycle inventory. `bind_verified_replay` also rejects nonempty slots
   before initial-state handling on the immutable base. Caller flags cannot
   authenticate an empty seed.
2. Even if all *known* active signal clocks are within 30, original G-B
   pre-B search is from the original region's own frozen index to current
   prefix, not a 30-root reset. A prior unresolved PATH_UNKNOWN can also
   persist beyond 30 and cannot be silently turned into expired or absent.
3. Existing independent typed individual PA/G-R/G-B bridges are bounded
   adapters, not an exhaustive older-event enumeration/ordered transaction
   producer. They reject older zone versions/unknown lifecycle; no complete
   prior inventory exists to prove every active event/version from all
   sources independently present (including unknowns). They must not be
   accepted merely because a caller places their results in JSON.
4. A finite additional 21/30-bar lookback cannot establish that exhaustive
   prior active state. Nor can an older terminal status inferred on a current
   revised chart substitute for the original actual point-in-time evidence.

**Result:** `INITIAL_ACTIVE_STATE_EXHAUSTIVENESS_UNKNOWN`; neither empty
nor nonempty seed is verified. Existing original gates stay unchanged.
No new active seed replay helper is introduced because it would have no
legitimate authenticated complete input and risks laundering a partial set.

## Minimal valid continuation

Use an actual prior persisted, independently verified immutable complete
previous inventory, with its original all-slot enumeration and event versions,
frozen zone/obstacle and source prefix receipts. Independently bind each
seed event's exact current V1 or GB V2 phase, retained terminal/unknown
state, and immutable replay history; prove the entire seed set, not just
positive members. Re-read each subsequent source/calendar/actual clock with
the original typed adapters; execute all slots and transitions transactionally.
Do not merge V2 phase projections into a V1 TTL event. A blank seed needs
the same authoritative exhaustive proof (or independently proven first-use
genesis with no existing events). Without those packets retain UNKNOWN.
This is the exact next integration contract, not an authorization to lower
coverage or claim a fresh genesis.
