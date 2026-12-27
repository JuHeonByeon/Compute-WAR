"""Private v4 city federation API. Run with uvicorn backend.city_main:app --host 127.0.0.1."""
from __future__ import annotations
from contextlib import asynccontextmanager
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from typing import Literal
from .game import GameError, fail, iso
from .city_game import CityStore
from .city_governance import GovError

ROOT = Path(__file__).resolve().parent.parent
_store: CityStore | None = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _store
    # Fail closed if real H3 map is unavailable, no fictional fallback geography.
    db=os.getenv("CW_V4_DATABASE")
    if not db:
        data_dir=ROOT/"runtime"
        data_dir.mkdir(exist_ok=True)
        db=str(data_dir/"cities_v4.sqlite3")
    if db!=":memory:":
        Path(db).expanduser().resolve().parent.mkdir(parents=True,exist_ok=True)
    _store=CityStore(db)
    try:
        yield
    finally:
        _store.db.close()
        _store=None

app=FastAPI(title="Compute War v4 city federation demo",version="4.0",lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

def store()->CityStore:
    if _store is None:fail(503,"TEMPORARY_UNAVAILABLE","Local game is not ready.")
    assert _store is not None
    return _store

def get_db()->sqlite3.Connection:
    return store().db

def get_current_version()->int:
    return store().version()

def android_marker(request:Request)->bool:
    # Local test convention, not cryptographic attestation of an Android app.
    return ("computewarandroid/4.0" in request.headers.get("user-agent","").lower()
            or request.headers.get("x-compute-war-client","").strip().lower()=="android")

def get_session(request:Request)->dict:
    session=store().session(request.headers.get("authorization"))
    if android_marker(request) and session["client_scope"]!="android":
        fail(403,"CLIENT_SCOPE_MISMATCH","Android game requests require an Android-scoped session.")
    return session

def get_compute_session(request:Request)->dict:
    session=get_session(request)
    if session["client_scope"]=="android":
        fail(403,"ANDROID_COMPUTE_DISABLED","Compute tests are disabled for Android sessions.")
    return session

def update_capacity(player_id:str,tier:str,bonus:float,connection=None):
    return store().update_capacity(player_id,tier,bonus,connection=connection)

def error(code:str,message:str,status:int):
    return JSONResponse({"ok":False,"error":{"code":code,"message":message},"version":None if _store is None else _store.version()},status_code=status)

@app.exception_handler(GameError)
async def game_exception(request,exc):
    return error(exc.code,exc.message,exc.status)

@app.exception_handler(GovError)
async def governance_exception(request,exc):
    return error(exc.code,exc.message,exc.status)

@app.exception_handler(RequestValidationError)
async def validation_exception(request,exc):
    return error("INVALID_INPUT","Invalid request fields or values.",400)

@app.exception_handler(sqlite3.OperationalError)
async def sqlite_exception(request,exc):
    # Intentionally omit backend exception payload.
    return error("TEMPORARY_UNAVAILABLE","Local data store is temporarily unavailable.",503)

def local_name(host):
    try:
        parsed=urlsplit("http://"+host)
        # Access .port explicitly: urlsplit accepts a syntactically invalid port
        # until this property is evaluated.
        port=parsed.port
        return (port is None or 1<=port<=65535) and parsed.hostname in ("localhost","127.0.0.1","::1","testserver") and not parsed.username and not parsed.password and not parsed.path and not parsed.query and not parsed.fragment
    except ValueError:
        return False

def local_origin(origin):
    try:
        parsed=urlsplit(origin)
        return parsed.scheme in ("http","https") and local_name(parsed.netloc) and not parsed.path and not parsed.query and not parsed.fragment
    except ValueError:
        return False

@app.middleware("http")
async def local_guard(request:Request,call_next):
    # Defensive Host/Origin controls, in addition to loopback binding.
    if not local_name(request.headers.get("host","")):
        return error("FORBIDDEN","Only the local demo host is allowed.",403)
    origin=request.headers.get("origin")
    if origin and not local_origin(origin):
        return error("FORBIDDEN","External origins are not allowed.",403)
    if request.method in ("POST","PUT","PATCH","DELETE"):
        length=request.headers.get("content-length")
        if length is not None:
            try:
                if not 0<=int(length)<=8192:return error("INVALID_INPUT","Request too large.",400)
            except ValueError:
                return error("INVALID_INPUT","Invalid content length.",400)
        # Reject unsupported representation before parsing; browser JSON requests
        # should include Content-Type, except empty POST/logout.
        if length and int(length)>0 and request.headers.get("content-type","").split(";")[0].strip().lower()!="application/json":
            return error("INVALID_INPUT","JSON request expected.",400)
    response=await call_next(request)
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    return response

class BoundedBodyMiddleware:
    """Bound body size before framework parsing, including chunked requests."""
    def __init__(self, app, limit=8192):
        self.app,self.limit=app,limit
    async def __call__(self, scope, receive, send):
        if scope["type"]!="http" or scope["method"] not in ("POST","PUT","PATCH","DELETE"):
            return await self.app(scope,receive,send)
        chunks=[]
        size=0
        while True:
            msg=await receive()
            if msg["type"]=="http.disconnect":
                return
            if msg["type"]!="http.request":
                return await error("INVALID_INPUT","Invalid HTTP request.",400)(scope,receive,send)
            piece=msg.get("body",b"")
            size+=len(piece)
            if size>self.limit:
                return await error("INVALID_INPUT","Request too large.",400)(scope,receive,send)
            chunks.append(piece)
            if not msg.get("more_body",False):
                break
        complete=False
        async def replay():
            nonlocal complete
            if not complete:
                complete=True
                return {"type":"http.request","body":b"".join(chunks),"more_body":False}
            return await receive()
        return await self.app(scope,replay,send)

app.add_middleware(BoundedBodyMiddleware)

class SessionBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    city_id: Literal["wonju","chuncheon","gangneung"]
    platform: Literal["desktop","mobile"]
    invite_code: str | None = Field(default=None,max_length=32)

class ActionBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action_id: str=Field(min_length=8,max_length=100,pattern=r"^[a-zA-Z0-9_-]+$")
    expected_version: StrictInt=Field(ge=0,le=2**53-1)
    type: Literal["CLAIM","BUILD","RESEARCH","MOCK_SLOT","INVITE_CLAIM","COIN_REDEEM","UNIT_PRODUCE","UNIT_REPAIR","ELECTION_OPEN","ELECTION_NOMINATE","ELECTION_VOTE","ELECTION_FINALIZE","PROPOSAL_OPEN","PROPOSAL_VOTE","PROPOSAL_FINALIZE","CONTEST_SUPPORT","CONTEST_FINALIZE"]
    payload: dict[str,Any]

router=APIRouter(prefix="/api/v4")

@router.get("/health")
async def health():
    return {"status":"ok","build":"4.0.0-local","db_ready":_store is not None,"map_ready":_store is not None}

@router.get("/map")
async def map_data():
    return store().geo

@router.post("/session")
async def start_session(body:SessionBody,request:Request):
    scope="android" if android_marker(request) else "web"
    return store().create_session(body.city_id,body.platform,body.invite_code,client_scope=scope)

@router.post("/logout")
async def end_session(request:Request):
    session=get_session(request)
    with store().transaction():
        # Compute route is mandatory when its module exists. Absence is explicitly handled for incremental dev.
        if revoke_session is not None:
            revoke_session(get_db(), session["id"])
        store().logout(session)
    return {"ok":True,"version":get_current_version(),"data":{"logged_out":True}}

@router.get("/state")
async def current_state(request:Request):
    return store().state(get_session(request))

@router.post("/actions")
async def post_action(body:ActionBody, request:Request):
    # Malformed values rejected before canonical hash/SQL transaction.
    if len(body.payload)>3 or any(not isinstance(v,(str,bool)) or (isinstance(v,str) and len(v)>100) for v in body.payload.values()):
        return error("INVALID_INPUT","Invalid action payload.",400)
    return store().action(get_session(request),body.action_id,body.expected_version,body.type,body.payload)

@router.get("/cities")
async def cities():
    store().tick()
    return {"cities":store().public_cities(),"version":get_current_version()}

@router.get("/eventlog")
async def eventlog(request:Request,after:int=0):
    get_session(request);store().tick()
    if after<0 or after>2**53-1:fail(400,"INVALID_INPUT","Invalid event cursor.")
    rows=[{**dict(row),"time":iso(row["time"])} for row in get_db().execute("SELECT * FROM events WHERE id>? ORDER BY id LIMIT 50",(after,))]
    return {"events":rows,"next_cursor":rows[-1]["id"] if rows else after}

# Keep own router and compute router at same prefix; do not mask internal import errors.
try:
    from .compute import create_router,revoke_session
except ModuleNotFoundError as exc:
    if exc.name!="backend.compute":
        raise
    revoke_session = None
else:
    router.include_router(create_router(get_compute_session,get_db,get_current_version,update_capacity))
app.include_router(router)

# Production build served locally if it exists, for standalone private demo.
# Vite dev uses a same-origin proxy. No external static resources served.
from fastapi.staticfiles import StaticFiles
dist=ROOT/"frontend"/"dist"
if dist.is_dir() and (dist/"index.html").is_file():
    app.mount("/",StaticFiles(directory=dist,html=True),name="frontend")
