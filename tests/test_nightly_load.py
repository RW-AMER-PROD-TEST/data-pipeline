import datetime
import shutil
import sqlite3
from pathlib import Path

import pytest

from dags.warehouse_dag import TASKS, execution_order
from jobs import nightly_load
from pipeline.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"
DAY = datetime.date(2026, 12, 1)


@pytest.fixture
def settings(tmp_path):
    raw = tmp_path / "raw"
    shutil.copytree(FIXTURES, raw)
    return Settings(
        raw_dir=raw,
        warehouse_path=tmp_path / "warehouse.db",
        quarantine_dir=tmp_path / "quarantine",
        max_reject_ratio=0.5,
    )


def count(settings):
    with sqlite3.connect(settings.warehouse_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]


def test_loads_and_quarantines(settings):
    assert nightly_load.run(DAY, settings) == nightly_load.EXIT_OK
    assert count(settings) == 10
    quarantine = (settings.quarantine_dir / "orders-2026-12-01.csv").read_text().splitlines()
    assert len(quarantine) == 5
    assert quarantine[0].endswith(",reason")


def test_rerun_is_idempotent(settings):
    nightly_load.run(DAY, settings)
    nightly_load.run(DAY, settings)
    assert count(settings) == 10


def test_missing_source(settings):
    assert nightly_load.run(datetime.date(2026, 12, 2), settings) == nightly_load.EXIT_SOURCE_MISSING


def test_too_many_rejects_blocks_load(settings):
    strict = Settings(
        raw_dir=settings.raw_dir,
        warehouse_path=settings.warehouse_path,
        quarantine_dir=settings.quarantine_dir,
        max_reject_ratio=0.05,
    )
    assert nightly_load.run(DAY, strict) == nightly_load.EXIT_TOO_MANY_REJECTS
    assert not settings.warehouse_path.exists()


def test_next_window_after_load(settings):
    nightly_load.run(DAY, settings)
    assert nightly_load.next_window(settings) == datetime.date(2026, 12, 2)


def test_dag_order():
    assert execution_order() == TASKS
