"""Private, noncommercial synthetic capability demonstration.

A browser's elapsed time is not an attestation of hardware. The fixed workload is
only a demonstration of a bounded result/lease protocol and fictional game
capacity tiers. There is no user/customer code, mining, GPU or actual payment.
"""
from __future__ import annotations

import secrets
import sqlite3
import time
from contextlib import contextmanager
from typing import Callable, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

POLICY = "synthetic-v1"
# One fixed, small arithmetic workload, not a production benchmark.
ITERATIONS = 1_000_000
TTL_SECONDS = 30
LEASE_COOLDOWN_SECONDS = 2
MAX_CP_PER_SESSION = 20
MAX_RESULT = 2**32 - 1
BASE_TIER = "BASE"
BASE_BONUS = 0.0


def lcg_answer(seed: int, iterations: int) -> int:
    """Fixed unsigned 32-bit recurrence, identical to browser Math.imul version."""
    result = seed & MAX_RESULT
    for _ in range(iterations):
        result = (result * 1664525 + 1013904223) & MAX_RESULT
    return result


def demo_capacity(platform: str, elapsed_ms: int) -> tuple[str, float]:
    """A deliberately capped, UNTRUSTED client time-based demonstration.

    Timings include only work slices, not scheduler wait. Never use these scores
    for payments, hardware attestation, or production competitive ranking.
    """
    if platform != "desktop":
        return "MOBILE_DEMO", 0.10
    if elapsed_ms <= 6:
        return "DESKTOP_HIGH_DEMO", 0.50
    if elapsed_ms <= 20:
        return "DESKTOP_MID_DEMO", 0.25
    return "DESKTOP_LOW_DEMO", 0.10


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ConsentBody(StrictBody):
    accepted: bool
    policy_version: Literal["synthetic-v1"]


class LeaseBody(StrictBody):
    epoch: int = Field(ge=0, le=2**53 - 1)


class SubmitBody(LeaseBody):
    lease_id: str = Field(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    iterations: int = Field(ge=1, le=ITERATIONS)
    result_uint32: int = Field(ge=0, le=MAX_RESULT)
    elapsed_ms: int = Field(ge=1, le=TTL_SECONDS * 1000)


class CancelBody(LeaseBody):
    lease_id: str = Field(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS demo_compute_consent (
        session_id TEXT PRIMARY KEY,
        epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch>=0),
        accepted INTEGER NOT NULL DEFAULT 0 CHECK(accepted IN(0,1)),
        updated_at REAL NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS demo_compute_leases (
        lease_id TEXT PRIMARY KEY,
        session_id TEXT NOT NULL,
        player_id TEXT NOT NULL,
        epoch INTEGER NOT NULL,
        template TEXT NOT NULL CHECK(template='synthetic-v1'),
        seed INTEGER NOT NULL CHECK(seed BETWEEN 0 AND 4294967295),
        iterations INTEGER NOT NULL CHECK(iterations=1000000),
        issued_at REAL NOT NULL,
        expires_at REAL NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending','verified','cancelled','expired','rejected')),
        result_uint32 INTEGER,
        elapsed_ms INTEGER,
        tier TEXT,
        bonus REAL CHECK(bonus IS NULL OR bonus BETWEEN 0 AND .5)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS demo_compute_one_pending
        ON demo_compute_leases(session_id) WHERE status='pending'""",
    """CREATE INDEX IF NOT EXISTS demo_compute_session_idx
        ON demo_compute_leases(session_id,issued_at)""",
    """CREATE TABLE IF NOT EXISTS demo_compute_cp_ledger (
        lease_id TEXT PRIMARY KEY REFERENCES demo_compute_leases(lease_id),
        session_id TEXT NOT NULL,
        player_id TEXT NOT NULL,
        delta INTEGER NOT NULL CHECK(delta=1),
        verified_at REAL NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS demo_compute_profiles (
        player_id TEXT PRIMARY KEY,
        tier TEXT NOT NULL,
        bonus REAL NOT NULL CHECK(bonus BETWEEN 0 AND .5),
        verified_at REAL NOT NULL
    )""",
)


def init_schema(conn: sqlite3.Connection) -> None:
    # Avoid executescript's implicit COMMIT, especially if called in caller tx.
    for sql in SCHEMA:
        conn.execute(sql)


def revoke_session(conn: sqlite3.Connection, session_id: str) -> None:
    """Idempotent helper callable within backend logout transaction.

    It deliberately does not commit or close the caller's connection.
    A previously verified demo capability remains a historical game bonus,
    but no data is processed after revocation.
    """
    init_schema(conn)
    conn.execute(
        "UPDATE demo_compute_consent SET accepted=0, epoch=epoch+1, updated_at=? "
        "WHERE session_id=? AND accepted=1", (time.time(), session_id))
    conn.execute(
        "UPDATE demo_compute_leases SET status='cancelled' WHERE session_id=? AND status='pending'",
        (session_id,))


def _record(conn: sqlite3.Connection, session_id: str, now: float) -> sqlite3.Row:
    conn.execute(
        "INSERT OR IGNORE INTO demo_compute_consent(session_id,updated_at) VALUES(?,?)",
        (session_id, now))
    conn.execute(
        "UPDATE demo_compute_leases SET status='expired' "
        "WHERE session_id=? AND status='pending' AND expires_at<=?",
        (session_id, now))
    # Consent has a bounded lifetime even if pagehide/unload cancellation fails.
    conn.execute(
        "UPDATE demo_compute_consent SET accepted=0, epoch=epoch+1, updated_at=? "
        "WHERE session_id=? AND accepted=1 AND updated_at<=?",
        (now, session_id, now - TTL_SECONDS))
    record = conn.execute(
        "SELECT * FROM demo_compute_consent WHERE session_id=?", (session_id,)).fetchone()
    assert record is not None
    if not record["accepted"]:
        conn.execute(
            "UPDATE demo_compute_leases SET status='cancelled' "
            "WHERE session_id=? AND status='pending'", (session_id,))
    return record


def _status(conn: sqlite3.Connection, s: dict, now: float) -> dict:
    r = _record(conn, s["id"], now)
    lease = conn.execute(
        "SELECT lease_id,expires_at,epoch FROM demo_compute_leases "
        "WHERE session_id=? AND status='pending'", (s["id"],)).fetchone()
    cp = conn.execute(
        "SELECT COUNT(*) AS verified_count,COALESCE(SUM(delta),0) AS cp FROM demo_compute_cp_ledger "
        "WHERE session_id=?", (s["id"],)).fetchone()
    profile = conn.execute(
        "SELECT tier,bonus FROM demo_compute_profiles WHERE player_id=?", (s["player_id"],)).fetchone()
    return {
        "consent": bool(r["accepted"]), "epoch": r["epoch"],
        "active_lease": dict(lease) if lease else None,
        "verified_count": int(cp["verified_count"]), "cp": int(cp["cp"]),
        "capacity_tier": profile["tier"] if profile else BASE_TIER,
        "compute_bonus": float(profile["bonus"]) if profile else BASE_BONUS,
        "platform": s["platform"], "demo_only": True,
    }


def create_router(
    get_session: Callable, get_db: Callable, get_current_version: Callable,
    update_capacity: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/compute", tags=["compute-demo"])

    def fail(code: str, status: int, message: str) -> JSONResponse:
        return JSONResponse(status_code=status, content={
            "ok": False, "error": {"code": code, "message": message},
            "version": get_current_version(),
        })

    @contextmanager
    def transaction():
        conn = get_db()
        conn.row_factory = sqlite3.Row
        # get_db() is backend's shared event-loop-owned autocommit connection.
        try:
            conn.execute("BEGIN IMMEDIATE")
            init_schema(conn)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    @router.get("/status")
    async def status(request: Request):
        s = get_session(request)
        with transaction() as conn:
            data = _status(conn, s, time.time())
        return data

    @router.post("/consent")
    async def consent(request: Request, body: ConsentBody):
        s = get_session(request)
        with transaction() as conn:
            now = time.time()
            record = _record(conn, s["id"], now)
            if body.accepted:
                if not record["accepted"]:
                    conn.execute(
                        "UPDATE demo_compute_consent SET accepted=1,epoch=epoch+1,updated_at=? "
                        "WHERE session_id=?", (now, s["id"]))
            else:
                revoke_session(conn, s["id"])
            data = _status(conn, s, now)
        return data

    @router.post("/lease")
    async def issue(request: Request, body: LeaseBody):
        s = get_session(request)
        error = None
        output = None
        with transaction() as conn:
            now = time.time()
            record = _record(conn, s["id"], now)
            if not record["accepted"] or record["epoch"] != body.epoch:
                error = ("CONSENT_REQUIRED", 403, "Explicit current consent is required.")
            else:
                existing = conn.execute(
                    "SELECT * FROM demo_compute_leases WHERE session_id=? AND status='pending'",
                    (s["id"],)).fetchone()
                count = conn.execute(
                    "SELECT COUNT(*) FROM demo_compute_cp_ledger WHERE session_id=?", (s["id"],)).fetchone()[0]
                latest = conn.execute(
                    "SELECT MAX(issued_at) FROM demo_compute_leases WHERE session_id=?", (s["id"],)).fetchone()[0]
                if existing:
                    # Retrying the same lease request does not allocate another one.
                    output = {k: existing[k] for k in
                              ("lease_id", "epoch", "template", "seed", "iterations", "expires_at")}
                elif count >= MAX_CP_PER_SESSION:
                    error = ("DEMO_LIMIT", 429, "Session demo limit reached.")
                elif latest is not None and now - latest < LEASE_COOLDOWN_SECONDS:
                    error = ("LEASE_COOLDOWN", 429, "Wait briefly before requesting a new test.")
                else:
                    lease_id = secrets.token_urlsafe(24)
                    seed = secrets.randbits(32)
                    # Consent expiry must not precede the lease expiry.
                    conn.execute(
                        "UPDATE demo_compute_consent SET updated_at=? WHERE session_id=?", (now, s["id"]))
                    conn.execute(
                        """INSERT INTO demo_compute_leases
                        (lease_id,session_id,player_id,epoch,template,seed,iterations,issued_at,expires_at,status)
                        VALUES(?,?,?,?,?,?,?,?,?,'pending')""",
                        (lease_id, s["id"], s["player_id"], body.epoch, POLICY, seed,
                         ITERATIONS, now, now + TTL_SECONDS))
                    output = {"lease_id": lease_id, "epoch": body.epoch, "template": POLICY,
                              "seed": seed, "iterations": ITERATIONS, "expires_at": now + TTL_SECONDS}
        return fail(*error) if error else output

    @router.post("/submit")
    async def submit(request: Request, body: SubmitBody):
        s = get_session(request)
        # Fixed bounded verification happens only for an owned, live, consented
        # lease, outside the write transaction. Re-check all facts before commit.
        error = None
        seed = None
        duplicate = False
        with transaction() as conn:
            now = time.time()
            record = _record(conn, s["id"], now)
            lease = conn.execute("SELECT * FROM demo_compute_leases WHERE lease_id=? AND session_id=?",
                                 (body.lease_id, s["id"])).fetchone()
            if not lease:
                error = ("LEASE_NOT_FOUND", 404, "Unknown lease.")
            elif body.epoch != lease["epoch"] or body.iterations != lease["iterations"]:
                error = ("LEASE_MISMATCH", 422, "Lease input does not match.")
            elif lease["status"] == "verified":
                if lease["result_uint32"] != body.result_uint32 or lease["elapsed_ms"] != body.elapsed_ms:
                    error = ("DUPLICATE_MISMATCH", 409, "Verified lease payload cannot be changed.")
                else:
                    duplicate = True
                    output = {"status": "verified", "duplicate": True,
                              "capacity_tier": lease["tier"], "compute_bonus": lease["bonus"],
                              "cp": _status(conn, s, now)["cp"]}
            elif lease["status"] != "pending" or lease["expires_at"] <= now:
                error = ("LEASE_CLOSED", 409, "Lease is closed or expired.")
            elif not record["accepted"] or record["epoch"] != body.epoch:
                error = ("CONSENT_REQUIRED", 403, "Current consent is required.")
            else:
                seed = lease["seed"]
        if error:
            return fail(*error)
        if duplicate:
            return output

        answer = lcg_answer(seed, ITERATIONS)
        error = None
        with transaction() as conn:
            now = time.time()
            record = _record(conn, s["id"], now)
            lease = conn.execute("SELECT * FROM demo_compute_leases WHERE lease_id=? AND session_id=?",
                                 (body.lease_id, s["id"])).fetchone()
            # Authenticated session may have been revoked during pure validation.
            if not lease:
                error = ("LEASE_NOT_FOUND", 404, "Unknown lease.")
            elif lease["status"] == "verified":
                if lease["result_uint32"] != body.result_uint32 or lease["elapsed_ms"] != body.elapsed_ms:
                    error = ("DUPLICATE_MISMATCH", 409, "Verified lease payload cannot be changed.")
                else:
                    output = {"status": "verified", "duplicate": True,
                              "capacity_tier": lease["tier"], "compute_bonus": lease["bonus"],
                              "cp": _status(conn, s, now)["cp"]}
            elif lease["status"] != "pending" or lease["expires_at"] <= now:
                error = ("LEASE_CLOSED", 409, "Lease is closed or expired.")
            elif not record["accepted"] or record["epoch"] != body.epoch:
                error = ("CONSENT_REQUIRED", 403, "Current consent is required.")
            elif answer != body.result_uint32:
                conn.execute("UPDATE demo_compute_leases SET status='rejected' WHERE lease_id=?",
                             (body.lease_id,))
                revoke_session(conn, s["id"])
                error = ("RESULT_INVALID", 422, "Synthetic result verification failed.")
            else:
                tier, bonus = demo_capacity(s["platform"], body.elapsed_ms)
                conn.execute(
                    """UPDATE demo_compute_leases SET status='verified',result_uint32=?,
                    elapsed_ms=?,tier=?,bonus=? WHERE lease_id=?""",
                    (body.result_uint32, body.elapsed_ms, tier, bonus, body.lease_id))
                conn.execute(
                    "INSERT INTO demo_compute_cp_ledger(lease_id,session_id,player_id,delta,verified_at) "
                    "VALUES(?,?,?,1,?)", (body.lease_id, s["id"], s["player_id"], now))
                conn.execute(
                    """INSERT INTO demo_compute_profiles(player_id,tier,bonus,verified_at) VALUES(?,?,?,?)
                    ON CONFLICT(player_id) DO UPDATE SET tier=excluded.tier,bonus=excluded.bonus,
                    verified_at=excluded.verified_at""", (s["player_id"], tier, bonus, now))
                # Same SQLite write txn as lease and ledger; hook must not commit.
                update_capacity(s["player_id"], tier, bonus, connection=conn)
                # A completed test always becomes OFF; every new run requires
                # another explicit consent. Never automatically allocate work.
                revoke_session(conn, s["id"])
                output = {"status": "verified", "duplicate": False,
                          "capacity_tier": tier, "compute_bonus": bonus,
                          "cp": _status(conn, s, now)["cp"]}
        return fail(*error) if error else output

    @router.post("/cancel")
    async def cancel(request: Request, body: CancelBody):
        s = get_session(request)
        error = None
        with transaction() as conn:
            now = time.time()
            record = _record(conn, s["id"], now)
            lease = conn.execute(
                "SELECT * FROM demo_compute_leases WHERE lease_id=? AND session_id=?",
                (body.lease_id, s["id"])).fetchone()
            if not lease:
                error = ("LEASE_NOT_FOUND", 404, "Unknown lease.")
            elif lease["epoch"] != body.epoch:
                error = ("LEASE_MISMATCH", 422, "Lease input does not match.")
            elif lease["status"] == "pending":
                conn.execute("UPDATE demo_compute_leases SET status='cancelled' WHERE lease_id=?",
                             (body.lease_id,))
                if record["epoch"] == body.epoch:
                    revoke_session(conn, s["id"])
            terminal = conn.execute("SELECT status FROM demo_compute_leases WHERE lease_id=? AND session_id=?",
                                    (body.lease_id, s["id"])).fetchone()
            data = _status(conn, s, now)
        return fail(*error) if error else {"status": terminal["status"], **data}

    return router
