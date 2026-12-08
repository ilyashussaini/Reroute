# Historical schedules and disruption replay

The source is the US Bureau of Transportation Statistics **Reporting Carrier On-Time Performance** monthly release for December 1 through December 31, 2022 (local flight date). Its ZIP includes the CSV and a field dictionary in `readme.html`. The byte length of the downloaded ZIP was 27,855,593 and its SHA-256 was `93ef0f6ede001547b748ca3b20cabc26d7360d728fa73c32242a385a80688bd1`. [Official monthly archive](https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_2022_12.zip)

## Reproduce the import

From the repository root with dependencies installed, run the following command.

```sh
python -m reroute.ingest --directory data --write-fixture fixtures/bts_replay.csv
```

The importer downloads and verifies the archive on first use, verifies the cached bytes on subsequent runs, and replaces the `flights` table in a DuckDB transaction. The JSON printed to stdout includes the source, checksum, date range and counts. Omit `--write-fixture` to update only the database. For inspection, open `data/flights.duckdb` in DuckDB and run:

```sql
SET TimeZone = 'UTC';
SELECT id, departure, arrival, cancelled
FROM flights
WHERE origin = 'DEN' AND destination = 'LAS'
ORDER BY departure, id;
```

| Processing step | Flights | Canceled | Diverted |
| --- | ---: | ---: | ---: |
| Full BTS month | 557,095 | 30,582 | 1,297 |
| Both airports in DEN, LAS, ORD | 3,371 | 225 | 2 |
| Offline fixture, DEN to LAS on December 23 | 20 | 4 | 0 |

The three-airport network spans Mountain, Pacific and Central time. Filtering by both endpoints excluded 553,724 rows. No in-scope row failed normalization or duplicated another flight. Every carrier and status within scope was eligible for import.

## Normalization

Each identifier combines the BTS local flight date, reporting carrier and flight number, airport pair, and scheduled departure UTC clock. Matching identifiers with equal normalized fields contribute one flight. Conflicting records with the same identifier abort the import. Signed departure and arrival delays are in minutes. Blank delays remain null, including canceled flights. Blank or malformed required schedule values exclude the record and increment the invalid count. An invalid source status flag aborts processing because it would make the source status counts unreliable.

| Airport | IANA zone |
| --- | --- |
| DEN | America/Denver |
| LAS | America/Los_Angeles |
| ORD | America/Chicago |

These are the IATA and TZ database fields (fifth and twelfth columns) of OpenFlights airport records 3751, 3877 and 3830. The importer embeds just these mappings. Python `zoneinfo` supplies historical offset rules. [Pinned OpenFlights data](https://github.com/jpatokal/openflights/blob/2e38b7b630b1ad1341e36357ede6eb8b8247d544/data/airports.dat) · [Field definitions and attribution](https://openflights.org/data.php)

A scheduled departure of 2400 means midnight at the end of the local flight date. For each possible departure fold, the importer round-trips through UTC to reject nonexistent spring-forward times. It adds the reported scheduled elapsed minutes in UTC, converts to the destination zone, and requires the reported arrival clock to match (0000 and 2400 both denote midnight). This also determines the arrival date on overnight flights. A repeated fall-back clock with two distinct valid solutions is counted as invalid. The domestic elapsed-time check accepts positive whole minutes up to 24 hours.

## Offline fixture

`fixtures/bts_replay.csv` contains all 20 validated records for the December 23 DEN to LAS market, including flights departing before the first cancellation. The extractor projects the 12 named BTS columns shown in the header and sorts by local scheduled departure, carrier and flight number. Reproducing the fixture with LF line endings yields SHA-256 `1f27fb67f6d1be7defb5f8dc19fc1ca139f3b68cf3dbbc258caee041888219ef`.

Flight WN 3268 was scheduled to depart Denver at 07:40 local and arrive in Las Vegas at 08:45 local. BTS marks it canceled. The schedule, cancellation/diversion flags and signed delays in this fixture are historical facts. Historical flags are used as a fixed availability snapshot during retrospective replay. BTS does not supply the time the airline learned of each disruption. Decisions use scheduled times, and the recorded delays are retained only for retrospective analysis. Passenger demand, original bookings, available seats and permission to move across carriers are simulation inputs.
