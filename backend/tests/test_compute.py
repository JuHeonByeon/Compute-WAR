"""Compute demo protocol regression tests using actual FastAPI routes + SQLite."""
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend.compute import (
    create_router, demo_capacity, init_schema, lcg_answer, revoke_session,
    MAX_CP_PER_SESSION,
)


class ComputeProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite"
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.sessions = {
            "a": {"id": "session-a", "player_id": "player-a", "platform": "desktop"},
            "b": {"id": "session-b", "player_id": "player-b", "platform": "mobile"},
        }
        self.conn.execute("CREATE TABLE players(id TEXT PRIMARY KEY, tier TEXT, bonus REAL)")
        self.conn.executemany("INSERT INTO players VALUES(?,?,?)", (("player-a", "BASE", 0), ("player-b", "BASE", 0)))
        self.version = 1
        self._client()

    def _client(self):
        def get_session(request: Request):
            token = request.headers.get("Authorization", "").removeprefix("Bearer ")
            if token not in self.sessions:
                raise HTTPException(status_code=401, detail="invalid session")
            return self.sessions[token]

        def update_capacity(player_id, tier, bonus, connection=None):
            assert connection is self.conn
            connection.execute("UPDATE players SET tier=?,bonus=? WHERE id=?", (tier, bonus, player_id))
            self.version += 1

        app = FastAPI()
        app.include_router(create_router(get_session, lambda: self.conn, lambda: self.version, update_capacity), prefix="/api/v1")
        self.client = TestClient(app)

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def post(self, path, body, user="a"):
        return self.client.post("/api/v1/compute" + path, json=body, headers={"Authorization": f"Bearer {user}"})

    def status(self, user="a"):
        response = self.client.get("/api/v1/compute/status", headers={"Authorization": f"Bearer {user}"})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def start(self, user="a"):
        r = self.post("/consent", {"accepted": True, "policy_version": "synthetic-v1"}, user)
        self.assertEqual(r.status_code, 200, r.text)
        e = r.json()["epoch"]
        l = self.post("/lease", {"epoch": e}, user)
        self.assertEqual(l.status_code, 200, l.text)
        return l.json()

    def payload(self, lease, elapsed=1):
        return {"lease_id": lease["lease_id"], "epoch": lease["epoch"],
                "iterations": lease["iterations"], "result_uint32": lcg_answer(lease["seed"], lease["iterations"]),
                "elapsed_ms": elapsed}

    def test_known_answer_and_caps(self):
        self.assertEqual(lcg_answer(0, 1), 1013904223)
        self.assertEqual(lcg_answer(0, 2), 1196435762)
        self.assertEqual(lcg_answer(1, 3), 2165703038)
        self.assertEqual(demo_capacity("desktop", 1), ("DESKTOP_HIGH_DEMO", 0.5))
        self.assertEqual(demo_capacity("desktop", 10), ("DESKTOP_MID_DEMO", 0.25))
        self.assertEqual(demo_capacity("desktop", 100), ("DESKTOP_LOW_DEMO", 0.1))
        self.assertEqual(demo_capacity("mobile", 1), ("MOBILE_DEMO", 0.1))

    def test_default_off_and_wrong_policy(self):
        s = self.status()
        self.assertFalse(s["consent"])
        self.assertEqual(s["compute_bonus"], 0)
        self.assertEqual(self.post("/lease", {"epoch": s["epoch"]}).status_code, 403)
        self.assertEqual(self.post("/consent", {"accepted": True, "policy_version": "customer"}).status_code, 422)
        self.assertEqual(self.post("/consent", {"accepted": True, "policy_version": "synthetic-v1", "code": "execute"}).status_code, 422)
        self.assertEqual(self.post("/consent", {"accepted": "true", "policy_version": "synthetic-v1"}).status_code, 422)

    def test_one_lease_verified_duplicate_and_off(self):
        l = self.start()
        self.assertEqual(self.post("/lease", {"epoch": l["epoch"]}).json()["lease_id"], l["lease_id"])
        p = self.payload(l)
        r = self.post("/submit", p)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["duplicate"])
        self.assertEqual(r.json()["cp"], 1)
        self.assertEqual(r.json()["compute_bonus"], 0.5)
        self.assertFalse(self.status()["consent"])
        self.assertIsNone(self.status()["active_lease"])
        d = self.post("/submit", p)
        self.assertTrue(d.json()["duplicate"])
        self.assertEqual(d.json()["cp"], 1)
        p["elapsed_ms"] = 2
        self.assertEqual(self.post("/submit", p).status_code, 409)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM demo_compute_cp_ledger").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT bonus FROM players WHERE id='player-a'").fetchone()[0], 0.5)

    def test_mobile_lower_cap(self):
        l = self.start("b")
        r = self.post("/submit", self.payload(l), "b")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["compute_bonus"], 0.1)
        self.assertEqual(self.status("b")["compute_bonus"], 0.1)
        self.assertEqual(self.status("a")["compute_bonus"], 0)

    def test_wrong_owner(self):
        l = self.start()
        self.assertEqual(self.post("/submit", self.payload(l), "b").status_code, 404)
        self.assertEqual(self.post("/cancel", {"lease_id": l["lease_id"], "epoch": l["epoch"]}, "b").status_code, 404)
        self.assertEqual(self.status()["active_lease"]["lease_id"], l["lease_id"])

    def test_bad_result(self):
        l = self.start()
        p = self.payload(l)
        p["result_uint32"] ^= 1
        self.assertEqual(self.post("/submit", p).status_code, 422)
        self.assertFalse(self.status()["consent"])
        self.assertEqual(self.status()["cp"], 0)
        self.assertEqual(self.post("/submit", self.payload(l)).status_code, 409)

    def test_cancel_and_revoke(self):
        l = self.start()
        c = self.post("/cancel", {"lease_id": l["lease_id"], "epoch": l["epoch"]})
        self.assertEqual(c.status_code, 200)
        self.assertFalse(c.json()["consent"])
        self.assertEqual(self.post("/submit", self.payload(l)).status_code, 409)
        # Subsequent explicit logout revocation is idempotent.
        self.conn.execute("BEGIN IMMEDIATE")
        revoke_session(self.conn, "session-a")
        self.conn.commit()
        self.assertFalse(self.status()["consent"])
        self.assertEqual(self.status()["cp"], 0)

    def test_opt_out_while_pending(self):
        l = self.start()
        self.post("/consent", {"accepted": False, "policy_version": "synthetic-v1"})
        self.assertEqual(self.post("/submit", self.payload(l)).status_code, 409)
        self.assertFalse(self.status()["consent"])

    def test_expiry(self):
        l = self.start()
        self.conn.execute("UPDATE demo_compute_leases SET expires_at=? WHERE lease_id=?", (time.time()-1, l["lease_id"]))
        self.assertEqual(self.post("/submit", self.payload(l)).status_code, 409)
        self.assertIsNone(self.status()["active_lease"])
        self.conn.execute("UPDATE demo_compute_consent SET updated_at=? WHERE session_id='session-a'", (time.time()-31,))
        self.assertFalse(self.status()["consent"])

    def test_persistence(self):
        l = self.start()
        self.assertEqual(self.post("/submit", self.payload(l)).status_code, 200)
        self.conn.close()
        self.conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._client()
        self.assertEqual(self.status()["cp"], 1)
        self.assertEqual(self.status()["compute_bonus"], 0.5)
        self.assertFalse(self.status()["consent"])

    def test_mismatch_and_auth(self):
        l = self.start()
        body = self.payload(l)
        body["iterations"] -= 1
        self.assertEqual(self.post("/submit", body).status_code, 422)
        self.assertEqual(self.post("/submit", self.payload(l), "other").status_code, 401)
        self.assertEqual(self.status()["cp"], 0)


if __name__ == "__main__":
    unittest.main()
