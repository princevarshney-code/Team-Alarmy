import math
import os
from dataclasses import dataclass

DEFAULT_RESOURCE_RADIUS_KM = 100.0
DEFAULT_EONET_RECENCY_DAYS = 30


DEFAULT_INTERVALS = {
    "usgs": 300,
    "gdacs": 600,
    "nasa_firms": 900,
    "nasa_eonet": 900,
}
ALLOWED_FIRMS_PRODUCTS = {
    "MODIS_NRT",
    "VIIRS_NOAA20_NRT",
    "VIIRS_NOAA21_NRT",
    "VIIRS_SNPP_NRT",
}


def _read_positive_int(name: str, default: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive integer.") from error
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _read_positive_float(name: str, default: float) -> float:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        value = float(raw_value)
    except ValueError as error:
        raise ValueError(f"{name} must be a positive number.") from error
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a positive number.")
    return value


@dataclass(frozen=True)
class IngestionSettings:
    enabled: bool
    timeout_seconds: int
    firms_map_key: str | None
    firms_product: str
    intervals: dict[str, int]
    resource_radius_km: float = DEFAULT_RESOURCE_RADIUS_KM
    eonet_recency_days: int = DEFAULT_EONET_RECENCY_DAYS

    @classmethod
    def from_environment(cls) -> "IngestionSettings":
        enabled_value = os.getenv("DISASTER_INGESTION_ENABLED", "true").strip().lower()
        if enabled_value not in {"true", "false", "1", "0", "yes", "no"}:
            raise ValueError(
                "DISASTER_INGESTION_ENABLED must be true or false."
            )
        firms_product = os.getenv("NASA_FIRMS_PRODUCT", "VIIRS_SNPP_NRT").strip()
        if firms_product not in ALLOWED_FIRMS_PRODUCTS:
            choices = ", ".join(sorted(ALLOWED_FIRMS_PRODUCTS))
            raise ValueError(f"NASA_FIRMS_PRODUCT must be one of: {choices}.")

        interval_values = {
            source: _read_positive_int(
                f"DISASTER_INGESTION_{source.upper()}_INTERVAL_SECONDS",
                default,
            )
            for source, default in DEFAULT_INTERVALS.items()
        }
        return cls(
            enabled=enabled_value in {"true", "1", "yes"},
            timeout_seconds=_read_positive_int(
                "DISASTER_INGESTION_TIMEOUT_SECONDS", 20
            ),
            firms_map_key=os.getenv("NASA_FIRMS_MAP_KEY", "").strip() or None,
            firms_product=firms_product,
            intervals=interval_values,
            resource_radius_km=_read_positive_float(
                "DISASTER_RESOURCE_RADIUS_KM", DEFAULT_RESOURCE_RADIUS_KM
            ),
            eonet_recency_days=_read_positive_int(
                "NASA_EONET_RECENCY_DAYS", DEFAULT_EONET_RECENCY_DAYS
            ),
        )

    def source_configured(self, source: str) -> bool:
        return source != "nasa_firms" or self.firms_map_key is not None

    def source_enabled(self, source: str) -> bool:
        return self.enabled and self.source_configured(source)
