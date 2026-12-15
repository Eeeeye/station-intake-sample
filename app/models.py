from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .catalog import AREAS, CHANNELS, EDITABLE, STATUS


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MockLogin(Strict):
    account: Literal["a", "b", "c", "lead"]


class Lead(Strict):
    name_token: str = Field(pattern=r"^demo_n_[0-9]{2}$")
    phone_token: str = Field(pattern=r"^demo_p_[0-9]{2}$")
    birth_ym: str
    area_text: str
    job_type: Literal["fulltime", "parttime", "undecided"]
    has_ebike: bool | None
    start_text: str
    experience_text: str
    health_cert: Literal["none", "holding", "processing", "unknown"]
    source_channel: str
    station_id: str
    status: Literal["new", "complete"] = "complete"

    @model_validator(mode="after")
    def valid(self):
        if self.source_channel not in CHANNELS or self.area_text not in AREAS:
            raise ValueError("sample channels and areas only")
        for k, allowed in EDITABLE.items():
            if k != "has_ebike" and getattr(self, k) not in allowed:
                raise ValueError("unexpected sample")
        return self


Route = Literal["station", "area", "round_robin"]


class Batch(Strict):
    route: Route
    rows: list[Lead] = Field(min_length=1, max_length=200)


class Upload(Strict):
    route: Route
    format: Literal["csv", "xlsx"]
    content_base64: str = Field(min_length=1, max_length=900000)


class Imported(Strict):
    received: int
    inserted: int
    duplicates: int
    assigned: dict[str, int]
    ids: list[UUID]


class Version(Strict):
    revision: int = Field(ge=1, strict=True)


class Edit(Version):
    changes: dict[str, str] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def valid(self):
        for k, v in self.changes.items():
            if k not in EDITABLE or v not in EDITABLE[k]:
                raise ValueError("not allowed")
        return self


class Move(Version):
    status: str = Field(max_length=16)
    reason: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def valid(self):
        if self.status not in STATUS:
            raise ValueError("unknown")
        return self


class Select(Version):
    station_id: str = Field(max_length=2)
    slot_start: AwareDatetime


class Book(Select):
    candidate_id: UUID


class Booking(Strict):
    id: UUID
    candidate_id: UUID
    station_id: str
    slot_start: AwareDatetime
    status: Literal["booked", "cancelled", "done", "no_show"]


class Quota(Strict):
    capacity: int = Field(ge=0, le=250, strict=True)
    expected: int = Field(ge=0, le=250, strict=True)


class Access(Strict):
    token: str = Field(pattern=r"^demo_p_[0-9]{2}$")
    reason: str = Field(min_length=1, max_length=24)


class Event(Strict):
    event_id: UUID
    candidate_id: UUID
    event: str
    revision: int
    status: str
    booking_id: UUID | None = None
