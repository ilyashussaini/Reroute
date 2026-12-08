import csv
import io
import zipfile
from datetime import UTC, datetime, timedelta

import duckdb
import pytest

from reroute import ingest


def clock_row(day, dep, arr, elapsed, origin="DEN", dest="LAS"):
    return dict(FlightDate=day, CRSDepTime=dep, CRSArrTime=arr,
                CRSElapsedTime=elapsed, Origin=origin, Dest=dest)


@pytest.mark.parametrize(("row", "utc_departure"), [
    (clock_row("2022-12-23", "2310", "0015", "125"), "2022-12-24T06:10"),
    (clock_row("2022-12-23", "2400", "0100", "120"), "2022-12-24T07:00"),
    (clock_row("2022-12-23", "2300", "2400", "120"), "2022-12-24T06:00"),
    # Only the second 01:30 in Denver reaches this Chicago wall clock.
    (clock_row("2022-11-06", "0130", "0430", "120", dest="ORD"), "2022-11-06T08:30"),
    (clock_row("2022-03-13", "0130", "0530", "120", "LAS", "DEN"), "2022-03-13T09:30"),
])
def test_schedule(row, utc_departure):
    dep, arr = ingest.schedule(row)
    assert dep == datetime.fromisoformat(utc_departure).replace(tzinfo=UTC)
    assert arr - dep == timedelta(minutes=int(row["CRSElapsedTime"]))


@pytest.mark.parametrize("row", [
    clock_row("2022-03-13", "0230", "0430", "120"),
    clock_row("2022-11-06", "0130", "0130", "60"),
    clock_row("2022-12-23", "2401", "0100", "120"),
    clock_row("2022-12-23", "1200", "1305", "120"),
    clock_row("2022-12-23", "1200", "1300", ""),
])
def test_reject_unresolvable_schedules(row):
    with pytest.raises(ValueError):
        ingest.schedule(row)


def test_fixture_reimport_idempotent_and_checksum_guard(tmp_path, monkeypatch):
    archive = tmp_path / "bts_2022_12.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.write(ingest.FIXTURE, "fixture.csv")
    monkeypatch.setattr(ingest, "SHA256", ingest.checksum(archive))
    replay = ingest.replay_flights()
    for _ in range(2):
        summary = ingest.import_month(tmp_path)
        assert summary["imported"] == summary["source_rows"] == len(replay)
    assert any(f["cancelled"] and f["arrival_delay"] is None for f in replay)
    archive.write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="checksum"):
        ingest.import_month(tmp_path)
    with duckdb.connect(str(tmp_path / "flights.duckdb")) as db:
        assert db.execute("SELECT count(*), count(DISTINCT id) FROM flights").fetchone() == (len(replay),) * 2


def test_duplicate_and_invalid_accounting():
    with ingest.FIXTURE.open() as f:
        row = next(csv.DictReader(f))
    stream = io.StringIO()
    writer = csv.DictWriter(stream, ingest.FIELDS)
    writer.writeheader()
    writer.writerows([row, row, {**row, "Origin": "SFO"}, {**row, "CRSElapsedTime": ""}])
    stream.seek(0)
    _, _, stats = ingest.read_month(stream)
    assert (stats["imported"], stats["duplicates"], stats["out_of_network"], stats["invalid"]) == (1, 1, 1, 1)
    writer.writerow({**row, "ArrDelay": "1000"})
    stream.seek(0)
    with pytest.raises(ValueError, match="conflicting"):
        ingest.read_month(stream)
