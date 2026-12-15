"""Actual HTTP + disposable PostgreSQL namespace, independent of all demo state."""

import asyncio
import base64
import concurrent.futures
import http.client
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
import unittest
from collections import Counter
from datetime import datetime, timedelta

import asyncpg

from app import catalog, db, events, reservations, sheets

SCHEMA = "intake_test_" + secrets.token_hex(6)


async def query(sql, *args):
    db = await asyncpg.connect(os.environ["DATABASE_URL"], server_settings={"search_path": SCHEMA})
    try:
        return await db.fetch(sql, *args)
    finally:
        await db.close()


def run_sql(*args):
    return asyncio.run(query(*args))


class Contracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            cls.port = sock.getsockname()[1]
            env = dict(
                os.environ,
                INTAKE_SCHEMA=SCHEMA,
                MOCK_IDENTITIES="1",
                INTAKE_APP_PORT=str(cls.port),
                LOCAL_TEST_KEY=events.KEY.hex(),
            )
            cls.server = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "tests.receiver:app",
                    "--fd",
                    str(sock.fileno()),
                    "--no-access-log",
                    "--log-level",
                    "warning",
                ],
                pass_fds=(sock.fileno(),),
                env=env,
            )
        cls.addClassCleanup(cls.shutdown)
        for _ in range(240):
            if cls.server.poll() is not None:
                raise RuntimeError("test server exited")
            try:
                if cls.call("/health")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("test server timed out")
        events.PORT = cls.port
        cls.users = {}
        for key in ("a", "b", "c", "lead"):
            status, payload, _ = cls.call(
                "/mock/staff", body={"account": key}, headers={"X-Demo": "synthetic"}
            )
            if status != 200:
                raise RuntimeError("mock unavailable")
            cls.users[key] = payload["access_token"]

    @classmethod
    def shutdown(cls):
        cls.server.terminate()
        try:
            cls.server.wait(10)
        except subprocess.TimeoutExpired:
            cls.server.kill()
            cls.server.wait()
        if re.fullmatch(r"intake_test_[0-9a-f]{12}", SCHEMA):
            run_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")

    @classmethod
    def call(cls, path, as_user=None, body=None, headers=None, method=None):
        h = dict(headers or {})
        if as_user is not None:
            h["Authorization"] = "Bearer " + cls.users[as_user]
        if body is not None:
            h["Content-Type"] = "application/json"
        c = http.client.HTTPConnection("127.0.0.1", cls.port, timeout=25)
        try:
            c.request(
                method or ("GET" if body is None else "POST"),
                "/api/v1" + path,
                None if body is None else json.dumps(body).encode(),
                h,
            )
            r = c.getresponse()
            raw = r.read()
            parsed = (
                json.loads(raw) if "application/json" in r.headers.get("Content-Type", "") else raw
            )
            return r.status, parsed, r.headers
        finally:
            c.close()

    def get(self, path, as_user="lead", expected=200, body=None, headers=None, method=None):
        status, obj, _ = self.call(path, as_user, body, headers, method)
        self.assertEqual(status, expected, (path, status, str(obj)[:240]))
        if expected >= 400:
            self.assertEqual(set(obj), {"code", "message"})
        return obj

    def setUp(self):
        if not re.fullmatch(r"intake_test_[0-9a-f]{12}", SCHEMA):
            raise RuntimeError()
        self.assertEqual(run_sql("SELECT current_schema() AS name")[0]["name"], SCHEMA)
        run_sql("TRUNCATE activity, inbox, outbox, booking, candidate")
        run_sql("UPDATE station SET used=0,capacity=CASE id WHEN 'D4' THEN 5 ELSE 10 END")
        run_sql("UPDATE slot SET used=0")
        run_sql("UPDATE rotation SET next_index=0")

    def load(self, n=1, route="round_robin", first="complete"):
        rows = [sheets.fixture(i).model_dump() for i in range(n)]
        rows[0]["status"] = first
        return self.get("/leads", body=dict(route=route, rows=rows))["ids"]

    def info(self, cid):
        return self.get("/candidates/" + cid)

    def slot(self, station="D4", index=0):
        tomorrow = (catalog.today() + timedelta(days=1)).isoformat()
        data = next(x for x in self.get("/stations") if x["id"] == station)
        choices = [
            x
            for x in data["slots"]
            if datetime.fromisoformat(x["slot_start"].replace("Z", "+00:00"))
            .astimezone(catalog.ZONE)
            .date()
            .isoformat()
            == tomorrow
        ]
        return {"station_id": station, "slot_start": choices[index]["slot_start"]}

    def book(self, cid, slot=None, expected=200):
        return self.get(
            "/bookings",
            body={
                "candidate_id": cid,
                "revision": self.info(cid)["revision"],
                **(slot or self.slot()),
            },
            expected=expected,
        )

    def move(self, cid, dst, expected=200, reason=None):
        return self.get(
            "/candidates/" + cid + "/status",
            body={"status": dst, "revision": self.info(cid)["revision"], "reason": reason},
            expected=expected,
        )

    def test_01_contract(self):
        self.assertTrue(self.get("/health")["ready"])
        schema = self.get("/openapi.json")
        self.assertIn("/api/v1/bookings/{id}", schema["paths"])
        self.assertTrue(schema["paths"]["/api/v1/candidates"]["get"]["security"])
        self.get("/candidates", None, 401)
        self.get("/candidates?site=A1&site=B2", expected=400)
        self.get(
            "/leads",
            expected=403,
            body={"route": "station", "rows": [sheets.fixture(1).model_dump()]},
            as_user="a",
        )

    def test_02_csv_and_xlsx_same_set(self):
        for kind in ("csv", "xlsx"):
            blob = self.get("/leads/example/" + kind)
            data = dict(
                route="round_robin", format=kind, content_base64=base64.b64encode(blob).decode()
            )
            result = self.get("/leads/import", body=data)
            self.assertEqual(result["received"], 100)
            if kind == "csv":
                self.assertEqual((result["inserted"], result["duplicates"]), (90, 10))
                self.assertEqual(result["assigned"], {"a": 30, "b": 30, "c": 30})
            else:
                self.assertEqual((result["inserted"], result["duplicates"]), (0, 100))
        self.assertEqual(len(self.get("/candidates", "a")), 30)
        self.assertEqual(len(self.get("/candidates")), 90)
        self.assertEqual(self.get("/events")["total"], 180)
        print(
            "CSV + XLSX replay: 100, 90 unique, 10 duplicates, 30/30/30. Second import 0 added.",
            flush=True,
        )

    def test_03_each_assignment_rule(self):
        ids = self.load(4, "area")
        self.assertEqual([self.info(k)["owner"] for k in ids], list("abca"))
        rows = [sheets.fixture(i).model_dump() for i in [3, 5, 7]]
        r = self.get("/leads", body=dict(rows=rows, route="station"))
        self.assertEqual(r["assigned"], {"a": 1, "c": 1})
        p = self.info(ids[0])
        self.assertEqual(p["status"], "complete")
        self.assertEqual(p["route"], "area")
        self.get("/candidates/" + ids[0], "b", 404)
        via_station = self.get("/candidates?site=A1&owner=a")
        self.assertEqual([person["id"] for person in via_station], [r["ids"][0]])
        self.assertEqual(self.get("/candidates?site=D4&owner=a"), [])
        self.assertEqual(self.info(ids[3])["route"], "area")
        self.assertTrue(self.get("/candidates?status=complete&owner=a&channel=scan"))

    def test_04_validation(self):
        for kind, bad in [
            ("xlsx", b"not an xlsx"),
            ("csv", sheets.render("csv") + b"raw_value_only\n"),
        ]:
            e = self.get(
                "/leads/import",
                expected=422,
                body=dict(route="area", format=kind, content_base64=base64.b64encode(bad).decode()),
            )
            self.assertNotIn("raw_value_only", str(e))
        self.assertEqual(self.get("/candidates"), [])
        self.assertEqual(self.get("/events")["total"], 0)

    def test_05_flow_table_all_pairs(self):
        # Independent oracle. All 64 state pairs, self loops and terminal rows included.
        allowed = {
            "new": {"collecting", "rejected", "handoff"},
            "collecting": {"complete", "rejected", "handoff"},
            "complete": {"booked", "rejected", "handoff"},
            "booked": {"interviewed", "complete", "rejected", "handoff"},
            "interviewed": {"hired", "rejected", "handoff"},
            "hired": set(),
            "rejected": set(),
            "handoff": {"collecting", "complete", "rejected"},
        }
        self.assertEqual(set(catalog.STATUS), set(allowed))
        self.assertEqual(len(allowed), 8)
        for src in allowed:
            for dst in allowed:
                self.assertEqual(reservations.transition(src, dst), dst in allowed[src], (src, dst))
        print("State matrix: checked 64/64 pairs.", flush=True)

    def test_06_interview_requires_confirmation(self):
        cid = self.load(first="new")[0]
        self.move(cid, "hired", 409)
        self.book(cid, expected=409)
        self.move(cid, "collecting")
        self.move(cid, "complete")
        self.move(cid, "booked", 409)
        booked = self.book(cid)
        self.move(cid, "complete", 409)
        self.move(cid, "interviewed")
        self.move(cid, "hired")
        self.move(cid, "rejected", 409, reason=catalog.REASONS[0])
        day = (
            datetime.fromisoformat(booked["slot_start"].replace("Z", "+00:00"))
            .astimezone(catalog.ZONE)
            .date()
        )
        for span in ["day", "week"]:
            item = self.get(f"/schedule?start={day}&span={span}")[0]
            self.assertEqual(item["status"], "done")
            self.assertEqual(item["candidate_id"], cid)
        self.assertEqual(self.get("/schedule?start=" + str(day), "b"), [])

    def test_07_audit_and_single_view(self):
        who = self.load()[0]
        p = self.info(who)
        token = p["token"]
        self.assertEqual(p["phone_mask"], "120****0100")
        real = catalog.number(0)
        self.assertNotIn(real, json.dumps(self.get("/candidates")))
        self.assertNotIn(real, json.dumps(p))
        self.get("/vault/detokenize", "a", 422, {"token": token, "reason": ""})
        self.get("/vault/detokenize", "b", 403, {"token": token, "reason": catalog.CONTACT[1]})
        status, res, headers = self.call(
            "/vault/detokenize", "a", {"token": token, "reason": catalog.CONTACT[0]}
        )
        self.assertEqual((status, res["value"], headers["Cache-Control"]), (200, real, "no-store"))
        body = dict(changes={"job_type": "parttime"}, revision=1)
        self.get("/candidates/" + who, "a", body=body, method="PATCH")
        self.get("/candidates/" + who, "a", 409, body=body, method="PATCH")
        history = self.info(who)["history"]
        self.assertEqual(
            history[0]["details"]["changes"]["job_type"],
            {"before": "fulltime", "after": "parttime"},
        )
        self.assertEqual(history[1]["details"]["reason"], catalog.CONTACT[0])
        self.assertNotIn(real, json.dumps(history))
        self.move(who, "rejected", 422)
        self.move(who, "rejected", 422, reason="  ")
        self.move(who, "rejected", reason=catalog.REASONS[0])
        self.get("/vault/detokenize", "a", 403, {"token": token, "reason": catalog.CONTACT[1]})

    def test_08_throughput(self):
        ids = self.load(50)
        target = self.slot("D4")
        gate = threading.Barrier(50, timeout=18)

        def request(cid):
            gate.wait()
            status, data, _ = self.call(
                "/bookings", "lead", dict(candidate_id=cid, revision=1, **target)
            )
            if status != 200:
                self.assertEqual(data.get("code"), "full")
            return status

        with concurrent.futures.ThreadPoolExecutor(max_workers=50) as pool:
            counts = Counter(pool.map(request, ids))
        self.assertEqual(counts, {200: 5, 409: 45})
        values = run_sql("""SELECT (SELECT used FROM station WHERE id='D4') AS station,
          (SELECT sum(used) FROM slot WHERE station_id='D4') AS slots,
          (SELECT count(*) FROM booking WHERE status='booked') AS bookings,
          (SELECT count(*) FROM candidate WHERE status='booked') AS people,
          (SELECT count(*) FROM outbox WHERE event='booking.created') AS signals""")[0]
        self.assertEqual(list(values), [5] * 5)
        print(
            "50 HTTP clients, 5 seats. Accepted 5, full 45. SQL: station = slots = bookings = people = booking.created = 5.",
            flush=True,
        )
        self.get("/stations/D4", expected=409, body={"expected": 5, "capacity": 4}, method="PATCH")
        item = self.get("/stations/D4", body={"expected": 5, "capacity": 8}, method="PATCH")
        self.assertEqual(item["open_quota"], 3)
        self.get("/stations/D4", "a", 403, body={"expected": 8, "capacity": 9}, method="PATCH")

    def test_09_atomic_reschedule_and_cancel(self):
        cid = self.load()[0]
        old = self.book(cid)
        new = self.slot("A1")
        self.get("/stations/A1", body=dict(capacity=0, expected=10), method="PATCH")
        path = "/bookings/" + old["id"]
        self.get(path, expected=409, body=dict(revision=2, **new), method="PATCH")
        self.assertEqual(self.info(cid)["booking"]["id"], old["id"])
        self.assertEqual(self.info(cid)["revision"], 2)
        self.get("/stations/A1", body=dict(capacity=10, expected=0), method="PATCH")
        booked = self.get(path, body=dict(revision=2, **new), method="PATCH")
        self.get(path + "/cancel", expected=409, body={"revision": 3})
        shift = self.get(
            "/bookings/" + booked["id"], body=dict(revision=3, **self.slot("A1", 1)), method="PATCH"
        )
        self.assertEqual(sum(x["used"] for x in self.get("/stations")), 1)
        self.get("/bookings/" + shift["id"] + "/cancel", body={"revision": 4})
        self.assertEqual(self.info(cid)["status"], "complete")
        self.assertEqual(sum(x["used"] for x in self.get("/stations")), 0)
        self.assertEqual(run_sql("SELECT sum(used) FROM slot")[0][0], 0)

    def test_10_outbox_and_retry(self):
        cid = self.load()[0]
        self.book(cid)
        self.move(cid, "handoff")
        rows = run_sql("SELECT event,body FROM outbox ORDER BY seq")
        self.assertEqual(set(x["event"] for x in rows), set(catalog.EVENTS))
        self.assertEqual(len(rows), 6)
        self.assertNotIn(b"demo_p", b"".join(x["body"] for x in rows))

        async def exercise():
            pool = await asyncpg.create_pool(
                os.environ["DATABASE_URL"],
                min_size=1,
                max_size=2,
                init=db.codecs,
                server_settings={"search_path": SCHEMA},
            )
            try:

                def lost_ack(body):
                    if not events.deliver(body):
                        raise AssertionError("receiver unavailable")
                    return False

                self.assertTrue(await events.dispatch(pool, send=lost_ack))
                first = await pool.fetchrow(
                    "SELECT attempts,delivered_at,next_try>now() AS later FROM outbox ORDER BY seq LIMIT 1"
                )
                self.assertEqual(tuple(first), (1, None, True))
                self.assertEqual(await pool.fetchval("SELECT count(*) FROM inbox"), 1)
                await pool.execute(
                    "UPDATE outbox SET next_try=clock_timestamp()-interval '2 seconds'"
                )
                for _ in range(len(rows)):
                    self.assertTrue(await events.dispatch(pool))
                self.assertFalse(await events.dispatch(pool))
            finally:
                await pool.close()

        asyncio.run(exercise())
        snapshot = self.get("/events")
        self.assertEqual(
            [snapshot[k] for k in ("total", "delivered", "received", "retried")], [6, 6, 6, 1]
        )
        self.assertTrue(events.deliver(rows[0]["body"]))
        self.assertEqual(self.get("/events")["received"], 6)
        self.get(
            "/mock/events",
            None,
            401,
            body=json.loads(rows[0]["body"]),
            headers={"X-Sent-At": str(int(time.time())), "X-Signature": "not-signed"},
        )
        print(
            "HMAC loopback HTTP, first acknowledgement lost: 6 delivered, 6 distinct receipts, 1 retried.",
            flush=True,
        )

    def test_11_location(self):
        cid = self.load()[0]
        sites = self.get("/stations?candidate_id=" + cid)
        self.assertEqual(sites[0]["id"], "A1")
        self.assertEqual([x["distance_km"] for x in sites], sorted(x["distance_km"] for x in sites))
        self.assertTrue(all(s["slots"] for s in sites))
        self.get("/stations?candidate_id=" + cid, "b", 404)

    def test_12_last_slot_and_same_station(self):
        # Site is full, but moving a reservation within it needs no second seat.
        first, second = self.load(2)
        slot = self.slot()
        alternate = self.slot("D4", 1)
        self.get("/stations/D4", method="PATCH", body={"capacity": 1, "expected": 5})
        booking = self.book(first, slot)
        self.book(second, alternate, 409)
        self.assertEqual(
            next(
                s["slots"] for s in self.get("/stations?candidate_id=" + second) if s["id"] == "D4"
            ),
            [],
        )
        self.assertTrue(
            next(s["slots"] for s in self.get("/stations?candidate_id=" + first) if s["id"] == "D4")
        )
        self.get("/bookings/" + booking["id"], body=dict(revision=2, **alternate), method="PATCH")
        self.assertEqual(run_sql("SELECT used FROM station WHERE id='D4'")[0][0], 1)
        self.assertEqual(run_sql("SELECT sum(used) FROM slot")[0][0], 1)
        self.move(first, "handoff")
        self.assertEqual(run_sql("SELECT sum(used) FROM slot")[0][0], 0)
        self.book(second, alternate)

    def test_13_double_click_and_stale_cancel(self):
        cid = self.load()[0]
        slot = self.slot()
        gate = threading.Barrier(8, timeout=12)

        def hit(_):
            gate.wait()
            return self.call("/bookings", "lead", dict(candidate_id=cid, revision=1, **slot))[:2]

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(hit, range(8)))
        self.assertEqual(Counter(x for x, _ in results), {200: 1, 409: 7})
        self.assertTrue(all(d["code"] == "changed" for x, d in results if x == 409))
        b = self.info(cid)["booking"]
        self.get("/bookings/" + b["id"] + "/cancel", body=dict(revision=1), expected=409)
        self.assertEqual(self.info(cid)["booking"], b)
        self.assertEqual(
            run_sql("SELECT count(*) FROM outbox WHERE event='booking.created'")[0][0], 1
        )

    def test_14_archive_and_event_trace(self):
        cid = self.load(first="new")[0]
        self.move(cid, "collecting")
        self.move(cid, "handoff")
        self.move(cid, "complete")
        self.book(cid)
        self.move(cid, "rejected", reason=catalog.REASONS[0])
        self.assertIsNone(self.info(cid)["booking"])
        token = self.info(cid)["token"]
        self.get(
            "/vault/detokenize", body=dict(reason=catalog.CONTACT[0], token=token), expected=403
        )
        self.get(
            "/candidates/" + cid,
            body=dict(revision=6, changes={"job_type": "undecided"}),
            method="PATCH",
            expected=409,
        )
        trace = [json.loads(x["body"]) for x in run_sql("SELECT body FROM outbox ORDER BY seq")]
        self.assertEqual(
            [(x["revision"], x["event"]) for x in trace],
            [
                (1, "candidate.created"),
                (2, "candidate.updated"),
                (3, "handoff.requested"),
                (4, "candidate.completed"),
                (5, "candidate.updated"),
                (5, "booking.created"),
                (6, "candidate.updated"),
                (6, "booking.cancelled"),
            ],
        )
        self.assertEqual(len({x["event_id"] for x in trace}), 8)
        self.assertEqual(trace[5]["booking_id"], trace[-1]["booking_id"])
        self.assertNotIn(token, str(trace))
        self.assertEqual(sum(x["used"] for x in self.get("/stations")), 0)

    def test_15_all_http_state_pairs(self):
        # Exercise every pair with real database fixtures. Two transitions use
        # their dedicated booking endpoints rather than the generic status path.
        rows = [sheets.fixture(i).model_dump() | {"status": "new"} for i in range(64)]
        ids = iter(self.get("/leads", body=dict(route="round_robin", rows=rows))["ids"])
        routes = {
            "new": [],
            "collecting": ["collecting"],
            "complete": ["collecting", "complete"],
            "handoff": ["handoff"],
            "booked": ["collecting", "complete", "booked"],
            "interviewed": ["collecting", "complete", "booked", "interviewed"],
            "hired": ["collecting", "complete", "booked", "interviewed", "hired"],
            "rejected": ["rejected"],
        }
        for src, route in routes.items():
            for dst in routes:
                cid = next(ids)

                def step(cmd, expected=200, cid=cid):
                    state = self.info(cid)
                    if cmd == "booked":
                        # Use a fresh remaining slot before each booking attempt.
                        stations = self.get("/stations")
                        chosen = next(s for s in stations if s["open_quota"] and s["slots"])
                        return self.book(
                            cid,
                            dict(
                                station_id=chosen["id"], slot_start=chosen["slots"][0]["slot_start"]
                            ),
                            expected,
                        )
                    if state["status"] == "booked" and cmd == "complete":
                        return self.get(
                            "/bookings/" + state["booking"]["id"] + "/cancel",
                            body=dict(revision=state["revision"]),
                            expected=expected,
                        )
                    return self.move(
                        cid, cmd, expected, reason=catalog.REASONS[0] if cmd == "rejected" else None
                    )

                for cmd in route:
                    step(cmd)
                start = self.info(cid)
                self.assertEqual(start["status"], src)
                ok = dst in catalog.FLOW[src]
                step(dst, 200 if ok else 409)
                end = self.info(cid)
                self.assertEqual(
                    (end["status"], end["revision"]),
                    (dst if ok else src, start["revision"] + int(ok)),
                )
                if not ok:
                    self.assertEqual(start, end)
        print("64 HTTP transitions checked against durable state and versions.", flush=True)
