"""One lock order for all booking changes. Callers already hold the candidate row."""

from datetime import UTC, datetime
from uuid import uuid4

from .catalog import FLOW, REASONS
from .db import audit
from .events import emit
from .identity import check

ERR = (409, "transition", "不允许此状态变更")
FULL = (409, "full", "该站点或时段已满，请重新选择")
BOOK_FIELDS = "id,candidate_id,station_id,slot_start,status"


def transition(src, dst):
    return dst in FLOW.get(src, ())


async def record(conn, who, p, dst, why=None, new_site=None):
    check(transition(p["status"], dst), *ERR)
    check(dst != "rejected" or why in REASONS, 422, "reason", "标记不合适前必须选择理由")
    row = await conn.fetchrow(
        """UPDATE candidate SET status=$2,station_id=coalesce($3,station_id),
        revision=revision+1,updated_at=clock_timestamp() WHERE id=$1 RETURNING *""",
        p["id"],
        dst,
        new_site,
    )
    await audit(
        conn,
        who,
        "status",
        p["id"],
        before=p["status"],
        after=dst,
        reason=why if dst == "rejected" else None,
    )
    kind = {"handoff": "handoff.requested", "complete": "candidate.completed"}.get(
        dst, "candidate.updated"
    )
    if p["status"] == "booked" and dst == "complete":
        kind = "candidate.updated"
    await emit(conn, kind, row)
    return row


async def lock_sites(conn, ids):
    return {
        s["id"]: s
        for s in await conn.fetch(
            "SELECT * FROM station WHERE id=ANY($1::text[]) ORDER BY id FOR UPDATE",
            sorted(set(ids)),
        )
    }


async def claim(conn, site, when, take_site=True):
    check(when > datetime.now(UTC), 409, "past", "时段已过期")
    if take_site:
        ok = await conn.fetchval(
            "UPDATE station SET used=used+1 WHERE id=$1 AND used<capacity RETURNING used", site
        )
        check(ok is not None, *FULL)
    ok = await conn.fetchval(
        """UPDATE slot SET used=used+1 WHERE station_id=$1 AND slot_start=$2
        AND used<capacity RETURNING used""",
        site,
        when,
    )
    check(ok is not None, *FULL)


async def release(conn, booking, free_site=True):
    if free_site:
        await conn.execute("UPDATE station SET used=used-1 WHERE id=$1", booking["station_id"])
    await conn.execute(
        "UPDATE slot SET used=used-1 WHERE station_id=$1 AND slot_start=$2",
        booking["station_id"],
        booking["slot_start"],
    )


async def reserve(conn, who, p, site, when):
    check(transition(p["status"], "booked"), *ERR)
    check(site in await lock_sites(conn, [site]), 404, "site", "未知站点")
    await claim(conn, site, when)
    new = await record(conn, who, p, "booked", new_site=site)
    slot = await conn.fetchrow(
        f"""INSERT INTO booking(id,candidate_id,station_id,slot_start,status)
        VALUES($1,$2,$3,$4,'booked') RETURNING {BOOK_FIELDS}""",
        uuid4(),
        p["id"],
        site,
        when,
    )
    await emit(conn, "booking.created", new, slot["id"])
    return slot


async def current(conn, p, booking_id=None):
    row = await conn.fetchrow(
        "SELECT * FROM booking WHERE candidate_id=$1 AND status='booked' FOR UPDATE", p["id"]
    )
    check(
        p["status"] == "booked"
        and row is not None
        and (booking_id is None or row["id"] == booking_id),
        409,
        "stale",
        "没有该有效预约",
    )
    return row


async def reschedule(conn, who, p, bid, site, when):
    old = await current(conn, p, bid)
    different = old["station_id"] != site
    check(different or when != old["slot_start"], 422, "same", "请选择不同时段")
    sites = await lock_sites(conn, [old["station_id"], site])
    check(site in sites, 404, "site", "未知站点")
    # If the new slot is unavailable the transaction aborts with the old slot still in place.
    await claim(conn, site, when, different)
    await release(conn, old, different)
    await conn.execute(
        "UPDATE booking SET status='cancelled',updated_at=clock_timestamp() WHERE id=$1", bid
    )
    new = await conn.fetchrow(
        """UPDATE candidate SET station_id=$2,updated_at=clock_timestamp(),revision=revision+1
        WHERE id=$1 RETURNING *""",
        p["id"],
        site,
    )
    slot = await conn.fetchrow(
        f"""INSERT INTO booking(id,candidate_id,station_id,slot_start,status)
        VALUES($1,$2,$3,$4,'booked') RETURNING {BOOK_FIELDS}""",
        uuid4(),
        p["id"],
        site,
        when,
    )
    await audit(
        conn,
        who,
        "reschedule",
        p["id"],
        previous=old["station_id"],
        station=site,
        at=when.isoformat(),
    )
    await emit(conn, "booking.cancelled", new, bid)
    await emit(conn, "booking.created", new, slot["id"])
    await emit(conn, "candidate.updated", new)
    return slot


async def finish(conn, who, p, dst, reason=None, bid=None):
    check(transition(p["status"], dst) and dst != "booked", *ERR)
    check(dst != "rejected" or reason in REASONS, 422, "reason", "请先选择理由")
    cancel = None
    if p["status"] == "booked":
        old = await current(conn, p, bid)
        if dst == "complete":
            check(bid is not None, *ERR)
        done = dst == "interviewed"
        if not done:
            await lock_sites(conn, [old["station_id"]])
            await release(conn, old)
            cancel = old["id"]
        await conn.execute(
            "UPDATE booking SET status=$2,updated_at=clock_timestamp() WHERE id=$1",
            old["id"],
            "done" if done else "cancelled",
        )
    elif p["status"] == "interviewed" and dst != "hired":
        # A completed interview uses its historic time slot, but a released hiring seat can be reused.
        await conn.execute("UPDATE station SET used=used-1 WHERE id=$1", p["station_id"])
    else:
        check(bid is None, *ERR)
    new = await record(conn, who, p, dst, reason)
    if cancel:
        await emit(conn, "booking.cancelled", new, cancel)
    return new
