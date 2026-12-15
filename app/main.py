"""Interview appointment workbench. Synthetic leads only."""

import asyncio
import os
import re
import secrets
from contextlib import asynccontextmanager, suppress
from datetime import date, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID

import valkey.asyncio as valkey
from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException
from valkey.exceptions import ValkeyError

from . import catalog as c
from . import db, events, sheets, views
from . import reservations as books
from . import responses as view
from .identity import Failure, actor, check, issue
from .models import (
    Access,
    Batch,
    Book,
    Booking,
    Edit,
    Imported,
    MockLogin,
    Move,
    Quota,
    Select,
    Upload,
    Version,
)

STATIC = Path(__file__).parent / "static"
V1 = "/api/v1"


@asynccontextmanager
async def lifetime(app):
    if os.getenv("MODEL_MODE", "disabled") != "disabled":
        raise RuntimeError("Models unavailable in this local demo")
    pool = await db.start()
    app.state.pool = pool
    app.state.cache = valkey.from_url(
        os.environ["VALKEY_URL"], socket_timeout=0.8, socket_connect_timeout=0.8
    )
    app.state.cache_key = "intake:" + db.SCHEMA + ":" + secrets.token_hex(8)
    worker = asyncio.create_task(events.relay(pool)) if not db.IS_TEST else None
    try:
        yield
    finally:
        if worker:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
        await app.state.cache.aclose()
        await pool.close()


class Error(BaseModel):
    code: str
    message: str


def failure(status, code, message):
    return JSONResponse({"code": code, "message": message}, status_code=status)


app = FastAPI(
    title="到站 · 面试工作台",
    version="1.0.0",
    lifespan=lifetime,
    openapi_url=V1 + "/openapi.json",
    docs_url=None,
    redoc_url=None,
    responses={n: {"model": Error} for n in (400, 401, 403, 404, 409, 413, 422, 500, 503)},
)
app.include_router(events.router)


@app.middleware("http")
async def boundaries(request: Request, call_next):
    # Only the demo runs on localhost. Never accept ambient cookies or CORS.
    host = request.headers.get("host", "")
    origin = request.headers.get("origin")
    if not re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(:[0-9]{1,5})?", host, re.I):
        return failure(400, "host", "仅限本机演示")
    if origin and origin not in ("http://" + host, "https://" + host):
        return failure(403, "origin", "请在当前站点操作")
    if len(request.scope["query_string"]) > 1024 or len(set(request.query_params)) != len(
        request.query_params.multi_items()
    ):
        return failure(400, "query", "查询条件有误")
    if request.method in ("POST", "PATCH", "PUT", "DELETE"):
        length = request.headers.get("content-length", "")
        if (
            not length.isdigit()
            or len(length) > 7
            or int(length) > 1024000
            or "transfer-encoding" in request.headers
        ):
            return failure(413, "size", "请使用小于 1 MB 的 JSON")
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        }
    )
    return response


@app.exception_handler(Failure)
async def fail(_, exc):
    return failure(exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def invalid(_, exc):
    return failure(422, "invalid", "请检查必填项、模拟选项及操作版本")


@app.exception_handler(HTTPException)
async def framework_error(_, exc):
    return failure(exc.status_code, "request", "无法处理该请求")


@app.exception_handler(Exception)
async def internal(_, exc):
    return failure(500, "internal", "暂时无法完成，请稍后重试")


@app.get(V1 + "/health", summary="服务健康检查")
async def health(request: Request) -> view.Ready:
    async with request.app.state.pool.acquire() as conn:
        ready = await conn.fetchval("SELECT EXISTS(SELECT 1 FROM station)")
    check(ready, 503, "loading", "准备中")
    return {"ready": True, "synthetic": True}


@app.post(V1 + "/mock/staff", summary="任务 5 本机演示身份签发")
async def login(
    input: MockLogin,
    x_demo: str | None = Header(default=None, description="本地演示请传 synthetic"),
) -> view.Ticket:
    check(
        os.getenv("MOCK_IDENTITIES") == "1" and x_demo == "synthetic",
        403,
        "disabled",
        "模拟登录不可用",
    )
    return {"access_token": issue(input.account), "token_type": "bearer", "expires_in": 3600}


@app.get(V1 + "/catalog", summary="工作台选项、当前身份与水印")
async def catalog(who=Depends(actor)) -> view.Catalog:
    return dict(
        self=who,
        staff=c.SLOTS,
        fields=c.EDITABLE,
        labels=c.LABELS,
        stations=c.EDITABLE["station_id"],
        states=c.STATUS,
        channels=c.CHANNELS,
        reasons=c.REASONS,
        contact=c.CONTACT,
        intent=c.INTENT,
        day=c.today(),
    )


@app.get(
    V1 + "/leads/example/{kind}",
    summary="下载可重复导入的百行模板",
    response_class=Response,
    responses={
        200: {
            "description": "合成样例文件",
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in (
                    "text/csv",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        }
    },
)
async def sample(kind: Literal["csv", "xlsx"], request: Request, who=Depends(actor)):
    check(who == "lead")
    blob = None
    key = request.app.state.cache_key + ":" + kind
    with suppress(ValkeyError, OSError, TimeoutError):
        blob = await request.app.state.cache.get(key)
    if not blob:
        blob = sheets.render(kind)
        with suppress(ValkeyError, OSError, TimeoutError):
            await request.app.state.cache.set(key, blob, ex=1200)
    mime = (
        "text/csv"
        if kind == "csv"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    return Response(
        blob,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="leads.{kind}"'},
    )


@app.post(V1 + "/leads", summary="导入结构化模拟线索")
async def leads(data: Batch, request: Request, who=Depends(actor)) -> Imported:
    check(who == "lead")
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        return await db.import_rows(conn, who, data.route, data.rows)


@app.post(V1 + "/leads/import", summary="校验完整文件后事务导入")
async def upload(data: Upload, request: Request, who=Depends(actor)) -> Imported:
    check(who == "lead")
    leads = await asyncio.to_thread(sheets.parse, data)
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        return await db.import_rows(conn, who, data.route, leads)


@app.get(V1 + "/candidates", summary="按站点、状态、渠道及负责人筛选")
async def candidates(
    request: Request,
    site: str | None = None,
    status: str | None = None,
    channel: str | None = None,
    owner: str | None = None,
    who=Depends(actor),
) -> list[view.Entry]:
    async with request.app.state.pool.acquire() as conn:
        return await views.overview(conn, who, site, status, channel, owner)


@app.get(V1 + "/candidates/{id}", summary="模拟档案、修改记录与待核实项")
async def detail(id: UUID, request: Request, who=Depends(actor)) -> view.Profile:
    async with (
        request.app.state.pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        return await views.profile(conn, await db.person(conn, who, id))


@app.patch(V1 + "/candidates/{id}", summary="按版本更正档案，前后值留痕")
async def edit(id: UUID, data: Edit, request: Request, who=Depends(actor)) -> view.Summary:
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        p = await db.person(conn, who, id, data.revision)
        return views.summary(await db.update_profile(conn, who, p, data.changes))


@app.post(V1 + "/candidates/{id}/status", summary="由专员确认状态或转交人工")
async def move(id: UUID, data: Move, request: Request, who=Depends(actor)) -> view.Summary:
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        p = await db.person(conn, who, id, data.revision)
        return views.summary(await books.finish(conn, who, p, data.status, data.reason))


@app.post(V1 + "/vault/detokenize", summary="模拟保险箱，仅授权专员填写理由后显示一次")
async def reveal(data: Access, request: Request, who=Depends(actor)) -> view.Contact:
    check(data.reason in c.CONTACT, 422, "reason", "请选择查看理由")
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "SELECT id,status FROM candidate WHERE phone_token=$1 AND ($2::text='lead' OR owner=$2)",
            data.token,
            who,
        )
        check(row is not None and row["status"] not in ("hired", "rejected"))
        await db.audit(conn, who, "contact", row["id"], reason=data.reason)
        return {"value": c.number(data.token[-2:]), "visible_seconds": 12}


@app.get(V1 + "/stations", summary="名额与可约时间，按模拟街道距离和余量推荐")
async def sites(
    request: Request, candidate_id: UUID | None = None, who=Depends(actor)
) -> list[view.Station]:
    async with (
        request.app.state.pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        p = await db.person(conn, who, candidate_id) if candidate_id else None
        return await views.stations(conn, p)


@app.patch(V1 + "/stations/{id}", summary="主管调整名额，不能低于当前占用")
async def quota(id: str, data: Quota, request: Request, who=Depends(actor)) -> view.Pool:
    check(who == "lead")
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        r = await conn.fetchrow(
            """UPDATE station SET capacity=$2 WHERE id=$1 AND used<=$2 AND capacity=$3
            RETURNING id,capacity,used,capacity-used AS open_quota""",
            id,
            data.capacity,
            data.expected,
        )
        check(r is not None, 409, "capacity", "名额已变更或低于已占用的数量")
        await db.audit(conn, who, "quota", station=id, before=data.expected, after=data.capacity)
        return dict(r)


@app.post(V1 + "/bookings", summary="预约并占用站点与时段名额")
async def book(data: Book, request: Request, who=Depends(actor)) -> Booking:
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        p = await db.person(conn, who, data.candidate_id, data.revision)
        return dict(await books.reserve(conn, who, p, data.station_id, data.slot_start))


async def booking_person(conn, who, bid, revision):
    cid = await conn.fetchval("SELECT candidate_id FROM booking WHERE id=$1", bid)
    check(cid is not None, 404, "not_found", "未找到预约")
    return await db.person(conn, who, cid, revision)


@app.patch(V1 + "/bookings/{id}", summary="原子改约，目标满时保留原位")
async def reschedule(id: UUID, data: Select, request: Request, who=Depends(actor)) -> Booking:
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        p = await booking_person(conn, who, id, data.revision)
        return dict(await books.reschedule(conn, who, p, id, data.station_id, data.slot_start))


@app.post(V1 + "/bookings/{id}/cancel", summary="取消预约，同时恢复名额")
async def cancel(id: UUID, data: Version, request: Request, who=Depends(actor)) -> view.Summary:
    async with request.app.state.pool.acquire() as conn, conn.transaction():
        p = await booking_person(conn, who, id, data.revision)
        return views.summary(await books.finish(conn, who, p, "complete", bid=id))


@app.get(V1 + "/schedule", summary="按北京时间查询一天或七天")
async def schedule(
    request: Request, start: date, span: Literal["day", "week"] = "day", who=Depends(actor)
) -> list[view.Scheduled]:
    from datetime import datetime, time

    check(2000 <= start.year <= 2100, 422, "date", "日期超出示例范围")
    point = datetime.combine(start, time.min, c.ZONE)
    async with request.app.state.pool.acquire() as conn:
        return await views.calendar(
            conn, who, point, point + timedelta(days=1 if span == "day" else 7)
        )


@app.get(V1 + "/events", summary="查看推送计数与重试状态")
async def delivery(request: Request, who=Depends(actor)) -> view.Outbox:
    check(who == "lead")
    async with request.app.state.pool.acquire() as conn:
        return await views.delivery_snapshot(conn)


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/assets", StaticFiles(directory=STATIC), name="assets")
