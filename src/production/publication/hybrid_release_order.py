"""Pure monotonic prepublication check for independently verified public exports.

Not a publisher or an authorization verifier. This supplements, never replaces,
verify_release_bundle. Call only inside the shared publisher's concurrency
critical section, with the actual last trusted published export and its
authoritative CAS revision/SHA. Do not use private report inputs.
"""
from . import PublicExport, _hash, _time


def _validate(x):
    if not isinstance(x, PublicExport) or _hash(x.payload) != x.content_sha256:
        raise ValueError("HYBRID_RELEASE_HASH")
    p = x.payload
    if p.get("schema_version") != "v4.2-public-derived-1" or _time(p.get("as_of")) is None:
        raise ValueError("HYBRID_RELEASE_PROFILE")
    clocks = {}
    for row in p["asset_rows"]:
        for lane in ("market", "reference"):
            item = row[lane]
            k = (row["instrument_id"], lane)
            if k in clocks:
                raise ValueError("HYBRID_RELEASE_DUPLICATE")
            if item["status"] == "COMPUTED":
                clock = _time(item["provenance"]["source_as_of"])
                if clock is None or clock > _time(p["as_of"]):
                    raise ValueError("HYBRID_RELEASE_SOURCE_CLOCK")
                clocks[k] = clock
            elif item["status"] == "UNKNOWN":
                clocks[k] = None
            else:
                raise ValueError("HYBRID_RELEASE_STATE")
    return _time(p["as_of"]), clocks


def check_order(previous, candidate, *, expected_previous_sha, initial_publication=False):
    """Return READY or duplicate; reject stale, conflicting or regressing clocks.

    This does not establish a trusted head or atomic compare-and-swap. An
    actual publisher must read canonical head under shared serialization and
    check that head again at write, otherwise it must not publish.
    """
    if previous is None:
        if not initial_publication or expected_previous_sha is not None:
            raise ValueError("HYBRID_RELEASE_HEAD_UNKNOWN")
        _validate(candidate)
        return "ORDER_OK_INITIAL_REQUIRES_PUBLISHER_CAS"
    if initial_publication or expected_previous_sha != previous.content_sha256:
        raise ValueError("HYBRID_RELEASE_HEAD_CHANGED")
    old_time, old = _validate(previous)
    new_time, new = _validate(candidate)
    if new_time < old_time:
        raise ValueError("HYBRID_RELEASE_STALE")
    if new_time == old_time:
        if candidate.content_sha256 == previous.content_sha256:
            return "DUPLICATE_DO_NOT_PUBLISH"
        raise ValueError("HYBRID_RELEASE_CUTOFF_CONFLICT")
    if old.keys() != new.keys():
        raise ValueError("HYBRID_RELEASE_ROSTER_CHANGED")
    # UNKNOWN remains UNKNOWN: it is never silently replaced by old results.
    # If a newly computed value has older source provenance, block.
    for k, clock in new.items():
        if clock is not None and old[k] is not None and clock < old[k]:
            raise ValueError("HYBRID_RELEASE_SOURCE_REGRESSED")
    return "ORDER_OK_REQUIRES_PUBLISHER_CAS"
