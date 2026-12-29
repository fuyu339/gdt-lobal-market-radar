"""Shared metadata-only admission for current private product collection.

No price reader, executable research authority, or actual entitlement asserted.
The bounded non-M5 native metadata roster is G18–G29. Metadata shape does
not establish entitlement, source custody or formal eligibility.
"""
from datetime import datetime, timezone
import re

ASSETS = {'G18':'EUR/JPY','G19':'EUR/CHF','G20':'GBP/JPY','G21':'AUD/JPY',
          'G22':'NZD/JPY','G23':'CAD/JPY','G24':'CHF/JPY','G25':'AUD/NZD',
          'G26':'EUR/AUD','G27':'EUR/NZD','G28':'GBP/AUD','G29':'GBP/NZD'}
PERIODS = {'D1': 'PROVIDER_NOMINAL_DAILY', 'H4': 'PROVIDER_UTC_START_SYDNEY_WALL_PHASE3'}
PROVIDER = 'TWELVE_DATA_BASIC_COMPOSITE_PRIVATE'
OLD_WINDOW_END = datetime.fromisoformat('2026-12-26T10:40:07+00:00')


def _clock(value):
    v = datetime.fromisoformat(value)
    if v.tzinfo is None:
        raise ValueError('AWARE_TIMESTAMP_REQUIRED')
    return v.astimezone(timezone.utc)


def inspect(asset, symbol, period, source, clock_kind, captured_at,
            first_market_label, last_market_label, consecutive_rows,
            rights_receipt_sha256, completion_receipt_sha256, *, now=None):
    """Validate metadata shape. Hash syntax is not proof of receipt contents."""
    if ASSETS.get(asset) != symbol:
        raise ValueError('ASSET_NOT_REGISTERED_FOR_PRIVATE_PRODUCT')
    if source != PROVIDER or PERIODS.get(period) != clock_kind:
        raise ValueError('SOURCE_OR_PERIOD_NOT_REGISTERED')
    if not all(type(x) is str and re.fullmatch('[a-f0-9]{64}', x) for x in
               (rights_receipt_sha256, completion_receipt_sha256)):
        raise ValueError('RECEIPT_FINGERPRINT_REQUIRED')
    if type(consecutive_rows) is not int or not 1 <= consecutive_rows <= 10000:
        raise ValueError('INVALID_PREFIX_LENGTH')
    capture, first, last = map(_clock, (captured_at, first_market_label, last_market_label))
    now = datetime.now(timezone.utc) if now is None else now
    if now.tzinfo is None or not first <= last <= capture <= now:
        raise ValueError('INVALID_MARKET_CAPTURE_ORDER')
    return {
        'schema': 'GDT_HYBRID_CURRENT_METADATA_V1',
        'asset': asset, 'period': period, 'metadata_valid': True,
        'prefix_length_category': ('SCORE_SIZE' if consecutive_rows >= 250 else
                                  'GEOMETRY_ONLY_SIZE' if consecutive_rows >= 20 else 'INSUFFICIENT_SIZE'),
        'receipt_content_verified': False, 'source_entitlement_verified': False,
        'historical_publication_proved': False, 'M5': 'LOCKED',
        'old_scanner_window': 'EXPIRED' if now >= OLD_WINDOW_END else 'STAGE5_ONLY_ONE_USE',
        'new_current_scanner': 'NOT_REGISTERED',
        'price_reads': 0, 'API_calls': 0, 'publication': 'BLOCKED_PRIVATE_ONLY',
        'admission': 'BLOCKED_NEW_SCOPE_VERIFIER_REQUIRED',
    }
