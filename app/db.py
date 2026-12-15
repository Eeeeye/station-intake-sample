"""Transactional lead intake. The demo only accepts enumerated synthetic fixtures."""

import json
import os
import re
from collections import Counter
from datetime import datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg

from .catalog import AREAS, EDITABLE, SITES, ZONE, today
from .events import emit
from .identity import check
from .models import Imported
from .sheets import fixture

SCHEMA = os.getenv("INTAKE_SCHEMA", "intake")
if not re.fullmatch(r"intake(?:_test_[0-9a-f]{12})?", SCHEMA):
    raise ValueError("unexpected namespace")
IS_TEST = SCHEMA.startswith("intake_test_")
SQL = (Path(__file__).parent / "sql" / "schema.sql").read_text()


async def codecs(db):
    await db.set_type_codec("jsonb", schema="pg_catalog", encoder=json.dumps, decoder=json.loads)


async def audit(db, who, operation, candidate_id=None, **details):
    await db.execute(
        "INSERT INTO activity(actor,operation,candidate_id,details) VALUES($1,$2,$3,$4)",
        who,
        operation,
        candidate_id,
        details,
    )


async def import_rows(db, who, route, rows):
    check(who == "lead")
    # Serialise the cursor update with the batch. A duplicate cannot consume a turn.
    cursor = await db.fetchval("SELECT next_index FROM rotation WHERE singleton FOR UPDATE")
    team = {x["id"]: x["owner"] for x in await db.fetch("SELECT id,owner FROM station")}
    tally = Counter()
    ids = []
    for r in rows:
        assigned = {
            "station": team[r.station_id],
            "area": AREAS[r.area_text][2],
            "round_robin": "abc"[cursor % 3],
        }[route]
        person = await db.fetchrow(
            """INSERT INTO candidate(id,name_token,phone_token,birth_ym,area_text,job_type,has_ebike,
            start_text,experience_text,health_cert,source_channel,station_id,owner,route,status,consent_version,consent_at,retention_until)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,'mock-v1',now(),now()+interval '30 days')
            ON CONFLICT(phone_token) DO NOTHING RETURNING id,status,revision""",
            uuid4(),
            r.name_token,
            r.phone_token,
            r.birth_ym,
            r.area_text,
            r.job_type,
            r.has_ebike,
            r.start_text,
            r.experience_text,
            r.health_cert,
            r.source_channel,
            r.station_id,
            assigned,
            route,
            r.status,
        )
        if person is None:
            continue
        if route == "round_robin":
            cursor += 1
        tally[assigned] += 1
        ids.append(person["id"])
        await emit(db, "candidate.created", person)
        if person["status"] == "complete":
            await emit(db, "candidate.completed", person)
        await audit(
            db, who, "import", person["id"], assignment=route, owner=assigned, status=r.status
        )
    if route == "round_robin":
        await db.execute("UPDATE rotation SET next_index=$1 WHERE singleton", cursor % 3)
    return Imported(
        received=len(rows),
        inserted=len(ids),
        duplicates=len(rows) - len(ids),
        assigned=dict(tally),
        ids=ids,
    )


async def populate(conn):
    await conn.executemany(
        """INSERT INTO station(id,name,lat,lng,capacity,owner)
        VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING""",
        SITES,
    )
    await conn.executemany(
        """INSERT INTO slot(station_id,slot_start,capacity)
        VALUES($1,$2,$3) ON CONFLICT DO NOTHING""",
        [
            (s[0], datetime.combine(today() + timedelta(days=d), time(h, m), ZONE), cap)
            for s in SITES
            for d in range(0, 9)
            for h, m, cap in ((9, 30, 5), (11, 0, 3), (14, 30, 3), (16, 0, 3))
        ],
    )
    if not IS_TEST and not await conn.fetchval("SELECT EXISTS(SELECT 1 FROM candidate)"):
        from .reservations import reserve

        leads = [fixture(i) for i in range(90, 100)]
        leads[-1].status = "new"
        inserted = await import_rows(conn, "lead", "area", leads)
        for i in [1, 2, 4]:
            row = await conn.fetchrow(
                "SELECT * FROM candidate WHERE id=$1 FOR UPDATE", inserted.ids[i]
            )
            when = datetime.combine(today() + timedelta(days=1 + i // 3), time(9, 30), ZONE)
            await reserve(conn, "lead", row, leads[i].station_id, when)


async def start():
    url = os.environ["DATABASE_URL"]
    admin = await asyncpg.connect(url)
    try:
        async with admin.transaction():
            await admin.execute("SELECT pg_advisory_xact_lock(8119063)")
            await admin.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
            await admin.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    finally:
        await admin.close()
    pool = await asyncpg.create_pool(
        url,
        min_size=2,
        max_size=14,
        init=codecs,
        server_settings={"search_path": SCHEMA, "timezone": "UTC"},
        command_timeout=18,
    )
    try:
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext(current_schema()))")
            await conn.execute(SQL)
            await populate(conn)
        return pool
    except BaseException:
        await pool.close()
        raise


async def person(conn, who, pid, revision=None):
    sql = "SELECT * FROM candidate WHERE id=$1 AND ($2::text='lead' OR owner=$2)"
    row = await conn.fetchrow(sql + (" FOR UPDATE" if revision is not None else ""), pid, who)
    check(row is not None, 404, "not_found", "当前范围内未找到该线索")
    if revision is not None:
        check(revision == row["revision"], 409, "changed", "记录已有更新，请重新打开")
    return row


async def update_profile(conn, who, p, changes):
    check(p["status"] not in ("rejected", "hired"), 409, "closed", "已归档的档案不能再修改")
    diff = {}
    for name, raw in changes.items():
        check(name in EDITABLE and raw in EDITABLE[name], 422, "field", "请选择允许的值")
        val = {"yes": True, "no": False, "unknown": None}[raw] if name == "has_ebike" else raw
        if val != p[name]:
            diff[name] = {"before": p[name], "after": val}
    check(diff, 422, "empty", "资料没有变化")
    check(
        "station_id" not in diff or p["status"] not in ("booked", "interviewed"),
        409,
        "booked",
        "请使用改约更换站点",
    )
    # Column names come only from EDITABLE, values are parameterised.
    assignments = ",".join(f"{k}=${i}" for i, k in enumerate(diff, start=2))
    row = await conn.fetchrow(
        f"UPDATE candidate SET {assignments},updated_at=clock_timestamp(),revision=revision+1 WHERE id=$1 RETURNING *",
        p["id"],
        *(r["after"] for r in diff.values()),
    )
    await audit(conn, who, "edit", p["id"], changes=diff)
    await emit(conn, "candidate.updated", row)
    return row
