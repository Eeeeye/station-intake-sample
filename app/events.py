"""Each event sits in the same database transaction as the record it describes."""

import asyncio
import hashlib
import hmac
import http.client
import json
import os
import secrets
import time
from uuid import uuid4

import asyncpg
from fastapi import APIRouter, Header, Request

from .catalog import EVENTS, STATUS
from .identity import check
from .models import Event
from .responses import Receipt

router = APIRouter()
TARGET = "/api/v1/mock/events"
PORT = int(os.getenv("INTAKE_APP_PORT", "8080"))
KEY = secrets.token_bytes(32)


async def emit(conn, kind, person, booking_id=None):
    assert kind in EVENTS
    payload = Event(
        event_id=uuid4(),
        event=kind,
        candidate_id=person["id"],
        revision=person["revision"],
        status=person["status"],
        booking_id=booking_id,
    )
    await conn.execute(
        "INSERT INTO outbox(event_id,candidate_id,event,body) VALUES($1,$2,$3,$4)",
        payload.event_id,
        payload.candidate_id,
        kind,
        payload.model_dump_json().encode(),
    )


def sign(stamp, body):
    return "sha256=" + hmac.new(KEY, stamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def deliver(body):
    stamp = str(int(time.time()))
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=3)
    try:
        conn.request(
            "POST",
            TARGET,
            body,
            {
                "Content-Type": "application/json",
                "X-Sent-At": stamp,
                "X-Signature": sign(stamp, body),
            },
        )
        r = conn.getresponse()
        return r.status == 200 and json.loads(r.read(2048))["received"] is True
    except (OSError, http.client.HTTPException, KeyError, ValueError):
        return False
    finally:
        conn.close()


@router.post(TARGET, summary="演示接收端，按事件编号幂等")
async def consume(
    event: Event, request: Request, x_sent_at: str = Header(), x_signature: str = Header()
) -> Receipt:
    raw = await request.body()
    ok = (
        x_sent_at.isascii()
        and x_sent_at.isdigit()
        and len(x_sent_at) <= 12
        and abs(int(x_sent_at) - time.time()) <= 300
        and x_signature.isascii()
        and hmac.compare_digest(sign(x_sent_at, raw), x_signature)
    )
    check(ok, 401, "signature", "签名或时间戳不匹配")
    check(event.event in EVENTS and event.status in STATUS, 422, "event", "未知消息")
    async with request.app.state.pool.acquire() as db:
        await db.execute(
            "INSERT INTO inbox(event_id,event) VALUES($1,$2) ON CONFLICT DO NOTHING",
            event.event_id,
            event.event,
        )
    return {"received": True}


async def dispatch(pool, send=deliver):
    async with pool.acquire() as conn, conn.transaction():
        msg = await conn.fetchrow("""SELECT event_id,body FROM outbox WHERE delivered_at IS NULL AND next_try<=clock_timestamp()
        ORDER BY seq LIMIT 1 FOR UPDATE SKIP LOCKED""")
        if msg is None:
            return False
        delivered = await asyncio.to_thread(send, msg["body"])
        await conn.execute(
            """UPDATE outbox SET attempts=attempts+1,
            next_try=clock_timestamp()+make_interval(secs=>least(60,2^least(6,attempts))),
            delivered_at=CASE WHEN $2::boolean THEN clock_timestamp() END WHERE event_id=$1""",
            msg["event_id"],
            delivered,
        )
        return True


async def relay(pool):
    while True:
        try:
            more = await dispatch(pool)
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
            print("Local receiver unavailable, pending event kept.")
            more = False
        await asyncio.sleep(0.015 if more else 0.45)
