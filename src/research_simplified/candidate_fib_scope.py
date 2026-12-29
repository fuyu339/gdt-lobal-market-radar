"""Pure generic Fibonacci parent classification; no historical fixture or file access."""
TERMINAL={'FAILED_BREAK','CONVERSION_EXPIRED','EXPIRED','INVALID'}
def classify(parent):
    if parent['audit_state']!='MATCH' or parent['detector_role_status']!=parent['expected_status']:return 'UNKNOWN'
    if parent['active'] and parent['expected_status']=='VALID':return 'ACTIVE_MATCHED'
    if not parent['active'] and parent['expected_status']in TERMINAL:return 'TERMINAL_INACTIVE_MATCHED'
    return 'UNKNOWN'
def disposition(parent_states,detected,geometry_complete):
    if not geometry_complete or not parent_states or 'UNKNOWN'in parent_states:return 'BLOCK_UNRESOLVED_CONTEXT'
    if 'ACTIVE_MATCHED'in parent_states:return 'PRESENT_SUPPORTED'if detected else'BLOCK_MISSING_ACTIVE_CONTEXT'
    return 'BLOCK_UNEXPECTED_INACTIVE_PROJECTION' if detected else 'PROVED_CONTEXT_INELIGIBLE'
