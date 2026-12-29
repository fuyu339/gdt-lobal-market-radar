"""Conservative Basic data routing, intentionally separate from existing publication.

No I/O or deletion. Unknown/expired account and data rights fail closed.
All condition flags must represent separately verified evidence, not catalogue claims.
"""
from dataclasses import dataclass
@dataclass(frozen=True)
class TwelvePrivateEvidence:
    user_authorized:bool=False
    account_active:bool=False
    exact_dataset_rights:bool=False
    ai_service_no_training:bool=False
    secure_credential:bool=False
    delete_control_verified:bool=False
    aggregate_retention_authorized:bool=False

def route_allowed(*,data_kind,destination,evidence):
    if type(evidence) is not TwelvePrivateEvidence:return False
    if data_kind=="PROVIDER_NEUTRAL_CODE_AND_SYNTHETIC_TEST":
        # Actual public Git ancestry/content audit remains an independent gate.
        return destination=="PRIVATE_CODE_REVIEW"
    if not all(getattr(evidence,k) is True for k in ("user_authorized","account_active","exact_dataset_rights",
         "ai_service_no_training","secure_credential","delete_control_verified")):
        return False
    if destination in {"PUBLIC_PAGES","EXISTING_DAILY_REPORT","PUBLIC_GIT","CI_LOG","CI_ARTIFACT","REMOTE_BACKUP_RAW"}:
        return False
    if data_kind in {"RAW_OHLC","RECONSTRUCTIBLE_LEVELS","PRIVATE_DB"}:
        return destination in {"DELETE_CONTROLLED_PRIVATE_PROCESS","DELETE_CONTROLLED_PRIVATE_SOURCE_STORE",
                               "DELETE_CONTROLLED_OWNER_ONLY_REPORT"}
    if data_kind=="NON_RECONSTRUCTIBLE_AGGREGATE":
        return destination in {"DELETE_CONTROLLED_PRIVATE_PROCESS","DELETE_CONTROLLED_OWNER_ONLY_REPORT"} or (
            destination=="PRIVATE_AGGREGATE_BACKUP" and evidence.aggregate_retention_authorized is True)
    return False
