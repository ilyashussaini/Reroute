from datetime import UTC, datetime
from typing import Annotated, Self

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, model_validator


def as_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UtcTime = Annotated[AwareDatetime, AfterValidator(as_utc)]


class Flight(BaseModel):
    id: str
    origin: str
    destination: str
    airline: str
    departure: UtcTime
    arrival: UtcTime
    seats: int = Field(ge=0)
    canceled: bool = False
    diverted: bool = False

    @model_validator(mode="after")
    def check_chronology(self) -> Self:
        if self.arrival <= self.departure:
            raise ValueError("scheduled arrival must follow departure")
        return self


class Passenger(BaseModel):
    id: str
    origin: str
    destination: str
    earliest_departure: UtcTime
    original_arrival: UtcTime
    original_flight_ids: list[str] = Field(default_factory=list)


class Scenario(BaseModel):
    id: str
    description: str
    provenance: str
    flights: list[Flight]
    passengers: list[Passenger]
    min_connection_minutes: int = Field(default=30, ge=0)
    max_duration_minutes: int = Field(default=1440, gt=0)

    @model_validator(mode="after")
    def check_ids(self) -> Self:
        flight_ids = {f.id for f in self.flights}
        if len(flight_ids) != len(self.flights):
            raise ValueError("duplicate flight identifier")
        if len({p.id for p in self.passengers}) != len(self.passengers):
            raise ValueError("duplicate passenger identifier")
        for passenger in self.passengers:
            if not flight_ids.issuperset(passenger.original_flight_ids):
                raise ValueError(f"unknown original flight for {passenger.id}")
        return self
