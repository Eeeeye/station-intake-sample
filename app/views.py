"""Read models. No raw contact resolution outside of the audited vault route."""

import math
from datetime import UTC, datetime

from . import catalog as c
from .identity import check


def summary(row):
    fields = (
        "id",
        "job_type",
        "area_text",
        "source_channel",
        "status",
        "owner",
        "station_id",
        "revision",
        "updated_at",
    )
    return {k: row[k] for k in fields} | dict(
        display_name=c.person(row["name_token"][-2:]),
        phone_mask=c.mask(row["phone_token"][-2:]),
        intent={"本周": "soon", "待沟通": "ask"}.get(row["start_text"], "later"),
        start_text=row["start_text"],
    )


def examine(row):
    # Suggestions describe missing details only. There is no ranking or hiring decision.
    vehicle = {None: "未确认", True: "有车", False: "暂时无车"}[row["has_ebike"]]
    return dict(
        fields={k: row[k] for k in c.EDITABLE},
        token=row["phone_token"],
        route=row["route"],
        consent_at=row["consent_at"],
        consent_version=row["consent_version"],
        retention_until=row["retention_until"],
        created_at=row["created_at"],
        options=c.FLOW[row["status"]],
        summary=f"意向为{row['area_text']}，{c.JOBS[row['job_type']]}，到岗时间为{row['start_text']}。{row['experience_text']}，车辆情况为{vehicle}。",
        checks=[
            {"label": "工作方式已沟通", "ok": row["job_type"] != "undecided"},
            {"label": "到岗时间已核实", "ok": row["start_text"] != "待沟通"},
            {"label": "车辆情况已填写", "ok": row["has_ebike"] is not None},
            {"label": "健康证明状态已填写", "ok": row["health_cert"] != "unknown"},
        ],
    )


async def profile(db, row):
    item = summary(row) | examine(row)
    item["history"] = [
        dict(r)
        for r in await db.fetch(
            "SELECT actor,operation,details,at FROM activity WHERE candidate_id=$1 ORDER BY seq DESC LIMIT 25",
            row["id"],
        )
    ]
    book = await db.fetchrow(
        "SELECT id,station_id,slot_start FROM booking WHERE candidate_id=$1 AND status='booked'",
        row["id"],
    )
    item["booking"] = dict(book) if book else None
    return item


def km(origin, station):
    lat, lon, x, y = map(math.radians, (*origin, station["lat"], station["lng"]))
    d = math.sin((x - lat) / 2) ** 2 + math.cos(lat) * math.cos(x) * math.sin((y - lon) / 2) ** 2
    return round(12742 * math.asin(min(1, math.sqrt(d))), 2)


async def stations(db, p=None):
    raw = await db.fetch("SELECT * FROM station ORDER BY id")
    rows = await db.fetch(
        "SELECT * FROM slot WHERE slot_start>$1 ORDER BY slot_start", datetime.now(UTC)
    )
    result = []
    for r in raw:
        sid = r["id"]
        available = r["capacity"] - r["used"]
        own = p is not None and p["status"] == "booked" and p["station_id"] == sid
        slots = [
            dict(slot_start=s["slot_start"], remaining=s["capacity"] - s["used"])
            for s in rows
            if (available > 0 or own) and s["station_id"] == sid and s["capacity"] > s["used"]
        ]
        result.append(
            dict(r)
            | dict(
                open_quota=available,
                slots=slots,
                distance_km=km(c.AREAS[p["area_text"]][:2], r) if p is not None else None,
            )
        )
    if p is not None:
        result.sort(
            key=lambda s: (not bool(s["slots"]), s["distance_km"], -s["open_quota"], s["id"])
        )
    return result


async def overview(conn, who, site, status, channel, mine):
    check(
        (site is None or site in c.EDITABLE["station_id"])
        and (status is None or status in c.STATUS)
        and (channel is None or channel in c.CHANNELS),
        422,
        "filter",
        "筛选项不在目录中",
    )
    owner = None if who == "lead" else who
    if mine:
        check(who == "lead" and mine in ("a", "b", "c"))
        owner = mine
    recs = await conn.fetch(
        """SELECT c.*, b.slot_start FROM candidate c LEFT JOIN booking b
       ON b.candidate_id=c.id AND b.status='booked'
       WHERE ($1::text IS NULL OR c.owner=$1) AND ($2::text IS NULL OR c.station_id=$2)
       AND ($3::text IS NULL OR c.status=$3) AND ($4::text IS NULL OR c.source_channel=$4)
       ORDER BY c.updated_at DESC,c.phone_token""",
        owner,
        site,
        status,
        channel,
    )
    return [summary(r) | dict(slot_start=r["slot_start"]) for r in recs]


async def calendar(conn, who, start, end):
    rows = await conn.fetch(
        """SELECT b.id,b.status,b.candidate_id,b.station_id,b.slot_start,c.name_token,c.phone_token,c.owner
        FROM booking b JOIN candidate c ON b.candidate_id=c.id
        WHERE b.slot_start >= $1 AND b.slot_start < $2 AND ($3::text='lead' OR c.owner=$3)
        AND b.status IN ('booked','done') ORDER BY b.slot_start,b.id""",
        start,
        end,
        who,
    )
    return [
        {
            "id": r["id"],
            "status": r["status"],
            "candidate_id": r["candidate_id"],
            "station_id": r["station_id"],
            "slot_start": r["slot_start"],
            "name": c.person(r["name_token"][-2:]),
            "phone_mask": c.mask(r["phone_token"][-2:]),
            "owner": r["owner"],
        }
        for r in rows
    ]


async def delivery_snapshot(conn):
    counts = await conn.fetchrow("""SELECT count(*) AS total,count(*) FILTER(WHERE delivered_at IS NOT NULL) AS delivered,
              count(*) FILTER(WHERE attempts>1) AS retried,(SELECT count(*) FROM inbox) as received FROM outbox""")
    recent = await conn.fetch("""SELECT seq,event,attempts,delivered_at,
              (body IS NOT NULL)AS recorded FROM outbox ORDER BY seq DESC LIMIT 20""")
    return dict(counts) | {"recent": [dict(r) for r in recent]}
