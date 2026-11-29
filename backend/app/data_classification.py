from enum import Enum


class DataClassification(str, Enum):
    REAL_API = "REAL_API"
    VERIFIED_MANUAL = "VERIFIED_MANUAL"
    SIMULATED = "SIMULATED"
    ESTIMATED = "ESTIMATED"
    UNKNOWN = "UNKNOWN"


DATA_CLASSIFICATION_VALUES = tuple(item.value for item in DataClassification)
