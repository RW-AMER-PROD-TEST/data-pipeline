import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    raw_dir: Path = field(default_factory=lambda: Path(os.getenv("PIPELINE_RAW_DIR", "data/raw")))
    warehouse_path: Path = field(default_factory=lambda: Path(os.getenv("PIPELINE_WAREHOUSE", "data/warehouse.db")))
    quarantine_dir: Path = field(default_factory=lambda: Path(os.getenv("PIPELINE_QUARANTINE_DIR", "data/quarantine")))
    max_reject_ratio: float = field(default_factory=lambda: float(os.getenv("PIPELINE_MAX_REJECT_RATIO", "0.05")))
    currencies: frozenset[str] = frozenset({"USD", "EUR", "GBP", "INR"})
