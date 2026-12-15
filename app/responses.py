"""Explicit response shapes for the public, redacted workbench views."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime

from .models import Route, Strict

type State = Literal[
    "new", "collecting", "complete", "booked", "interviewed", "hired", "rejected", "handoff"
]


class Ready(Strict):
    ready: bool
    synthetic: bool


class Ticket(Strict):
    access_token: str
    token_type: Literal["bearer"]
    expires_in: int


class Staff(Strict):
    label: str
    code: str
    role: str


class Catalog(Strict):
    self: str
    staff: dict[str, Staff]
    fields: dict[str, dict[str, str]]
    labels: dict[str, str]
    stations: dict[str, str]
    states: dict[str, str]
    channels: dict[str, str]
    reasons: list[str]
    contact: list[str]
    intent: dict[str, str]
    day: date


class Summary(Strict):
    id: UUID
    job_type: Literal["fulltime", "parttime", "undecided"]
    area_text: str
    source_channel: str
    status: State
    owner: str
    station_id: str
    revision: int
    updated_at: AwareDatetime
    display_name: str
    phone_mask: str
    intent: Literal["soon", "ask", "later"]
    start_text: str


class Entry(Summary):
    slot_start: AwareDatetime | None


class Fields(Strict):
    birth_ym: str
    area_text: str
    job_type: Literal["fulltime", "parttime", "undecided"]
    has_ebike: bool | None
    start_text: str
    experience_text: str
    health_cert: Literal["none", "holding", "processing", "unknown"]
    station_id: str


class Indicator(Strict):
    label: str
    ok: bool


class Change(Strict):
    actor: str
    operation: str
    details: dict[str, object]
    at: AwareDatetime


class Appointment(Strict):
    id: UUID
    station_id: str
    slot_start: AwareDatetime


class Profile(Summary):
    fields: Fields
    token: str
    route: Route
    consent_at: AwareDatetime
    consent_version: str
    retention_until: AwareDatetime
    created_at: AwareDatetime
    options: list[State]
    summary: str
    checks: list[Indicator]
    history: list[Change]
    booking: Appointment | None


class Contact(Strict):
    value: str
    visible_seconds: int


class Pool(Strict):
    id: str
    capacity: int
    used: int
    open_quota: int


class Slot(Strict):
    slot_start: AwareDatetime
    remaining: int


class Station(Pool):
    name: str
    lat: float
    lng: float
    owner: str
    slots: list[Slot]
    distance_km: float | None


class Scheduled(Appointment):
    status: Literal["booked", "done"]
    candidate_id: UUID
    name: str
    phone_mask: str
    owner: str


class Delivery(Strict):
    seq: int
    event: str
    attempts: int
    delivered_at: AwareDatetime | None
    recorded: bool


class Outbox(Strict):
    total: int
    delivered: int
    received: int
    retried: int
    recent: list[Delivery]


class Receipt(Strict):
    received: bool
