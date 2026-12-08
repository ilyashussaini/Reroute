"""Small deterministic replays. All demand, seats and ticket rules are simulated."""

from datetime import UTC, datetime, timedelta

from .ingest import replay_flights
from .models import Flight, Passenger, Scenario


SYNTHETIC = "All flight schedules, disruptions, passenger bookings and spare seats are synthetic."
HISTORICAL = (
    "BTS December 2022 scheduled flights and final cancellation/diversion flags are historical. "
    "Passenger bookings, spare seats, cross-carrier eligibility and the assumed time at which "
    "disruptions become known are synthetic."
)


def flight(id, origin, destination, start, end, seats, canceled=False):
    midnight = datetime(2022, 12, 24, tzinfo=UTC)
    return Flight(id=id, airline="XX", origin=origin, destination=destination,
                  departure=midnight + timedelta(minutes=start),
                  arrival=midnight + timedelta(minutes=end), seats=seats,
                  canceled=canceled, diverted=False)


def passengers(prefix, count, *original):
    return [
        Passenger(id=f"{prefix}{i:02}", origin=original[0].origin,
                  destination=original[-1].destination,
                  earliest_departure=original[0].departure,
                  original_arrival=original[-1].arrival,
                  original_flight_ids=[f.id for f in original])
        for i in range(1, count + 1)
    ]


def scenarios():
    canceled = flight("C1", "DEN", "ORD", 480, 600, 0, True)
    through = flight("C2", "DEN", "JFK", 490, 720, 0, True)
    other = flight("C3", "DEN", "ORD", 485, 605, 0, True)
    early = flight("F1", "DEN", "ORD", 540, 660, 1)
    late = flight("F2", "DEN", "ORD", 650, 770, 3)
    onward = flight("F3", "ORD", "JFK", 700, 820, 1)
    inbound = flight("I1", "OMA", "DEN", 345, 430, 0)

    def case(id, description, flights, bookings):
        return Scenario(id=id, description=description, provenance=SYNTHETIC,
                        flights=flights, passengers=bookings)

    hub_bookings = passengers("H", 3, inbound, canceled)
    # Inbound passengers have reached DEN when their onward flight is canceled.
    hub_bookings = [p.model_copy(update={"origin": "DEN", "earliest_departure": canceled.departure})
                    for p in hub_bookings]
    examples = [
        case("abundant", "One cancellation with spare seats on two later flights.",
             [canceled, early, late], passengers("A", 3, canceled)),
        case("competition", "Two canceled departures share one remaining seat.",
             [canceled, other, early], passengers("A", 2, canceled) + passengers("B", 2, other)),
        case("hub", "Passengers arriving from Omaha and local passengers compete at Denver.",
             [inbound, canceled, through, early, late, onward],
             hub_bookings + passengers("L", 2, through)),
        case("unreachable", "A cancellation leaves no route to Chicago.",
             [canceled, onward], passengers("U", 2, canceled)),
        case("greedy-trap", "Only the early Chicago leg connects to New York. "
             "The Chicago passenger can take either departure.",
             [canceled, through, early, late, onward],
             passengers("A", 1, canceled) + passengers("B", 1, through)),
    ]
    historical = []
    for row in replay_flights():
        unavailable = row["cancelled"] or row["diverted"]
        historical.append(Flight(
            **{k: row[k] for k in ("id", "airline", "origin", "destination", "departure", "arrival")},
            canceled=row["cancelled"], diverted=row["diverted"], seats=0 if unavailable else 2,
        ))
    historical.sort(key=lambda f: (f.departure, f.id))
    disrupted = next(f for f in historical if f.canceled)
    examples.append(Scenario(id="bts-replay", description=f"Historical cancellation of {disrupted.id}.",
                             provenance=HISTORICAL, flights=historical,
                             passengers=passengers("R", 5, disrupted)))
    return {s.id: s for s in examples}
