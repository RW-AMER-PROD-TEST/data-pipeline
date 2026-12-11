import argparse
import csv
import datetime
import logging
import sys

from pipeline.config import Settings
from pipeline.extract import SourceMissing, extract
from pipeline.load import connect, last_loaded_day, load
from pipeline.transform import transform
from pipeline.verify import VerificationFailed, verify

log = logging.getLogger("nightly_load")

EXIT_OK = 0
EXIT_SOURCE_MISSING = 2
EXIT_TOO_MANY_REJECTS = 3
EXIT_VERIFY_FAILED = 4


def _quarantine(settings: Settings, day: datetime.date, rejects: list[tuple[dict, str]]) -> None:
    if not rejects:
        return
    settings.quarantine_dir.mkdir(parents=True, exist_ok=True)
    path = settings.quarantine_dir / f"orders-{day.isoformat()}.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=[*rejects[0][0].keys(), "reason"])
        writer.writeheader()
        for row, reason in rejects:
            writer.writerow({**row, "reason": reason})
    log.warning("quarantined %d rows to %s", len(rejects), path)


def run(window_start: datetime.date, settings: Settings | None = None) -> int:
    settings = settings or Settings()
    log.info("loading window starting %s", window_start)
    try:
        rows = extract(settings.raw_dir, window_start)
    except SourceMissing as exc:
        log.error("source file missing: %s", exc)
        return EXIT_SOURCE_MISSING

    result = transform(rows, settings.currencies)
    _quarantine(settings, window_start, result.rejects)
    if result.reject_ratio > settings.max_reject_ratio:
        log.error("reject ratio %.2f%% over limit, not loading", result.reject_ratio * 100)
        return EXIT_TOO_MANY_REJECTS

    conn = connect(settings.warehouse_path)
    try:
        loaded = load(conn, window_start, result.orders, len(result.rejects))
        verify(conn, window_start, loaded)
    except VerificationFailed as exc:
        log.error("verification failed: %s", exc)
        return EXIT_VERIFY_FAILED
    finally:
        conn.close()

    log.info("loaded %d orders (%d rejected, %d duplicates)", loaded, len(result.rejects), result.duplicates_dropped)
    return EXIT_OK


def backfill(start: datetime.date, end: datetime.date, settings: Settings | None = None) -> int:
    day = start
    while day <= end:
        code = run(day, settings)
        if code != EXIT_OK:
            return code
        day += datetime.timedelta(days=1)
    return EXIT_OK


def next_window(settings: Settings | None = None) -> datetime.date:
    settings = settings or Settings()
    conn = connect(settings.warehouse_path)
    try:
        last = last_loaded_day(conn)
    finally:
        conn.close()
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    return min(last + datetime.timedelta(days=1), yesterday) if last else yesterday


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load one day of orders into the warehouse.")
    parser.add_argument("--date", type=datetime.date.fromisoformat, help="window start (default: next unloaded day)")
    parser.add_argument("--until", type=datetime.date.fromisoformat, help="backfill through this date")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    start = args.date or next_window()
    return backfill(start, args.until) if args.until else run(start)


if __name__ == "__main__":
    sys.exit(main())
