"""Import the checksum-pinned December 2022 BTS reporting-carrier archive."""
import argparse
import csv
import hashlib
import io
import json
import math
import shutil
import tempfile
import urllib.request
import zipfile
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

URL = "https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2022_12.zip"
SHA256 = "93ef0f6ede001547b748ca3b20cabc26d7360d728fa73c32242a385a80688bd1"
ZONES = {"DEN": "America/Denver", "LAS": "America/Los_Angeles", "ORD": "America/Chicago"}
FIELDS = (
    "FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline",
    "Origin", "Dest", "CRSDepTime", "CRSArrTime", "CRSElapsedTime",
    "Cancelled", "Diverted", "DepDelay", "ArrDelay",
)
FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "bts_replay.csv"


def clock_minutes(value: str) -> int:
    if not value.isascii() or not value.isdigit() or len(value) > 4:
        raise ValueError("invalid HHMM")
    hour, minute = divmod(int(value), 100)
    if minute >= 60 or hour > 24 or (hour == 24 and minute):
        raise ValueError("invalid HHMM")
    return 60 * hour + minute


def schedule(row: dict) -> tuple[datetime, datetime]:
    midnight = datetime.combine(date.fromisoformat(row["FlightDate"]), time())
    wall = midnight + timedelta(minutes=clock_minutes(row["CRSDepTime"]))
    arrival_minute = clock_minutes(row["CRSArrTime"]) % 1440
    elapsed = float(row["CRSElapsedTime"])
    if not elapsed.is_integer() or not 0 < elapsed <= 24 * 60:
        raise ValueError("invalid domestic elapsed time")
    origin, dest = ZoneInfo(ZONES[row["Origin"]]), ZoneInfo(ZONES[row["Dest"]])
    matches = set()
    for fold in (0, 1):
        departure = wall.replace(tzinfo=origin, fold=fold).astimezone(UTC)
        if departure.astimezone(origin).replace(tzinfo=None) != wall:
            continue  # The spring clock change skipped this departure.
        arrival = departure + timedelta(minutes=elapsed)
        local = arrival.astimezone(dest)
        if 60 * local.hour + local.minute == arrival_minute:
            matches.add((departure, arrival))
    if len(matches) != 1:
        raise ValueError("inconsistent or ambiguous scheduled times")
    return matches.pop()


def flag(value: str) -> bool:
    number = float(value)
    if number not in (0, 1):
        raise ValueError("invalid status flag")
    return bool(number)


def delay(value: str) -> float | None:
    if not value:
        return None
    minutes = float(value)
    if not math.isfinite(minutes):
        raise ValueError("invalid delay")
    return minutes


def normalize(row: dict) -> dict:
    departure, arrival = schedule(row)
    day, airline, number, origin, dest = (row[k] for k in FIELDS[:5])
    if not airline.isalnum() or not number.isdigit():
        raise ValueError("invalid airline or flight number")
    return dict(
        id=f"{day}-{airline}{number}-{origin}-{dest}-{departure:%H%M}",
        airline=airline, flight_number=number, origin=origin, destination=dest,
        departure=departure, arrival=arrival, cancelled=flag(row["Cancelled"]),
        diverted=flag(row["Diverted"]), departure_delay=delay(row["DepDelay"]),
        arrival_delay=delay(row["ArrDelay"]),
    )


def replay_flights() -> list[dict]:
    with FIXTURE.open(encoding="utf-8", newline="") as stream:
        return [normalize(row) for row in csv.DictReader(stream)]


def read_month(stream):
    reader = csv.DictReader(stream)
    if set(FIELDS) - set(reader.fieldnames or ()):
        raise ValueError("BTS archive is missing required columns")
    counts = Counter(source_rows=0, out_of_network=0, invalid=0, duplicates=0)
    flights, fixture = {}, []
    for row in reader:
        counts["source_rows"] += 1
        if not row["FlightDate"].startswith("2022-12-"):
            raise ValueError("unexpected month in archive")
        counts["source_cancellations"] += flag(row["Cancelled"])
        counts["source_diversions"] += flag(row["Diverted"])
        if row["Origin"] not in ZONES or row["Dest"] not in ZONES:
            counts["out_of_network"] += 1
            continue
        try:
            flight = normalize(row)
        except ValueError:
            counts["invalid"] += 1
            continue
        existing = flights.get(flight["id"])
        if existing is not None:
            if existing != flight:
                raise ValueError(f"conflicting records for {flight['id']}")
            counts["duplicates"] += 1
            continue
        flights[flight["id"]] = flight
        if (row["FlightDate"], row["Origin"], row["Dest"]) == ("2022-12-23", "DEN", "LAS"):
            fixture.append({k: row[k] for k in FIELDS})
    counts["imported"] = len(flights)
    counts["imported_cancellations"] = sum(f["cancelled"] for f in flights.values())
    counts["imported_diversions"] = sum(f["diverted"] for f in flights.values())
    return flights, sorted(fixture, key=lambda r: (r["CRSDepTime"], r["Reporting_Airline"], r["Flight_Number_Reporting_Airline"])), dict(counts)


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def import_month(directory: Path, fixture_path: Path | None = None) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "bts_2022_12.zip"
    if not archive.exists():
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            download = Path(temp) / "archive.zip"
            with urllib.request.urlopen(URL, timeout=120) as response, download.open("wb") as output:
                shutil.copyfileobj(response, output)
            if checksum(download) != SHA256:
                raise ValueError("downloaded BTS archive checksum mismatch")
            download.replace(archive)
    if checksum(archive) != SHA256:
        raise ValueError("cached BTS archive checksum mismatch")
    with zipfile.ZipFile(archive) as zipped:
        name, = (n for n in zipped.namelist() if n.lower().endswith(".csv"))
        with zipped.open(name) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
            flights, fixture, counts = read_month(stream)
    with duckdb.connect(str(directory / "flights.duckdb")) as db:
        db.execute("BEGIN")
        db.execute("""CREATE OR REPLACE TABLE flights (
            id VARCHAR PRIMARY KEY, airline VARCHAR, flight_number VARCHAR, origin VARCHAR,
            destination VARCHAR, departure TIMESTAMPTZ, arrival TIMESTAMPTZ, cancelled BOOLEAN,
            diverted BOOLEAN, departure_delay DOUBLE, arrival_delay DOUBLE)""")
        if flights:
            db.executemany("INSERT INTO flights VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           [tuple(flight.values()) for flight in flights.values()])
        db.execute("COMMIT")
    if fixture_path:
        with fixture_path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(fixture)
    return {"url": URL, "sha256": SHA256, "start": "2022-12-01", "end": "2022-12-31", **counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("data"))
    parser.add_argument("--write-fixture", type=Path, help="write the replay projection to this CSV")
    args = parser.parse_args()
    print(json.dumps(import_month(args.directory, args.write_fixture), indent=2))
