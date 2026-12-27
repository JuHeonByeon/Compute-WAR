"""Fictional game-only units. Numbers are abstract influence, not weapons models.

No real purchases, compute/coin conversion, item transfers, or destructive scrap.
All mutation helpers join the existing CityStore transaction; no internal commits.
"""
from __future__ import annotations
import hashlib
import secrets
import sqlite3

from .game import fail, iso, require_fields

LIMIT=5
CONTRIBUTION_CAP=150
COOLDOWN_SECONDS=60
DAMAGE_PERCENT=30

CATALOG={
    "TANK":{"kind":"TANK","power":25,"production_seconds":30,
            "production_cost":{"food":30,"materials":45,"energy":20},
            "repair_seconds":90,"repair_cost":{"food":40,"materials":60,"energy":35}},
    "AIRCRAFT":{"kind":"AIRCRAFT","power":40,"production_seconds":60,
                "production_cost":{"food":40,"materials":60,"energy":30},
                "repair_seconds":120,"repair_cost":{"food":55,"materials":80,"energy":50}},
}

SCHEMA=(
    """CREATE TABLE IF NOT EXISTS game_units(
       id TEXT PRIMARY KEY,owner_id TEXT NOT NULL REFERENCES players(id),
       kind TEXT NOT NULL CHECK(kind IN('TANK','AIRCRAFT')),
       status TEXT NOT NULL CHECK(status IN('producing','ready','engaged','damaged','repairing','cooldown')),
       created_at REAL NOT NULL,available_at REAL,contest_id TEXT REFERENCES gov_contests(id),
       CHECK((status='engaged' AND contest_id IS NOT NULL AND available_at IS NULL)
          OR (status='ready' AND contest_id IS NULL AND available_at IS NULL)
          OR (status='damaged' AND contest_id IS NULL)
          OR (status IN('producing','repairing','cooldown') AND contest_id IS NULL AND available_at IS NOT NULL)))""",
    "CREATE INDEX IF NOT EXISTS game_units_owner ON game_units(owner_id,status)",
    """CREATE TABLE IF NOT EXISTS unit_contest_seeds(
       contest_id TEXT PRIMARY KEY REFERENCES gov_contests(id),seed TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS unit_contest_participation(
       contest_id TEXT NOT NULL REFERENCES gov_contests(id),
       unit_id TEXT NOT NULL REFERENCES game_units(id), owner_id TEXT NOT NULL REFERENCES players(id),
       points INTEGER NOT NULL CHECK(points BETWEEN 1 AND 40),
       outcome TEXT NOT NULL DEFAULT 'engaged' CHECK(outcome IN('engaged','released','damaged','cooldown')),
       resolved_at REAL, PRIMARY KEY(contest_id,unit_id))""",
    """CREATE UNIQUE INDEX IF NOT EXISTS unit_contest_one_active
       ON unit_contest_participation(unit_id) WHERE outcome='engaged'""",
)

def init_units(db:sqlite3.Connection):
    for sql in SCHEMA:db.execute(sql)

def advance_units(db:sqlite3.Connection,now:float)->bool:
    # Only persisted deadlines can advance units. No client timestamps or
    # automatic repeated resource charges. Existing engaged units remain locked
    # until the contest settles.
    a=db.execute("""UPDATE game_units SET status='ready',available_at=NULL
          WHERE status IN('producing','repairing','cooldown') AND available_at<=?""",(now,))
    b=db.execute("""UPDATE game_units SET available_at=NULL
          WHERE status='damaged' AND available_at IS NOT NULL AND available_at<=?""",(now,))
    return a.rowcount>0 or b.rowcount>0

def _ready(db,pid):
    return db.execute("SELECT * FROM game_units WHERE owner_id=? AND status='ready' ORDER BY created_at,id",(pid,)).fetchall()

def ready_power(db,pid)->int:
    return min(CONTRIBUTION_CAP,sum(CATALOG[row["kind"]]["power"] for row in _ready(db,pid)))

def unit_state(db,pid)->dict:
    rows=db.execute("SELECT * FROM game_units WHERE owner_id=? ORDER BY created_at,id",(pid,)).fetchall()
    items=[]
    for row in rows:
        c=CATALOG[row["kind"]]
        items.append({"id":row["id"],"kind":row["kind"],"status":row["status"],
                      "power":c["power"],"available_at":iso(row["available_at"]),
                      "repair_cost":dict(c["repair_cost"]),"repair_seconds":c["repair_seconds"]})
    catalog=[{**c,"production_cost":dict(c["production_cost"]),"repair_cost":dict(c["repair_cost"]),"cooldown_seconds":COOLDOWN_SECONDS} for c in CATALOG.values()]
    return {"items":items,"catalog":catalog,"limit":LIMIT,"occupied":len(rows),
            "ready_power":ready_power(db,pid),"contribution_cap":CONTRIBUTION_CAP}

def _charge(db,pid,cost):
    # Atomic conditional update; never debit partially, never accept client cost.
    changed=db.execute("""UPDATE players SET food=food-?,materials=materials-?,energy=energy-?
               WHERE id=? AND food>=? AND materials>=? AND energy>=?""",
               (cost["food"],cost["materials"],cost["energy"],pid,
                cost["food"],cost["materials"],cost["energy"])).rowcount
    if changed!=1:fail(409,"INSUFFICIENT_RESOURCES","Not enough ordinary game resources.")

def handle_unit_action(store,pid,typ,payload,now):
    db=store.db
    if typ=="UNIT_PRODUCE":
        require_fields(payload,{"kind"})
        kind=payload["kind"]
        if kind not in CATALOG:fail(400,"INVALID_UNIT_KIND","Unknown fictional game unit.")
        if db.execute("SELECT COUNT(*) FROM game_units WHERE owner_id=?",(pid,)).fetchone()[0]>=LIMIT:
            fail(409,"UNIT_LIMIT","Fictional unit roster is full.")
        c=CATALOG[kind]
        _charge(db,pid,c["production_cost"])
        uid="u_"+secrets.token_hex(12)
        ends=now+c["production_seconds"]
        db.execute("INSERT INTO game_units(id,owner_id,kind,status,created_at,available_at) VALUES(?,?,?,'producing',?,?)",(uid,pid,kind,now,ends))
        store.event("UNIT_PRODUCE","A resident started producing a fictional game unit.",now)
        return {"result":"unit_producing","unit_id":uid,"kind":kind,"status":"producing","available_at":iso(ends)}
    if typ=="UNIT_REPAIR":
        require_fields(payload,{"unit_id"})
        # Ownership query intentionally hides a foreign unit's actual status.
        row=db.execute("SELECT * FROM game_units WHERE id=? AND owner_id=?",(payload["unit_id"],pid)).fetchone()
        if not row:fail(404,"UNIT_NOT_FOUND","No such personal game unit.")
        if row["status"]!="damaged":fail(409,"UNIT_NOT_DAMAGED","Only damaged personal units can be repaired.")
        if row["available_at"] is not None and row["available_at"]>now:
            fail(409,"UNIT_COOLDOWN","Wait for the post-contest cooldown before repairing.")
        c=CATALOG[row["kind"]]
        _charge(db,pid,c["repair_cost"])
        ends=now+c["repair_seconds"]
        db.execute("UPDATE game_units SET status='repairing',available_at=? WHERE id=? AND owner_id=?",(ends,row["id"],pid))
        store.event("UNIT_REPAIR","A resident started repairing a fictional game unit.",now)
        return {"result":"unit_repairing","unit_id":row["id"],"kind":row["kind"],"status":"repairing","available_at":iso(ends)}
    fail(400,"INVALID_INPUT","Unknown game unit action.")

def lock_ready_units(db,pid,contest_id)->int:
    # Authority chooses ready units in stable order, never more than the capped
    # contribution. The contest snapshots power before this lock; unused units
    # do not take damage or cooldown. A partial final contribution uses that unit.
    left=CONTRIBUTION_CAP
    total=0
    for row in _ready(db,pid):
        if left<=0:break
        pts=min(left,CATALOG[row["kind"]]["power"])
        changed=db.execute("UPDATE game_units SET status='engaged',contest_id=? WHERE id=? AND owner_id=? AND status='ready'",
                           (contest_id,row["id"],pid)).rowcount
        if changed!=1:raise RuntimeError("Ready unit lock changed inside server transaction.")
        db.execute("INSERT INTO unit_contest_participation(contest_id,unit_id,owner_id,points) VALUES(?,?,?,?)",
                   (contest_id,row["id"],pid,pts))
        left-=pts
        total+=pts
    if total:
        # Hidden server-generated seed is persisted once. Repeated requests
        # cannot reroll; neither user nor client chooses chance inputs.
        db.execute("INSERT OR IGNORE INTO unit_contest_seeds(contest_id,seed) VALUES(?,?)",(contest_id,secrets.token_hex(32)))
    return total

def damage_roll(seed,contest_id,uid)->int:
    # Reproducible abstract-game chance after the server seed is fixed.
    raw=hashlib.sha256(f"{seed}:{contest_id}:{uid}".encode()).digest()
    return int.from_bytes(raw[:8],"big")%100

def settle_units(db,contest_id,now,*,rejected=False,tied=False)->dict:
    rows=db.execute("""SELECT unit_id,owner_id FROM unit_contest_participation
                  WHERE contest_id=? AND outcome='engaged' ORDER BY unit_id""",(contest_id,)).fetchall()
    seed=db.execute("SELECT seed FROM unit_contest_seeds WHERE contest_id=?",(contest_id,)).fetchone()
    if rows and not seed:raise RuntimeError("Missing server contest settlement seed.")
    totals={"participating_units":len(rows),"damaged_units":0,"cooldown_units":0,"released_units":0}
    for row in rows:
        uid=row["unit_id"]
        if rejected:
            status="ready";outcome="released";ends=None
        elif not tied and damage_roll(seed["seed"],contest_id,uid)<DAMAGE_PERCENT:
            status="damaged";outcome="damaged";ends=now+COOLDOWN_SECONDS
        else:
            status="cooldown";outcome="cooldown";ends=now+COOLDOWN_SECONDS
        changed=db.execute("""UPDATE game_units SET status=?,contest_id=NULL,available_at=?
                   WHERE id=? AND owner_id=? AND contest_id=? AND status='engaged'""",
                   (status,ends,uid,row["owner_id"],contest_id)).rowcount
        if changed!=1:raise RuntimeError("Contest unit lock mismatch.")
        db.execute("UPDATE unit_contest_participation SET outcome=?,resolved_at=? WHERE contest_id=? AND unit_id=? AND outcome='engaged'",
                   (outcome,now,contest_id,uid))
        totals[outcome+"_units"]+=1
    return totals
