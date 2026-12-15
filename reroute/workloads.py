"""Seeded synthetic demand over overlapping flight banks at two hubs."""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from random import Random

from .models import Flight, Passenger, Scenario

HUBS = ("DEN", "ORD")
SPOKES = ("SLC", "OMA", "MSP", "MCI", "STL", "DFW")
SEATS_PER_PASSENGER = {"tight": 0.6, "moderate": 1.3, "loose": 3.0}
EPOCH = datetime(2024, 1, 8, 6, tzinfo=UTC)


def generate_workload(passengers: int, flights: int, seed: int, scarcity: str) -> Scenario:
    if passengers < 1 or flights < 32 or scarcity not in SEATS_PER_PASSENGER:
        raise ValueError("use at least one passenger, 32 flights and a known scarcity level")

    # Independent streams keep schedules and booking demand fixed across scarcity levels.
    rng = Random(seed)
    seats_rng = Random(seed)
    schedule = []
    for bank in range((flights + 31) // 32):
        start = bank // 4 * 1440 + bank % 4 * 300
        spokes = rng.sample(SPOKES, len(SPOKES))
        legs = [(spoke, hub, 0) for hub in HUBS for spoke in spokes]
        legs += [(hub, spoke, 185) for hub in HUBS for spoke in spokes]
        legs += [(origin, dest, 65) for origin, dest in zip(spokes, spokes[1:] + spokes[:1])]
        legs += [("DEN", "ORD", 145), ("ORD", "DEN", 145)]
        rng.shuffle(legs)
        for origin, dest, offset in legs:
            departure = EPOCH + timedelta(minutes=start + offset + rng.randrange(21))
            arrival = departure + timedelta(minutes=rng.randrange(75, 121))
            schedule.append((origin, dest, departure, arrival))
    schedule = schedule[:flights]
    canceled = set(rng.sample(range(flights), max(1, round(flights * 0.15))))
    average_seats = passengers * SEATS_PER_PASSENGER[scarcity] / (flights - len(canceled))
    network = []
    for index, (origin, dest, departure, arrival) in enumerate(schedule):
        target = average_seats * seats_rng.uniform(0.5, 1.5)
        capacity = int(target + seats_rng.random())
        network.append(Flight(
            id=f"F{index:05}", airline="XX", origin=origin, destination=dest,
            departure=departure, arrival=arrival, canceled=index in canceled,
            seats=0 if index in canceled else capacity,
        ))

    onward = defaultdict(list)
    disrupted = []
    for flight in network:
        if flight.canceled:
            disrupted.append(flight)
        else:
            onward[flight.origin].append(flight)
    connections = {
        flight.id: [
            leg for leg in onward[flight.destination]
            if leg.destination != flight.origin
            and timedelta(minutes=30) <= leg.departure - flight.arrival <= timedelta(hours=3)
        ]
        for flight in disrupted
    }
    weights = [rng.randint(1, 5) for _ in disrupted]
    bookings = []
    for index, first in enumerate(rng.choices(disrupted, weights=weights, k=passengers)):
        original = [first]
        options = connections[first.id]
        if options and rng.random() < 0.4:
            original.append(rng.choice(options))
        last = original[-1]
        bookings.append(Passenger(
            id=f"P{index:06}", origin=first.origin, destination=last.destination,
            earliest_departure=first.departure, original_arrival=last.arrival,
            original_flight_ids=[leg.id for leg in original],
        ))

    return Scenario(
        id=f"synthetic-{passengers}-{flights}-{seed}-{scarcity}",
        description="Disrupted bookings on a two-hub synthetic network.",
        provenance="All schedules, passenger bookings and recovery seats are synthetic.",
        flights=network, passengers=bookings,
    )
