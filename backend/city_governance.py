"""Transactional fictional city governance for v4.

No real political affiliation, location tracking or hardware/paid electoral
advantage. Eligibility is a frozen snapshot of recently active local game
residents (one player, one ballot) or elected city mayors. Contest power is an
abstract game score, not a simulation of real-world warfare.
"""
from __future__ import annotations

import math
import secrets
import sqlite3
from typing import Any
from .city_units import lock_ready_units, settle_units


DEMO_SECONDS = 60
TERM_SECONDS = 7 * 24 * 60 * 60
ACTIVE_WINDOW_SECONDS = 300
AFFILIATION_COOLDOWN_SECONDS = 30
CONTEST_COOLDOWN_SECONDS = 30
CONTEST_PROTECTION_SECONDS = 30


class GovError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)


def fail(status: int, code: str, message: str):
    raise GovError(status, code, message)


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS gov_city_offices(
        city_id TEXT PRIMARY KEY REFERENCES cities(id), mayor_id TEXT NOT NULL REFERENCES players(id),
        elected_at REAL NOT NULL, election_id TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS gov_council(
        city_id TEXT NOT NULL REFERENCES cities(id), player_id TEXT NOT NULL REFERENCES players(id),
        rank INTEGER NOT NULL CHECK(rank BETWEEN 1 AND 2), elected_at REAL NOT NULL,
        PRIMARY KEY(city_id,player_id), UNIQUE(city_id,rank))""",
    """CREATE TABLE IF NOT EXISTS gov_alliance_reps(
        alliance_id TEXT PRIMARY KEY REFERENCES alliances(id), representative_id TEXT NOT NULL REFERENCES players(id),
        city_id TEXT NOT NULL REFERENCES cities(id), elected_at REAL NOT NULL, election_id TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS gov_elections(
        id TEXT PRIMARY KEY, scope TEXT NOT NULL CHECK(scope IN ('city','alliance')),
        subject_id TEXT NOT NULL, city_id TEXT REFERENCES cities(id), alliance_id TEXT REFERENCES alliances(id),
        opener_id TEXT NOT NULL REFERENCES players(id), status TEXT NOT NULL CHECK(status IN ('open','finalized','rejected')),
        opened_at REAL NOT NULL, ends_at REAL NOT NULL, winner_id TEXT REFERENCES players(id), reason TEXT)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS gov_election_one_open ON gov_elections(scope,subject_id) WHERE status='open'""",
    """CREATE TABLE IF NOT EXISTS gov_election_eligible(
        election_id TEXT NOT NULL REFERENCES gov_elections(id), player_id TEXT NOT NULL REFERENCES players(id),
        city_id TEXT NOT NULL REFERENCES cities(id), PRIMARY KEY(election_id,player_id))""",
    """CREATE TABLE IF NOT EXISTS gov_candidates(
        election_id TEXT NOT NULL REFERENCES gov_elections(id), candidate_id TEXT NOT NULL REFERENCES players(id),
        PRIMARY KEY(election_id,candidate_id))""",
    """CREATE TABLE IF NOT EXISTS gov_ballots(
        election_id TEXT NOT NULL REFERENCES gov_elections(id), voter_id TEXT NOT NULL REFERENCES players(id),
        candidate_id TEXT NOT NULL REFERENCES players(id), PRIMARY KEY(election_id,voter_id),
        FOREIGN KEY(election_id,voter_id) REFERENCES gov_election_eligible(election_id,player_id),
        FOREIGN KEY(election_id,candidate_id) REFERENCES gov_candidates(election_id,candidate_id))""",
    """CREATE TABLE IF NOT EXISTS gov_proposals(
        id TEXT PRIMARY KEY, city_id TEXT NOT NULL REFERENCES cities(id),
        opener_id TEXT NOT NULL REFERENCES players(id), type TEXT NOT NULL CHECK(type IN ('JOIN_ALLIANCE','LEAVE_ALLIANCE','CITY_CONTEST')),
        target_id TEXT NOT NULL, source_alliance_id TEXT NOT NULL REFERENCES alliances(id),
        status TEXT NOT NULL CHECK(status IN ('open','finalized','rejected')),
        opened_at REAL NOT NULL, ends_at REAL NOT NULL, reason TEXT, contest_id TEXT)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS gov_proposal_one_open ON gov_proposals(city_id) WHERE status='open'""",
    """CREATE TABLE IF NOT EXISTS gov_proposal_eligible(
        proposal_id TEXT NOT NULL REFERENCES gov_proposals(id), player_id TEXT NOT NULL REFERENCES players(id),
        PRIMARY KEY(proposal_id,player_id))""",
    """CREATE TABLE IF NOT EXISTS gov_proposal_votes(
        proposal_id TEXT NOT NULL REFERENCES gov_proposals(id), voter_id TEXT NOT NULL REFERENCES players(id),
        approve INTEGER NOT NULL CHECK(approve IN (0,1)), PRIMARY KEY(proposal_id,voter_id),
        FOREIGN KEY(proposal_id,voter_id) REFERENCES gov_proposal_eligible(proposal_id,player_id))""",
    """CREATE TABLE IF NOT EXISTS gov_contests(
        id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL UNIQUE REFERENCES gov_proposals(id),
        attacker_city_id TEXT NOT NULL REFERENCES cities(id), defender_city_id TEXT NOT NULL REFERENCES cities(id),
        attacker_alliance_id TEXT NOT NULL REFERENCES alliances(id), defender_alliance_id TEXT NOT NULL REFERENCES alliances(id),
        status TEXT NOT NULL CHECK(status IN ('open','finalized','rejected')),
        opened_at REAL NOT NULL, ends_at REAL NOT NULL, winner_city_id TEXT REFERENCES cities(id), reason TEXT,
        CHECK(attacker_city_id<>defender_city_id), CHECK(attacker_alliance_id<>defender_alliance_id))""",
    """CREATE TABLE IF NOT EXISTS gov_contest_eligible(
        contest_id TEXT NOT NULL REFERENCES gov_contests(id), player_id TEXT NOT NULL REFERENCES players(id),
        city_id TEXT NOT NULL REFERENCES cities(id), PRIMARY KEY(contest_id,player_id))""",
    """CREATE TABLE IF NOT EXISTS gov_contest_support(
        contest_id TEXT NOT NULL REFERENCES gov_contests(id), player_id TEXT NOT NULL REFERENCES players(id),
        city_id TEXT NOT NULL REFERENCES cities(id), power INTEGER NOT NULL CHECK(power>=0),
        PRIMARY KEY(contest_id,player_id),
        FOREIGN KEY(contest_id,player_id) REFERENCES gov_contest_eligible(contest_id,player_id))""",
    """CREATE TABLE IF NOT EXISTS gov_city_locks(
        city_id TEXT PRIMARY KEY REFERENCES cities(id),
        cooldown_until REAL NOT NULL DEFAULT 0, protected_until REAL NOT NULL DEFAULT 0)""",
)


def init_governance(db: sqlite3.Connection):
    # Individual execute preserves the caller's transaction. No executescript().
    for statement in SCHEMA:
        db.execute(statement)


def _row(db, sql: str, values: tuple = ()):
    return db.execute(sql, values).fetchone()


def _scalar(db, sql: str, values: tuple = ()) -> int:
    return int(db.execute(sql, values).fetchone()[0])


def _new_id() -> str:
    return secrets.token_hex(16)


def _actor(db, player_id):
    row = _row(db, """SELECT p.id,p.alias,p.city_id,c.alliance_id,c.name AS city_name
                         FROM players p JOIN cities c ON c.id=p.city_id WHERE p.id=?""", (player_id,))
    if row is None:
        fail(404, "PLAYER_NOT_FOUND", "Unknown resident.")
    return row


def _city(db, city_id):
    row = _row(db, "SELECT id,name,alliance_id FROM cities WHERE id=?", (city_id,))
    if row is None:
        fail(404, "CITY_NOT_FOUND", "Unknown city.")
    return row


def _resident_snapshot(db, city_id, now, actor_id=None):
    # Fixed snapshot. Opener's active action itself counts, even if core marks
    # last_active_at after the handler. No identities/device fingerprints.
    return list(db.execute(
        """SELECT id,city_id FROM players WHERE city_id=? AND (last_active_at>=? OR id=?) ORDER BY id""",
        (city_id, now - ACTIVE_WINDOW_SECONDS, actor_id or "")))


def _alliance_mayor_snapshot(db, alliance_id, now):
    return list(db.execute(
        """SELECT p.id,p.city_id FROM gov_city_offices o JOIN players p ON p.id=o.mayor_id
           JOIN cities c ON c.id=o.city_id WHERE c.alliance_id=? AND p.city_id=c.id
           AND o.elected_at>? ORDER BY p.id""",
        (alliance_id, now - TERM_SECONDS)))


def _is_mayor(db, player_id, city_id, now):
    return _row(db, "SELECT 1 FROM gov_city_offices WHERE city_id=? AND mayor_id=? AND elected_at>?",
                (city_id, player_id, now - TERM_SECONDS)) is not None


def _eligible(db, table, key, item_id, player_id):
    # table/key supplied only from fixed internal literal call sites.
    return _row(db, f"SELECT 1 FROM {table} WHERE {key}=? AND player_id=?", (item_id, player_id)) is not None


def _ensure_eligible(db, table, key, item_id, player_id):
    if not _eligible(db, table, key, item_id, player_id):
        fail(403, "NOT_ELIGIBLE", "This resident was not included in the eligibility snapshot.")


def _get(db, table, ident):
    row = _row(db, f"SELECT * FROM {table} WHERE id=?", (ident,))
    if row is None:
        fail(404, "GOV_OBJECT_NOT_FOUND", "Unknown governance item.")
    return row


def _open(row, now, *, deadline=True):
    if row["status"] != "open":
        fail(409, "GOV_CLOSED", "Governance item is already closed.")
    if deadline and row["ends_at"] <= now:
        fail(409, "GOV_EXPIRED", "Voting period ended; finalize the item.")


def _contest_active(db, city_id):
    return _row(db, """SELECT id FROM gov_contests WHERE status='open' AND
                        (attacker_city_id=? OR defender_city_id=?)""", (city_id, city_id)) is not None


def _cooldown(db, city_id, now, *, protection=False):
    row = _row(db, "SELECT cooldown_until,protected_until FROM gov_city_locks WHERE city_id=?", (city_id,))
    if row is not None:
        if protection and row["protected_until"] > now:
            fail(409, "CITY_PROTECTED", "City protection period is active.")
        if row["cooldown_until"] > now:
            fail(409, "CITY_COOLDOWN", "City transition cooldown is active.")


def _set_lock(db, city_id, cooldown_until, protected_until=0):
    db.execute("""INSERT INTO gov_city_locks(city_id,cooldown_until,protected_until) VALUES(?,?,?)
        ON CONFLICT(city_id) DO UPDATE SET cooldown_until=max(gov_city_locks.cooldown_until,excluded.cooldown_until),
        protected_until=max(gov_city_locks.protected_until,excluded.protected_until)""",
        (city_id, cooldown_until, protected_until))


def _no_active_contest(db, city_id):
    if _contest_active(db, city_id):
        fail(409, "CITY_CONTEST_ACTIVE", "City has an unresolved contest.")


def _invalidate_alliance_offices(db, city_id, previous_alliance, new_alliance):
    # A mayor who leaves an alliance ceases to represent it. Existing city
    # mayor/council appointments are unaffected.
    db.execute("DELETE FROM gov_alliance_reps WHERE city_id=? AND alliance_id<>?",
               (city_id, new_alliance))
    # A frozen mayor/city snapshot is no longer coherent if membership changes.
    db.execute("""UPDATE gov_elections SET status='rejected',reason='ALLIANCE_MEMBERSHIP_CHANGED'
                  WHERE scope='alliance' AND status='open' AND subject_id IN (?,?)""",
               (previous_alliance, new_alliance))


def _change_affiliation(store, city, target, now):
    db = store.db
    previous = city["alliance_id"]
    if previous == target:
        fail(409, "SAME_ALLIANCE", "City is already in this alliance.")
    db.execute("UPDATE cities SET alliance_id=? WHERE id=?", (target, city["id"]))
    _invalidate_alliance_offices(db, city["id"], previous, target)
    store.event("ALLIANCE_CHANGED", f"{city['name']} changed fictional alliance.", now)


def _require_fields(payload, expected):
    if not isinstance(payload, dict) or set(payload) != set(expected):
        fail(400, "INVALID_INPUT", "Unexpected governance action fields.")
    for key, value in payload.items():
        if key == "approve":
            if type(value) is not bool:
                fail(400, "INVALID_INPUT", "Vote must be a boolean.")
        elif not isinstance(value, str) or len(value) > 100 or (not value and key != "target_id"):
            fail(400, "INVALID_INPUT", "Invalid governance action identifier.")


def _election_open(store, actor, payload, now):
    db = store.db
    scope = payload["scope"]
    if scope not in ("city", "alliance"):
        fail(400, "INVALID_INPUT", "Unknown election scope.")
    city_id = actor["city_id"] if scope == "city" else None
    alliance_id = actor["alliance_id"] if scope == "alliance" else None
    subject_id = city_id or alliance_id
    if scope == "alliance" and not _is_mayor(db, actor["id"], actor["city_id"], now):
        fail(403, "MAYOR_REQUIRED", "Only an elected mayor may open an alliance election.")
    if _row(db, "SELECT id FROM gov_elections WHERE scope=? AND subject_id=? AND status='open'",
            (scope, subject_id)):
        fail(409, "ELECTION_ACTIVE", "Election already open.")
    snapshot = _resident_snapshot(db, city_id, now, actor["id"]) if scope == "city" else _alliance_mayor_snapshot(db, alliance_id, now)
    if not snapshot:
        fail(409, "NO_ELIGIBLE_VOTERS", "No eligible residents or mayors.")
    ident = _new_id()
    db.execute("""INSERT INTO gov_elections(id,scope,subject_id,city_id,alliance_id,opener_id,status,opened_at,ends_at)
                  VALUES(?,?,?,?,?,?,'open',?,?)""",
               (ident, scope, subject_id, city_id, alliance_id, actor["id"], now, now + DEMO_SECONDS))
    db.executemany("INSERT INTO gov_election_eligible VALUES(?,?,?)",
                   [(ident, r["id"], r["city_id"]) for r in snapshot])
    store.event("ELECTION_OPEN", f"A fictional {scope} election has opened.", now)
    return {"election_id": ident, "eligible_count": len(snapshot), "ends_at": now + DEMO_SECONDS}


def _election_action(store, actor, typ, payload, now):
    db = store.db
    election = _get(db, "gov_elections", payload["election_id"])
    eid = election["id"]
    _open(election, now, deadline=typ != "ELECTION_FINALIZE")
    _ensure_eligible(db, "gov_election_eligible", "election_id", eid, actor["id"])
    if election["scope"] == "alliance" and (actor["alliance_id"] != election["alliance_id"] or
                                           not _is_mayor(db, actor["id"], actor["city_id"], now)):
        fail(403, "MAYOR_REQUIRED", "Only a current elected mayor may participate in an alliance election.")
    if typ == "ELECTION_NOMINATE":
        # One nomination per snapshot player; self only.
        if _row(db, "SELECT 1 FROM gov_candidates WHERE election_id=? AND candidate_id=?", (eid, actor["id"])):
            fail(409, "DUPLICATE_NOMINATION", "Already nominated.")
        db.execute("INSERT INTO gov_candidates VALUES(?,?)", (eid, actor["id"]))
        return {"election_id": eid, "candidate_id": actor["id"]}
    if typ == "ELECTION_VOTE":
        candidate = payload["candidate_id"]
        if not _row(db, "SELECT 1 FROM gov_candidates WHERE election_id=? AND candidate_id=?", (eid, candidate)):
            fail(400, "CANDIDATE_NOT_FOUND", "Candidate must be nominated first.")
        if _row(db, "SELECT 1 FROM gov_ballots WHERE election_id=? AND voter_id=?", (eid, actor["id"])):
            fail(409, "DUPLICATE_BALLOT", "This resident already voted.")
        db.execute("INSERT INTO gov_ballots VALUES(?,?,?)", (eid, actor["id"], candidate))
        return {"election_id": eid, "recorded": True}

    eligible = _scalar(db, "SELECT COUNT(*) FROM gov_election_eligible WHERE election_id=?", (eid,))
    votes = _scalar(db, "SELECT COUNT(*) FROM gov_ballots WHERE election_id=?", (eid,))
    if now < election["ends_at"] and votes < eligible:
        fail(409, "VOTING_OPEN", "Wait until all eligible voters vote or the deadline.")
    ranked = list(db.execute("""SELECT n.candidate_id,COUNT(b.voter_id) AS votes FROM gov_candidates n
        LEFT JOIN gov_ballots b ON b.election_id=n.election_id AND b.candidate_id=n.candidate_id
        WHERE n.election_id=? GROUP BY n.candidate_id ORDER BY votes DESC,n.candidate_id""", (eid,)))
    # No winner on zero ballots or a plurality tie; retain incumbent offices.
    if not ranked or not ranked[0]["votes"] or (len(ranked) > 1 and ranked[0]["votes"] == ranked[1]["votes"]):
        db.execute("UPDATE gov_elections SET status='rejected',reason='TIE_OR_NO_VOTES' WHERE id=?", (eid,))
        store.event("ELECTION_NO_RESULT", "Fictional election ended without a unique winner.", now)
        return {"election_id": eid, "status": "rejected", "reason": "TIE_OR_NO_VOTES"}
    winner = ranked[0]["candidate_id"]
    if election["scope"] == "city":
        city_id = election["city_id"]
        old = _row(db, "SELECT mayor_id,elected_at FROM gov_city_offices WHERE city_id=?", (city_id,))
        db.execute("""INSERT INTO gov_city_offices(city_id,mayor_id,elected_at,election_id) VALUES(?,?,?,?)
                      ON CONFLICT(city_id) DO UPDATE SET mayor_id=excluded.mayor_id,elected_at=excluded.elected_at,
                      election_id=excluded.election_id""", (city_id, winner, now, eid))
        db.execute("DELETE FROM gov_council WHERE city_id=?", (city_id,))
        # Up to two positively voted candidates. A tie spanning the final seat
        # leaves that tied bracket vacant rather than silently drawing lots.
        others = [r for r in ranked[1:] if r["votes"] > 0]
        chosen = []
        while others and len(chosen) < 2:
            first = others[0]["votes"]
            bracket = [r for r in others if r["votes"] == first]
            if len(chosen) + len(bracket) > 2:
                break
            chosen += bracket
            others = [r for r in others if r["votes"] != first]
        db.executemany("INSERT INTO gov_council VALUES(?,?,?,?)",
                       [(city_id, r["candidate_id"], i + 1, now) for i, r in enumerate(chosen)])
        if old and (old["mayor_id"] != winner or old["elected_at"] <= now - TERM_SECONDS):
            alliance_id = _city(db, city_id)["alliance_id"]
            db.execute("DELETE FROM gov_alliance_reps WHERE city_id=?", (city_id,))
            db.execute("""UPDATE gov_elections SET status='rejected',reason='MAYOR_CHANGED'
                          WHERE scope='alliance' AND status='open' AND subject_id=?""", (alliance_id,))
    else:
        alliance = election["alliance_id"]
        winner_actor = _actor(db, winner)
        if winner_actor["alliance_id"] != alliance or not _is_mayor(db, winner, winner_actor["city_id"], now):
            db.execute("UPDATE gov_elections SET status='rejected',reason='MAYOR_CHANGED' WHERE id=?", (eid,))
            return {"election_id": eid, "status": "rejected", "reason": "MAYOR_CHANGED"}
        db.execute("""INSERT INTO gov_alliance_reps VALUES(?,?,?,?,?)
         ON CONFLICT(alliance_id) DO UPDATE SET representative_id=excluded.representative_id,
         city_id=excluded.city_id,elected_at=excluded.elected_at,election_id=excluded.election_id""",
                   (alliance, winner, winner_actor["city_id"], now, eid))
    db.execute("UPDATE gov_elections SET status='finalized',winner_id=? WHERE id=?", (winner, eid))
    store.event("ELECTION_FINALIZED", f"Fictional {election['scope']} election finalized.", now)
    return {"election_id": eid, "status": "finalized", "winner_id": winner}


def _validate_proposal(store, city, typ, target, now):
    db = store.db
    _no_active_contest(db, city["id"])
    _cooldown(db, city["id"], now)
    if typ == "JOIN_ALLIANCE":
        if not target or not _row(db, "SELECT 1 FROM alliances WHERE id=?", (target,)):
            fail(404, "ALLIANCE_NOT_FOUND", "Unknown alliance.")
        if target == city["alliance_id"]:
            fail(409, "SAME_ALLIANCE", "City already belongs to this alliance.")
    elif typ == "LEAVE_ALLIANCE":
        if target != "":
            fail(400, "INVALID_INPUT", "Leave proposal target must be empty.")
        if city["alliance_id"] == f"solo_{city['id']}":
            fail(409, "ALREADY_INDEPENDENT", "City already uses its own solo alliance.")
    elif typ == "CITY_CONTEST":
        if target == city["id"]:
            fail(409, "SAME_CITY", "A city cannot contest itself.")
        defender = _city(db, target)
        if defender["alliance_id"] == city["alliance_id"]:
            fail(409, "SAME_ALLIANCE", "Cities in the same alliance cannot contest each other.")
        _no_active_contest(db, target)
        _cooldown(db, target, now, protection=True)
    else:
        fail(400, "INVALID_INPUT", "Unknown proposal type.")


def _proposal_open(store, actor, payload, now):
    db = store.db
    city = _city(db, actor["city_id"])
    if not _is_mayor(db, actor["id"], city["id"], now):
        fail(403, "MAYOR_REQUIRED", "Only the elected mayor may open a city proposal.")
    _validate_proposal(store, city, payload["type"], payload["target_id"], now)
    if _row(db, "SELECT 1 FROM gov_proposals WHERE city_id=? AND status='open'", (city["id"],)):
        fail(409, "PROPOSAL_ACTIVE", "City already has an unresolved proposal.")
    snapshot = _resident_snapshot(db, city["id"], now, actor["id"])
    if not snapshot:
        fail(409, "NO_ELIGIBLE_VOTERS", "No eligible residents.")
    ident = _new_id()
    db.execute("""INSERT INTO gov_proposals(id,city_id,opener_id,type,target_id,source_alliance_id,status,opened_at,ends_at)
                  VALUES(?,?,?,?,?,?,'open',?,?)""",
               (ident, city["id"], actor["id"], payload["type"], payload["target_id"],
                city["alliance_id"], now, now + DEMO_SECONDS))
    db.executemany("INSERT INTO gov_proposal_eligible VALUES(?,?)", [(ident, r["id"]) for r in snapshot])
    store.event("PROPOSAL_OPEN", f"{city['name']} opened a fictional city proposal.", now)
    return {"proposal_id": ident, "eligible_count": len(snapshot), "ends_at": now + DEMO_SECONDS}


def _proposal_counts(db, pid):
    eligible = _scalar(db, "SELECT COUNT(*) FROM gov_proposal_eligible WHERE proposal_id=?", (pid,))
    yes = _scalar(db, "SELECT COUNT(*) FROM gov_proposal_votes WHERE proposal_id=? AND approve=1", (pid,))
    no = _scalar(db, "SELECT COUNT(*) FROM gov_proposal_votes WHERE proposal_id=? AND approve=0", (pid,))
    return eligible, yes, no


def _start_contest(store, proposal, city, now, actor_id):
    db = store.db
    defender = _city(db, proposal["target_id"])
    # Counterparty affiliation and lock conditions were revalidated immediately
    # before this call in the same database transaction.
    ident = _new_id()
    db.execute("""INSERT INTO gov_contests(id,proposal_id,attacker_city_id,defender_city_id,
                  attacker_alliance_id,defender_alliance_id,status,opened_at,ends_at)
                  VALUES(?,?,?,?,?,?,'open',?,?)""",
               (ident, proposal["id"], city["id"], defender["id"],
                city["alliance_id"], defender["alliance_id"], now, now + DEMO_SECONDS))
    snapshot = _resident_snapshot(db, city["id"], now, actor_id) + _resident_snapshot(db, defender["id"], now)
    db.executemany("INSERT INTO gov_contest_eligible VALUES(?,?,?)",
                   [(ident, r["id"], r["city_id"]) for r in snapshot])
    store.event("CITY_CONTEST_OPEN", f"{city['name']} and {defender['name']} entered a fictional influence contest.", now)
    return ident


def _solo_color(city_id):
    colors = ("#76B8D6", "#B78AD4", "#6BC5A2", "#D4A972")
    return colors[sum(city_id.encode("utf-8")) % len(colors)]


def _proposal_action(store, actor, typ, payload, now):
    db = store.db
    proposal = _get(db, "gov_proposals", payload["proposal_id"])
    pid = proposal["id"]
    _open(proposal, now, deadline=typ != "PROPOSAL_FINALIZE")
    _ensure_eligible(db, "gov_proposal_eligible", "proposal_id", pid, actor["id"])
    if typ == "PROPOSAL_VOTE":
        if _row(db, "SELECT 1 FROM gov_proposal_votes WHERE proposal_id=? AND voter_id=?", (pid, actor["id"])):
            fail(409, "DUPLICATE_BALLOT", "This resident already voted.")
        db.execute("INSERT INTO gov_proposal_votes VALUES(?,?,?)", (pid, actor["id"], int(payload["approve"])))
        return {"proposal_id": pid, "recorded": True}
    eligible, yes, no = _proposal_counts(db, pid)
    approved = yes > eligible / 2
    if not approved and yes + no < eligible and now < proposal["ends_at"]:
        fail(409, "VOTING_OPEN", "Wait for the resident majority or voting deadline.")
    if not approved:
        db.execute("UPDATE gov_proposals SET status='rejected',reason='NO_MAJORITY' WHERE id=?", (pid,))
        store.event("PROPOSAL_REJECTED", "Fictional city proposal did not receive a resident majority.", now)
        return {"proposal_id": pid, "status": "rejected", "reason": "NO_MAJORITY"}
    city = _city(db, proposal["city_id"])
    try:
        if city["alliance_id"] != proposal["source_alliance_id"]:
            fail(409, "AFFILIATION_CHANGED", "Proposal origin alliance changed.")
        _validate_proposal(store, city, proposal["type"], proposal["target_id"], now)
    except GovError as e:
        # Finalize failed safely; no retry-stuck proposal and no mutation to
        # allegiance or territories. Reason is a bounded error code.
        db.execute("UPDATE gov_proposals SET status='rejected',reason=? WHERE id=?", (e.code, pid))
        store.event("PROPOSAL_REJECTED", "Fictional city proposal no longer satisfies the rules.", now)
        return {"proposal_id": pid, "status": "rejected", "reason": e.code}
    contest_id = None
    if proposal["type"] == "CITY_CONTEST":
        contest_id = _start_contest(store, proposal, city, now, actor["id"])
    elif proposal["type"] == "JOIN_ALLIANCE":
        _change_affiliation(store, city, proposal["target_id"], now)
        _set_lock(db, city["id"], now + AFFILIATION_COOLDOWN_SECONDS)
    else:
        solo_id = f"solo_{city['id']}"
        db.execute("INSERT OR IGNORE INTO alliances(id,name,color) VALUES(?,?,?)",
                   (solo_id, city["name"] + " Independent", _solo_color(city["id"])))
        _change_affiliation(store, city, solo_id, now)
        _set_lock(db, city["id"], now + AFFILIATION_COOLDOWN_SECONDS)
    db.execute("UPDATE gov_proposals SET status='finalized',contest_id=? WHERE id=?", (contest_id, pid))
    store.event("PROPOSAL_FINALIZED", f"{city['name']} approved a fictional city policy.", now)
    return {"proposal_id": pid, "status": "finalized", "contest_id": contest_id}


def _contest_counts(db, contest):
    ident = contest["id"]
    eligible = _scalar(db, "SELECT COUNT(*) FROM gov_contest_eligible WHERE contest_id=?", (ident,))
    support_count = _scalar(db, "SELECT COUNT(*) FROM gov_contest_support WHERE contest_id=?", (ident,))
    attacker = _scalar(db, "SELECT COALESCE(SUM(power),0) FROM gov_contest_support WHERE contest_id=? AND city_id=?",
                       (ident, contest["attacker_city_id"]))
    defender = _scalar(db, "SELECT COALESCE(SUM(power),0) FROM gov_contest_support WHERE contest_id=? AND city_id=?",
                       (ident, contest["defender_city_id"]))
    return eligible, support_count, attacker, defender


def _contest_action(store, actor, typ, payload, now):
    db = store.db
    contest = _get(db, "gov_contests", payload["contest_id"])
    ident = contest["id"]
    _open(contest, now, deadline=typ != "CONTEST_FINALIZE")
    _ensure_eligible(db, "gov_contest_eligible", "contest_id", ident, actor["id"])
    attacker = _city(db, contest["attacker_city_id"])
    defender = _city(db, contest["defender_city_id"])
    affiliation_ok = (attacker["alliance_id"] == contest["attacker_alliance_id"] and
                      defender["alliance_id"] == contest["defender_alliance_id"] and
                      attacker["alliance_id"] != defender["alliance_id"])
    if not affiliation_ok:
        if typ == "CONTEST_FINALIZE":
            db.execute("UPDATE gov_contests SET status='rejected',reason='AFFILIATION_CHANGED' WHERE id=?", (ident,))
            units=settle_units(db,ident,now,rejected=True)
            return {"contest_id": ident, "status": "rejected", "reason": "AFFILIATION_CHANGED","unit_results":units}
        fail(409, "AFFILIATION_CHANGED", "City affiliations no longer match this contest.")
    if typ == "CONTEST_SUPPORT":
        if _row(db, "SELECT 1 FROM gov_contest_support WHERE contest_id=? AND player_id=?", (ident, actor["id"])):
            fail(409, "DUPLICATE_SUPPORT", "Resident already joined this contest.")
        snapshot = _row(db, "SELECT city_id FROM gov_contest_eligible WHERE contest_id=? AND player_id=?", (ident, actor["id"]))
        if snapshot["city_id"] != actor["city_id"]:
            fail(409, "RESIDENCY_CHANGED", "Resident city no longer matches the snapshot.")
        power = store.player_power(actor["id"])
        if type(power) is not int or not 0 <= power <= 1_000_000:
            fail(503, "INVALID_GAME_SCORE", "Server game score unavailable.")
        db.execute("INSERT INTO gov_contest_support VALUES(?,?,?,?)", (ident, actor["id"], actor["city_id"], power))
        # Snapshot before locking: engaged units' live ready bonus drops to zero
        # but this recorded contribution remains immutable.
        unit_points=lock_ready_units(db,actor["id"],ident)
        return {"contest_id": ident, "recorded": True, "power": power,"unit_points":unit_points}
    eligible, support_count, attacker_power, defender_power = _contest_counts(db, contest)
    if now < contest["ends_at"] and support_count < eligible:
        fail(409, "CONTEST_OPEN", "Wait until all eligible residents join or the deadline.")
    # Tie and no participation: defender holds. Only affiliation changes if
    # challenger wins; no user-defined edits to regions, buildings or residents.
    winner = attacker if attacker_power > defender_power else defender
    if winner["id"] == attacker["id"]:
        _change_affiliation(store, defender, attacker["alliance_id"], now)
        _set_lock(db, defender["id"], now + CONTEST_COOLDOWN_SECONDS, now + CONTEST_PROTECTION_SECONDS)
    else:
        _set_lock(db, defender["id"], now + CONTEST_COOLDOWN_SECONDS, now + CONTEST_PROTECTION_SECONDS)
    _set_lock(db, attacker["id"], now + CONTEST_COOLDOWN_SECONDS)
    db.execute("UPDATE gov_contests SET status='finalized',winner_city_id=? WHERE id=?", (winner["id"], ident))
    units=settle_units(db,ident,now,tied=attacker_power==defender_power)
    store.event("CITY_CONTEST_FINALIZED", f"{winner['name']} won a fictional influence contest.", now)
    return {"contest_id": ident, "status": "finalized", "winner_city_id": winner["id"],
            "attacker_power": attacker_power, "defender_power": defender_power,"unit_results":units}


FIELDS = {
    "ELECTION_OPEN": {"scope"},
    "ELECTION_NOMINATE": {"election_id"},
    "ELECTION_VOTE": {"election_id", "candidate_id"},
    "ELECTION_FINALIZE": {"election_id"},
    "PROPOSAL_OPEN": {"type", "target_id"},
    "PROPOSAL_VOTE": {"proposal_id", "approve"},
    "PROPOSAL_FINALIZE": {"proposal_id"},
    "CONTEST_SUPPORT": {"contest_id"},
    "CONTEST_FINALIZE": {"contest_id"},
}


def handle_governance_action(store, player_id, action_type, payload, now):
    """Apply validated action inside core's existing write transaction."""
    if action_type not in FIELDS:
        fail(400, "INVALID_INPUT", "Unknown governance action.")
    _require_fields(payload, FIELDS[action_type])
    actor = _actor(store.db, player_id)
    if action_type == "ELECTION_OPEN":
        return _election_open(store, actor, payload, now)
    if action_type.startswith("ELECTION_"):
        return _election_action(store, actor, action_type, payload, now)
    if action_type == "PROPOSAL_OPEN":
        return _proposal_open(store, actor, payload, now)
    if action_type.startswith("PROPOSAL_"):
        return _proposal_action(store, actor, action_type, payload, now)
    return _contest_action(store, actor, action_type, payload, now)


def governance_state(store, player_id, now):
    """Expose aggregate vote tallies, caller's own ballot, and elected offices."""
    db = store.db
    actor = _actor(db, player_id)
    elections = []
    # Include currently active plus the newest 40 historical records; no
    # individual other-resident ballot disclosure.
    for e in db.execute("""SELECT * FROM gov_elections WHERE status='open' OR id IN
             (SELECT id FROM gov_elections WHERE status<>'open' ORDER BY opened_at DESC,id LIMIT 40)
             ORDER BY opened_at DESC,id"""):
        eid = e["id"]
        elig = _eligible(db, "gov_election_eligible", "election_id", eid, player_id)
        if e["scope"] == "alliance":
            elig = bool(elig and actor["alliance_id"] == e["alliance_id"] and
                        _is_mayor(db, player_id, actor["city_id"], now))
        count = _scalar(db, "SELECT COUNT(*) FROM gov_election_eligible WHERE election_id=?", (eid,))
        votes = _scalar(db, "SELECT COUNT(*) FROM gov_ballots WHERE election_id=?", (eid,))
        mine = _row(db, "SELECT candidate_id FROM gov_ballots WHERE election_id=? AND voter_id=?", (eid, player_id))
        candidates = [dict(r) for r in db.execute("""SELECT p.id,p.alias,COUNT(b.voter_id) AS votes
            FROM gov_candidates n JOIN players p ON p.id=n.candidate_id
            LEFT JOIN gov_ballots b ON b.election_id=n.election_id AND b.candidate_id=n.candidate_id
            WHERE n.election_id=? GROUP BY p.id,p.alias ORDER BY votes DESC,p.id""", (eid,))]
        elections.append({**dict(e), "eligible": elig, "eligible_count": count, "votes_count": votes,
                          "my_vote": mine["candidate_id"] if mine else None,
                          "my_candidate": bool(_row(db, "SELECT 1 FROM gov_candidates WHERE election_id=? AND candidate_id=?", (eid, player_id))),
                          "can_finalize": bool(elig and e["status"] == "open" and (now >= e["ends_at"] or votes >= count)),
                          "candidates": candidates})
    proposals = []
    for p in db.execute("""SELECT * FROM gov_proposals WHERE status='open' OR id IN
            (SELECT id FROM gov_proposals WHERE status<>'open' ORDER BY opened_at DESC,id LIMIT 40)
            ORDER BY opened_at DESC,id"""):
        pid = p["id"]
        elig = _eligible(db, "gov_proposal_eligible", "proposal_id", pid, player_id)
        count, yes, no = _proposal_counts(db, pid)
        mine = _row(db, "SELECT approve FROM gov_proposal_votes WHERE proposal_id=? AND voter_id=?", (pid, player_id))
        proposals.append({**dict(p), "eligible": elig, "eligible_count": count, "yes": yes, "no": no,
                          "my_vote": bool(mine["approve"]) if mine else None,
                          "can_finalize": bool(elig and p["status"] == "open" and
                                                (now >= p["ends_at"] or yes > count / 2 or yes + no >= count))})
    contests = []
    for c in db.execute("""SELECT * FROM gov_contests WHERE status='open' OR id IN
            (SELECT id FROM gov_contests WHERE status<>'open' ORDER BY opened_at DESC,id LIMIT 40)
            ORDER BY opened_at DESC,id"""):
        ident = c["id"]
        elig = _eligible(db, "gov_contest_eligible", "contest_id", ident, player_id)
        count, supporters, attacker, defender = _contest_counts(db, c)
        mine = bool(_row(db, "SELECT 1 FROM gov_contest_support WHERE contest_id=? AND player_id=?", (ident, player_id)))
        contests.append({**dict(c), "eligible": elig, "eligible_count": count, "support_count": supporters,
                         "my_vote": mine, "my_support": mine, "attacker_power": attacker, "defender_power": defender,
                         "can_finalize": bool(elig and c["status"] == "open" and
                                                (now >= c["ends_at"] or supporters >= count))})
    council = [dict(r) for r in db.execute("""SELECT c.city_id,c.player_id,p.alias,c.rank,c.elected_at
                FROM gov_council c JOIN players p ON p.id=c.player_id
                JOIN gov_city_offices o ON o.city_id=c.city_id
                WHERE c.elected_at>? AND o.elected_at>? ORDER BY c.city_id,c.rank""",
                (now-TERM_SECONDS, now-TERM_SECONDS))]
    mayors = [dict(r) for r in db.execute("""SELECT o.city_id,o.mayor_id,p.alias AS mayor_alias,o.elected_at
                FROM gov_city_offices o JOIN players p ON p.id=o.mayor_id
                WHERE o.elected_at>? ORDER BY o.city_id""", (now-TERM_SECONDS,))]
    reps = [dict(r) for r in db.execute("""SELECT r.alliance_id,r.representative_id,p.alias AS representative_alias,
                r.city_id,r.elected_at FROM gov_alliance_reps r JOIN players p ON p.id=r.representative_id
                JOIN cities c ON c.id=r.city_id AND c.alliance_id=r.alliance_id
                JOIN gov_city_offices o ON o.city_id=r.city_id AND o.mayor_id=r.representative_id
                WHERE r.elected_at>? AND o.elected_at>? ORDER BY r.alliance_id""",
                (now-TERM_SECONDS, now-TERM_SECONDS))]
    for office in (*council, *mayors, *reps):
        office["term_ends_at"] = office["elected_at"] + TERM_SECONDS
    locks = [dict(r) for r in db.execute("SELECT * FROM gov_city_locks ORDER BY city_id")]
    return {"elections": elections, "proposals": proposals, "contests": contests, "council": council,
            "city_mayors": mayors, "alliance_representatives": reps, "city_locks": locks}
