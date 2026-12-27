import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import WorldMap from './WorldMap'
import ComputePanel from './ComputePanel'

type Platform = 'desktop' | 'mobile'
type Region = { id: string; faction_id: string | null; level: number; protected_until: string | null }
type Faction = { id: string; name: string; color: string; score: number; power: number }
type Player = {
  id: string; alias: string; faction_id: string; platform: Platform;
  resources: { food: number; materials: number; energy: number }
  research_level: number; power: number; capacity_tier: string; compute_bonus: number; paid_bonus: number; free_bonus: number;
  research_due_at?: string | null; cooldown_until?: string | null; has_built?: boolean; free_claimed?: boolean
}
type Petition = { id: string; region_id: string; supports: number; required: number; proposer_id: string; supported?: boolean; npc_supports?: number }
type GameEvent = { id: string | number; type: string; message: string; time: string }
type GameState = {
  version: number;
  server_time: string;
  season: { id: string; status: string; ends_at: string };
  me: Player;
  regions: Region[];
  factions: Faction[];
  petition: Petition | null;
  events: GameEvent[];
  capital_id: string | null;
  map_radius?: number; expansion_stage?: number;
}
type MapFeature = { id: string; geometry: unknown; properties: { id: string; neighbors: string[]; name: string; spawn_faction: string | null; claimable: boolean; center: [number, number] } }
type MapData = { type: 'FeatureCollection'; features: MapFeature[] }
type ActionType = 'BUILD' | 'RESEARCH' | 'COMPETE' | 'INDEPENDENCE_PROPOSE' | 'INDEPENDENCE_SUPPORT' | 'INDEPENDENCE_FINALIZE' | 'MOCK_BOOST' | 'FREE_BOOST'
type View = 'world' | 'city' | 'research' | 'independence' | 'rank' | 'store' | 'compute' | 'settings'
type Notice = { type: 'success' | 'error' | 'info'; title: string; message: string }
type ActionResult = { ok: boolean; version: number; data: {result: string; won?: boolean; attacker_power?: number; defender_power?: number; level?: number} }
type PlayerRank = { id:string; alias:string; score:number; rank:number }

const API = '/api/v1'
const SESSION_KEY = 'compute-war-v3-session'
const number = (value?: number) => Number.isFinite(value) ? Math.round(value!).toLocaleString('ko-KR') : '—'
const capacityLabel=(tier?:string)=>({MOBILE_DEMO:'모바일 데모',DESKTOP_HIGH_DEMO:'PC 상급',DESKTOP_MID_DEMO:'PC 중급',DESKTOP_LOW_DEMO:'PC 기본',BASE:'기본',baseline:'기본'}[tier??'BASE']??'검증 등급')
const percentage = (n?: number) => `+${Math.round((Number.isFinite(n) ? n! : 0) * 100)}%`
const safeTime = (time?: string) => time && Number.isFinite(Date.parse(time)) ? new Date(time).toLocaleTimeString('ko-KR', {hour12:false, hour:'2-digit', minute:'2-digit', second:'2-digit'}) : '—'
const remaining = (until: string | null | undefined, now: number) => until && Number.isFinite(Date.parse(until)) ? Math.max(0, Math.ceil((Date.parse(until) - now) / 1000)) : 0
const clockLabel = (s: number) => `${Math.floor(s / 60).toString().padStart(2,'0')}:${(s % 60).toString().padStart(2,'0')}`
const factions = [
  { id:'aster', title:'ASTER', subtitle:'아스테르 연합', color:'#4DCEBE', desc:'균형 잡힌 국가에서 시작합니다.', glyph:'A'},
  { id:'novaris', title:'NOVARIS', subtitle:'노바리스 공화국', color:'#D2A25F', desc:'새로운 영토에 도전합니다.', glyph:'N'},
  { id:'vesper', title:'VESPER', subtitle:'베스퍼 동맹', color:'#A79BE8', desc:'협력과 성장의 길을 택합니다.', glyph:'V'},
] as const

const NAV: {id:View; label:string; sub:string; icon:string}[] = [
  {id:'world',label:'세계 지도',sub:'World map',icon:'map'},
  {id:'city',label:'도시 & 생산',sub:'Production',icon:'city'},
  {id:'research',label:'기술 연구',sub:'Research',icon:'research'},
  {id:'independence',label:'독립 국가',sub:'Independence',icon:'flag'},
  {id:'rank',label:'국가 랭킹',sub:'Leaderboard',icon:'rank'},
  {id:'compute',label:'연산 네트워크',sub:'Compute network',icon:'chip'},
  {id:'store',label:'상점 (모의)',sub:'Mock store',icon:'box'},
  {id:'settings',label:'설정',sub:'Settings',icon:'settings'},
]
function Icon({name,size=20, className=''}:{name:string;size?:number;className?:string}) {
  let path:ReactNode
  switch(name) {
    case 'map': path=<><path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3z"/><path d="M9 3v15M15 6v15"/></>;break
    case 'city':path=<><path d="M3 21h18M5 21V9h5v12M10 21V3h9v18"/><path d="M13 7h3M13 11h3M13 15h3"/></>;break
    case 'research':path=<><path d="M9 3h6M10 3v7L4 20a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1l-6-10V3"/><path d="M7 16h10"/></>;break
    case 'flag':path=<><path d="M5 22V4m0 0c4-4 10 4 15 0v12c-5 4-11-4-15 0"/></>;break
    case 'rank':path=<><path d="M3 21h18M4 21V13h5v8M9 21V5h6v16M15 21V9h5v12"/></>;break
    case 'chip':path=<><rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/></>;break
    case 'box':path=<><path d="m12 3 9 5-9 5-9-5 9-5zM3 8v9l9 5 9-5V8M12 13v9"/></>;break
    case 'settings':path=<><path d="m10 2-.7 3-2 .8-2.6-1.6-2 3.5 2.2 2v2.8l-2.2 2 2 3.5 2.6-1.6 2 .8.7 3h4l.7-3 2-.8 2.6 1.6 2-3.5-2.2-2v-2.8l2.2-2-2-3.5-2.6 1.6-2-.8-.7-3z"/><circle cx="12" cy="11.5" r="3"/></>;break
    case 'food':path=<><path d="M12 21v-9M12 14C4 14 3 7 3 3c5 0 9 3 9 9 0-6 4-9 9-9 0 4-1 11-9 11"/></>;break
    case 'materials':path=<><path d="m12 3 9 5-9 5-9-5zM3 12l9 5 9-5M3 16l9 5 9-5"/></>;break
    case 'energy':path=<path d="m13 2-9 12h7l-1 8 10-13h-7z"/>;break
    case 'power':path=<><circle cx="12" cy="12" r="8"/><path d="M12 2v5m0 10v5M2 12h5m10 0h5"/><circle cx="12" cy="12" r="2"/></>;break
    case 'expand':path=<><path d="M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6"/><path d="m4 4 6 6m10-6-6 6m6 10-6-6M4 20l6-6"/></>;break
    case 'clock':path=<><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>;break
    case 'refresh':path=<><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 8a7 7 0 0 1 12-2l2 6M4 12l2 6a7 7 0 0 0 12-2"/></>;break
    case 'chevron':path=<path d="m9 18 6-6-6-6"/>;break
    case 'check':path=<path d="m5 12 4 4L19 6"/>;break
    case 'close':path=<path d="m6 6 12 12M18 6 6 18"/>;break
    case 'alert':path=<><path d="m12 3 10 18H2z"/><path d="M12 9v5m0 3v1"/></>;break
    case 'lock':path=<><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4M12 15v2"/></>;break
    case 'mobile':path=<><rect x="6" y="2" width="12" height="20" rx="2"/><path d="M10 18h4"/></>;break
    case 'desktop':path=<><rect x="3" y="3" width="18" height="14" rx="2"/><path d="M12 17v4m-5 0h10"/></>;break
    case 'logout':path=<><path d="M10 4H4v16h6m3-4 4-4-4-4m4 4H8"/></>;break
    default:path=<circle cx="12" cy="12" r="8"/>
  }
  return <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{path}</svg>
}
function Logo(){return <div className="brand"><svg width="36" height="42" viewBox="0 0 40 44" aria-hidden="true"><path d="M20 1 39 11v22L20 43 1 33V11Z" fill="none" stroke="#4dcebe" strokeWidth="2"/><path d="M20 7 32 14v16l-12 7-12-7V14Z" fill="#4dcebe" opacity=".18"/><path d="M11 15 20 10l9 5v5l-9-5-4 2v10l4 2 9-5v5l-9 5-9-5z" fill="#4dcebe"/></svg><div><span>COMPUTE<span className="brand-accent"> WAR</span></span><small>GEOSTRATEGY NETWORK</small></div></div>}

class ApiError extends Error {
  code:string
  status:number
  constructor(code:string,message:string,status:number) {super(message);this.code=code;this.status=status}
}
const errorText:Record<string,string> = {
  STALE_VERSION:'세계 상태가 갱신되었습니다. 최신 상태를 확인하고 다시 선택하세요.',
  SESSION_REQUIRED:'세션이 종료되었습니다. 다시 접속하세요.', INVALID_INPUT:'요청을 확인해 주세요.',
  FORBIDDEN:'이 작업을 실행할 권한이 없습니다.', INSUFFICIENT_RESOURCES:'자원이 부족합니다.',
  NOT_ADJACENT:'내 영토에 인접한 블록만 선택할 수 있습니다.', COOLDOWN:'다음 경쟁까지 기다려 주세요.',
  PROTECTED_REGION:'보호 중인 영토입니다.', GAME_FINISHED:'이번 시즌은 종료되었습니다.',
  STATE_CONFLICT:'영토 상태가 바뀌었습니다. 다시 확인해 주세요.', RATE_LIMIT:'잠시 후 다시 시도하세요.',
  DUPLICATE_SUPPORT:'이미 지지했습니다.', REGION_NOT_FOUND:'확장 가능한 영역을 찾을 수 없습니다.',
  TEMPORARY_UNAVAILABLE:'서버가 일시적으로 응답하지 않습니다. 다시 시도하세요.'
}
async function api<T>(path:string, token?:string|null, body?:unknown, signal?:AbortSignal):Promise<T>{
  const headers:Record<string,string>={Accept:'application/json'}
  if(token) headers.Authorization=`Bearer ${token}`
  if (body!==undefined) headers['Content-Type']='application/json'
  const res=await fetch(API+path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:JSON.stringify(body),signal,cache:'no-store'})
  let payload:any
  try {payload=await res.json()} catch {throw new ApiError('BAD_RESPONSE','서버 응답 형식이 올바르지 않습니다.',res.status)}
  if (!res.ok || payload?.ok===false) {
    const e=payload?.error ?? payload?.detail?.error ?? payload?.detail
    const code=typeof e?.code==='string'?e.code:'HTTP_'+res.status
    const message=errorText[code] || (typeof e?.message==='string'?e.message:(typeof e==='string'?e:'요청이 실패했습니다.'))
    throw new ApiError(code,message,res.status)
  }
  return payload as T
}
function getToken(){try{return sessionStorage.getItem(SESSION_KEY)}catch{return null}}
function persistToken(value:string|null){try{if(value)sessionStorage.setItem(SESSION_KEY,value);else sessionStorage.removeItem(SESSION_KEY)}catch{/* storage disabled: session can run in memory */}}
function newActionId(){return globalThis.crypto.randomUUID()}
function userError(e:unknown){return e instanceof Error ? e.message : '알 수 없는 문제가 발생했습니다.'}

function Stat({label,value,icon,accent}:{label:string;value:number;icon:string;accent:string}){return <div className="hud-stat"><span className={'hud-icon '+accent}><Icon name={icon} size={19}/></span><div><small>{label}</small><strong>{number(value)}</strong></div></div>}
function PanelHeading({eyebrow,title,description,action}:{eyebrow:string;title:string;description?:string;action?:ReactNode}){return <div className="panel-heading"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2>{description&&<p>{description}</p>}</div>{action}</div>}
function ActionButton({children,onClick,disabled=false,primary=false,icon,reason}:{children:ReactNode;onClick:()=>void;disabled?:boolean;primary?:boolean;icon?:string;reason?:string}){return <div className="action-slot"><button className={primary?'btn btn-primary':'btn btn-secondary'} disabled={disabled} onClick={onClick} type="button">{icon&&<Icon name={icon} size={17}/>}<span>{children}</span><Icon name="chevron" className="btn-chevron" size={16}/></button>{disabled&&reason&&<small className="disabled-reason">{reason}</small>}</div>}
function FactionMark({faction,size=32}:{faction:{name?:string;color:string;id:string};size?:number}){return <span className="faction-mark" style={{'--faction':faction.color,width:size,height:size} as React.CSSProperties}>{(faction.name??faction.id).slice(0,1).toUpperCase()}</span>}
function EmptyPanel({onSelect}:{onSelect?:()=>void}){return <div className="empty-state"><span className="empty-icon"><Icon name="map" size={32}/></span><h3>영토를 선택하세요</h3><p>지도에서 육각형 블록을 선택하면 소유권과 인접 지역, 실행 가능한 명령이 표시됩니다.</p>{onSelect&&<button className="btn btn-secondary" onClick={onSelect}>내 시작 영토</button>}</div>}
function ErrorBar({notice,onClose}:{notice:Notice;onClose:()=>void}){return <div className={'notice notice-'+notice.type} role={notice.type==='error'?'alert':'status'}><Icon name={notice.type==='error'?'alert':notice.type==='success'?'check':'flag'} size={18}/><div><strong>{notice.title}</strong><p>{notice.message}</p></div><button className="icon-button" aria-label="알림 닫기" onClick={onClose}><Icon name="close" size={16}/></button></div>}

function Lobby({geojson,loading,error,onJoin,onRetry}:{geojson:MapData|null;loading:boolean;error:string|null;onJoin:(faction:string,platform:Platform)=>void;onRetry:()=>void}){
  const [chosen,setChosen]=useState<string>('aster')
  const mobile=typeof window!=='undefined' && window.matchMedia('(max-width: 760px)').matches
  const [platform,setPlatform]=useState<Platform>(mobile?'mobile':'desktop')
  return <div className="lobby"><div className="lobby-backdrop">{geojson&&<WorldMap geojson={geojson} regions={[]} factions={factions.map(f=>({id:f.id,name:f.title,color:f.color}))} selectedId={null} capitalId={null} onSelect={()=>{}} follow={false}/>}</div><div className="lobby-shade"/><header className="lobby-header"><Logo/><span className="badge local-badge"><span className="status-dot"/> 비공개 로컬 데모</span></header>
    <main className="lobby-content"><section className="lobby-intro"><div className="eyebrow"><span className="tiny-line"/> SEASON 01 · TERRITORY PROTOCOL</div><h1>한 블록에서<br/><em>세계를 넓히다.</em></h1><p>실제 지리 위에서 작은 육각형 영토를 발전시키고, 다른 가상 국가와 영향력을 경쟁하세요.</p><div className="lobby-features"><span><Icon name="map"/> 실제 세계지도</span><span><Icon name="expand"/> 인접 영토 확장</span><span><Icon name="chip"/> 선택형 연산</span></div><div className="lobby-warning"><Icon name="lock"/><span>연산 참여는 기본 OFF입니다. 게임은 연산 없이도 플레이할 수 있으며, 실제 결제나 고객 작업은 없습니다.</span></div></section>
    <section className="lobby-card"><div className="step-label"><span>01</span> SELECT FACTION</div><h2>어느 국가에서 시작할까요?</h2><p>가상의 국가를 선택하고 원주 인근의 데모 영토에서 시작합니다.</p>
      <div className="faction-options">{factions.map(f=><button key={f.id} className={'faction-option'+(chosen===f.id?' chosen':'')} style={{'--faction':f.color} as React.CSSProperties} onClick={()=>setChosen(f.id)} aria-pressed={chosen===f.id} disabled={loading}><FactionMark faction={{id:f.id,name:f.title,color:f.color}} size={44}/><span><strong>{f.subtitle}</strong><small>{f.title} · {f.desc}</small></span><span className="radio-dot"/>{chosen===f.id&&<Icon name="check" size={16}/>}</button>)}</div>
      <div className="step-label"><span>02</span> DEVICE PROFILE</div><div className="profile-options">{(['desktop','mobile'] as const).map(p=><button key={p} className={'profile-option'+(platform===p?' chosen':'')} onClick={()=>setPlatform(p)} aria-pressed={platform===p} disabled={loading}><Icon name={p}/><strong>{p==='desktop'?'데스크톱':'모바일'}</strong><small>연산 보너스 상한 {p==='desktop'?'+50%':'+10%'}</small></button>)}</div>
      <p className="profile-disclaimer">프로필 선택은 데모용입니다. 실제 성능 측정이나 기기 인증은 별도이며, 시작 공격력은 기본값입니다.</p>
      {error&&<div className="lobby-error" role="alert"><Icon name="alert"/>{error}<button className="btn-text" onClick={onRetry}>재시도</button></div>}
      <button className="btn btn-primary start-button" disabled={loading||!geojson} onClick={()=>onJoin(chosen,platform)}><span>{loading?'연결 중…':'게임 시작'}</span><Icon name="chevron"/></button>
      {!geojson&&!error&&<p className="muted">서버에서 영토 데이터를 불러오는 중입니다.</p>}
      <footer>가상 국가 전략 · 15분 데모 목표 · 위치 권한 불필요</footer>
    </section></main><div className="lobby-bottom">COMPUTE WAR ALPHA <span>NO REAL PAYMENTS · NO BACKGROUND COMPUTE</span></div></div>
}
function ActionRow({title,detail,value,children}:{title:string;detail:string;value?:string;children:ReactNode}) {return <article className="feature-card"><div className="feature-card-title"><div><h3>{title}</h3><p>{detail}</p></div>{value&&<span className="big-value">{value}</span>}</div>{children}</article>}

export default function App(){
  const [token,setToken]=useState<string|null>(getToken)
  const [state,setState]=useState<GameState|null>(null)
  const [geojson,setGeojson]=useState<MapData|null>(null)
  const [view,setView]=useState<View>('world')
  const [selectedId,setSelectedId]=useState<string|null>(null)
  const [sourceId,setSourceId]=useState<string|null>(null)
  const [follow,setFollow]=useState(true)
  const [pending,setPending]=useState(false)
  const [joining,setJoining]=useState(false)
  const [lobbyError,setLobbyError]=useState<string|null>(null)
  const [connection,setConnection]=useState<'loading'|'online'|'offline'>('loading')
  const [notice,setNotice]=useState<Notice|null>(null)
  const [confirm,setConfirm]=useState<{type:ActionType;payload:Record<string,unknown>;title:string;detail:string}|null>(null)
  const [showActivity,setShowActivity]=useState(true)
  const [now,setNow]=useState(Date.now())
  const [mobileSidebar,setMobileSidebar]=useState(false)
  const [playerRanks,setPlayerRanks]=useState<PlayerRank[]>([])
  const [rankError,setRankError]=useState(false)
  const actionPending=useRef(false)
  const tokenRef=useRef(token)
  const stateRef=useRef<GameState|null>(state)
  const requestId=useRef(0)
  const mapRequestId=useRef(0)
  const [mapSyncError,setMapSyncError]=useState(false)
  const loadMap=useCallback(async(expectedCount?:number,signal?:AbortSignal)=>{
    const id=++mapRequestId.current
    try {
      const m=await api<MapData>('/map',null,undefined,signal)
      if(m.type!=='FeatureCollection'||!Array.isArray(m.features))throw new Error('영토 지도 계약 형식이 올바르지 않습니다.')
      if(signal?.aborted||id!==mapRequestId.current)return
      const required=Math.max(expectedCount??0,stateRef.current?.regions.length??0)
      if(m.features.length<required)throw new Error('확장된 지도 데이터를 확인 중입니다.')
      setGeojson(m);setLobbyError(null);setMapSyncError(false)
    } catch(e) {
      if(signal?.aborted||id!==mapRequestId.current)return
      if(stateRef.current){setMapSyncError(true)}else{setLobbyError('지도 데이터를 불러오지 못했습니다. '+userError(e))}
    }
  },[])
  useEffect(()=>{const c=new AbortController();void loadMap(undefined,c.signal);return()=>c.abort()},[loadMap])
  // Server materializes new hex rings transactionally; refresh geometry only when the state count changes.
  // Requests are sequence-guarded so a slower, older /map response cannot restore a previous district.
  useEffect(()=>{
    const target=state?.regions.length??0
    if(!target||geojson?.features.length===target)return
    const controller=new AbortController()
    let busy=false
    const sync=async()=>{if(busy||controller.signal.aborted||document.hidden)return;busy=true;try{await loadMap(target,controller.signal)}finally{busy=false}}
    void sync()
    const retry=window.setInterval(sync,2000)
    document.addEventListener('visibilitychange',sync)
    return()=>{controller.abort();window.clearInterval(retry);document.removeEventListener('visibilitychange',sync)}
  },[state?.regions.length,geojson?.features.length,loadMap])
  const clearSession=useCallback(()=>{
    tokenRef.current=null;persistToken(null);setToken(null);stateRef.current=null;setState(null);setSelectedId(null);setSourceId(null);setView('world');setFollow(true);setConnection('loading');setConfirm(null);setPending(false);actionPending.current=false;setPlayerRanks([]);setRankError(false)
  },[])
  const refreshState=useCallback(async(rawToken=tokenRef.current,signal?:AbortSignal)=>{
    if(!rawToken)return
    const id=++requestId.current
    try{
      const s=await api<GameState>('/state',rawToken,undefined,signal)
      if(tokenRef.current!==rawToken||signal?.aborted)return
      if(!Array.isArray(s.regions)||!s.me||typeof s.version!=='number')throw new Error('세계 상태 계약 오류')
      // Concurrent requests cannot move state backward, even after slower responses.
      if(!stateRef.current||s.version>=stateRef.current.version){stateRef.current=s;setState(s)}
      if(id>=requestId.current-1)setConnection('online')
      setSelectedId(old=>old&&s.regions.some(r=>r.id===old)?old:s.capital_id)
    }catch(e){
      if(signal?.aborted||tokenRef.current!==rawToken)return
      if(e instanceof ApiError&&e.status===401){clearSession();setLobbyError('세션이 만료되었습니다. 국가를 선택하고 다시 시작하세요.');return}
      if(id>=requestId.current-1)setConnection('offline')
    }
  },[clearSession])
  useEffect(()=>{
    if(!token)return
    const controller=new AbortController();let inflight=false
    const check=async()=>{if(document.visibilityState==='hidden'||inflight)return;inflight=true;try{await refreshState(token,controller.signal)}finally{inflight=false}}
    void check();const interval=window.setInterval(check,1600);document.addEventListener('visibilitychange',check)
    return()=>{controller.abort();window.clearInterval(interval);document.removeEventListener('visibilitychange',check)}
  },[token,refreshState])
  useEffect(()=>{
    if(view!=='rank'||!token)return
    const c=new AbortController()
    api<{players:PlayerRank[]}>('/leaderboard',token,undefined,c.signal).then(r=>{if(!c.signal.aborted){setPlayerRanks(Array.isArray(r.players)?r.players:[]);setRankError(false)}}).catch(()=>{if(!c.signal.aborted)setRankError(true)})
    return()=>c.abort()
  },[view,token,state?.version])
  useEffect(()=>{const timer=window.setInterval(()=>setNow(Date.now()),500);return()=>window.clearInterval(timer)},[])
  useEffect(()=>{if(!notice)return;const t=window.setTimeout(()=>setNotice(null),notice.type==='error'?12000:5500);return()=>window.clearTimeout(t)},[notice])
  useEffect(()=>{function esc(e:KeyboardEvent){if(e.key==='Escape'){setConfirm(null);setMobileSidebar(false)}}document.addEventListener('keydown',esc);return()=>document.removeEventListener('keydown',esc)},[])
  const join=async(faction:string,platform:Platform)=>{
    setJoining(true);setLobbyError(null)
    try{const r=await api<{token:string}>('/session',null,{faction_id:faction,platform});if(!r.token)throw new Error('세션 토큰이 반환되지 않았습니다.');tokenRef.current=r.token;persistToken(r.token);setToken(r.token);setConnection('loading');void refreshState(r.token)}
    catch(e){setLobbyError(userError(e))}finally{setJoining(false)}
  }
  const logout=async()=>{
    const t=tokenRef.current;clearSession();setNotice(null);setLobbyError(null)
    // The compute panel is unmounted immediately; API logout also revokes outstanding session work.
    if(t){try{await api('/logout',t,{})}catch{/* local session cleared; server lease times out */}}
  }
  const perform=async(type:ActionType,payload:Record<string,unknown>={})=>{
    const s=stateRef.current,t=tokenRef.current
    if(!s||!t||actionPending.current)return
    actionPending.current=true;setPending(true);setConfirm(null)
    try{
      const r=await api<ActionResult>('/actions',t,{action_id:newActionId(),expected_version:s.version,type,payload})
      if(tokenRef.current!==t)return
      const d=r.data
      let result:Notice={type:'success',title:'명령 확인',message:'서버가 명령을 승인했습니다.'}
      if(d?.result==='won') result={type:'success',title:'영토 확장 성공',message:`서버 판정 ${number(d.attacker_power)} 대 ${number(d.defender_power)}. 육각형 블록을 확보했습니다.`}
      if(d?.result==='held') result={type:'info',title:'상대 영토 유지',message:`서버 판정 ${number(d.attacker_power)} 대 ${number(d.defender_power)}. 이번 경쟁으로 소유권이 변경되지 않았습니다.`}
      if(d?.result==='built') result={type:'success',title:'시설 발전 완료',message:`영토가 Lv.${number(d.level)}에 도달했습니다.`}
      if(d?.result==='research_started') result={type:'success',title:'연구 시작',message:'서버에서 10초 연구를 처리합니다.'}
      if(d?.result==='independent') result={type:'success',title:'독립 확정',message:'새 가상 국가 오로라로 이전했습니다.'}
      if(d?.result==='bonus_activated') result={type:'success',title:'모의 보너스 적용',message:'게임 공격력 +5% 효과. 실제 결제 없음.'}
      setNotice(result);await refreshState(t)
    }
    catch(e){setNotice({type:'error',title:e instanceof ApiError&&e.code==='STALE_VERSION'?'최신 상태 확인 필요':'명령을 실행하지 못했습니다',message:userError(e)});await refreshState(t)}
    finally{actionPending.current=false;setPending(false)}
  }
  const promptAction=(type:ActionType,payload:Record<string,unknown>,title:string,detail:string)=>setConfirm({type,payload,title,detail})
  const select=(id:string)=>{setSelectedId(id);setView('world');setSourceId(null)}
  const features=useMemo(()=>new Map(geojson?.features.map(f=>[f.properties.id??f.id,f])??[]),[geojson])
  const regionIndex=useMemo(()=>new Map(state?.regions.map(r=>[r.id,r])??[]),[state?.regions])
  const selected=selectedId?regionIndex.get(selectedId):undefined
  const selectedFeature=selectedId?features.get(selectedId):undefined
  const myFaction=state?.factions.find(f=>f.id===state.me.faction_id)
  const owned=state?.regions.filter(r=>r.faction_id===state.me.faction_id)??[]
  const ranking=[...(state?.factions??[])].sort((a,b)=>b.score-a.score||a.id.localeCompare(b.id))
  const neighbors=selectedFeature?.properties.neighbors??[]
  const adjacentOwn=neighbors.map(id=>regionIndex.get(id)).filter((r):r is Region=>Boolean(r&&r.faction_id===state?.me.faction_id))
  const from=adjacentOwn.find(r=>r.id===sourceId)??adjacentOwn[0]
  const own=Boolean(selected&&state&&selected.faction_id===state.me.faction_id)
  const owner=state?.factions.find(f=>f.id===selected?.faction_id)
  const active=Boolean(state&&(state.season.status==='active'||state.season.status==='running'||state.season.status==='open'))
  const serverNow=state?.server_time?Date.parse(state.server_time):now
  const displayedNow=Number.isFinite(serverNow)?Math.max(serverNow,Math.min(now,serverNow+5000)):now
  const timeLeft=remaining(state?.season.ends_at,displayedNow)
  const protectedLeft=remaining(selected?.protected_until,displayedNow)
  const cooldown=remaining(state?.me.cooldown_until,displayedNow)
  const researchLeft=remaining(state?.me.research_due_at,displayedNow)
  const disabled=connection!=='online'||pending||!active||timeLeft===0
  const baseReason=connection!=='online'?'서버 연결을 확인해 주세요.':pending?'서버 응답 대기 중':(!active||timeLeft===0)?'시즌이 종료되었습니다.':undefined
  const chooseView=(id:View)=>{setView(id);setMobileSidebar(false)}
  // Faction-based rank means shared territory, not a personal ownership claim.
  const myRank=ranking.findIndex(f=>f.id===state?.me.faction_id)+1
  if(!token)return <Lobby geojson={geojson} loading={joining} error={lobbyError} onJoin={join} onRetry={()=>void loadMap()}/>
  if(!state||!geojson)return <main className="loading-screen"><Logo/><div className="loader-ring"/><h2>{connection==='offline'||lobbyError?'세계를 불러오지 못했습니다':'세계 상태를 준비하고 있습니다'}</h2><p>{lobbyError??'서버 연결 및 영토 데이터를 확인 중입니다.'}</p><div className="button-row"><button className="btn btn-secondary" onClick={()=>{void loadMap();void refreshState()}}><Icon name="refresh"/> 다시 시도</button><button className="btn btn-secondary" onClick={()=>void logout()}>로비로</button></div></main>

  const regionName=(id:string)=>features.get(id)?.properties.name??id
  const ownedChosen=selected&&own?selected:owned.find(r=>r.id===state.capital_id)??owned[0]
  const player=state.me
  const res=player.resources
  const buildReason=baseReason??(!ownedChosen?'발전시킬 영토가 없습니다.':ownedChosen.level>=3?'최대 레벨입니다.':res.materials<30?'재료 30이 필요합니다.':undefined)
  const researchReason=baseReason??(!ownedChosen?'연구할 영토가 없습니다.':researchLeft>0?`연구 진행 중 · ${researchLeft}초 남음`:player.research_level>=3?'최대 연구 레벨입니다.':res.materials<20||res.energy<20?'재료 20 및 에너지 20이 필요합니다.':undefined)
  const competeReason=baseReason??(!selectedFeature?.properties.claimable?'이 블록은 점령 대상이 아닙니다.':!from?'내 국가의 인접 영토가 필요합니다.':protectedLeft>0?`신규 국가 보호 · ${protectedLeft}초 남음`:cooldown>0?`경쟁 대기 · ${cooldown}초 남음`:res.materials<10||res.energy<15?'재료 10 및 에너지 15가 필요합니다.':undefined)
  const independenceReason=baseReason??(state.petition?'이미 진행 중인 독립 신청이 있습니다.':!selected||selected.faction_id!==null?'중립 영토를 선택하세요.':!from?'내 영토와 인접해야 합니다.':res.materials<40||res.energy<25?'재료 40 및 에너지 25가 필요합니다.':undefined)
  const onBuild=(id:string)=>void perform('BUILD',{region_id:id})
  const onResearch=(id:string)=>void perform('RESEARCH',{region_id:id})
  const rankRows=(expanded=false)=><div className={'rank-list '+(expanded?'rank-expanded':'')}>{ranking.length===0?<p className="muted">순위 정보 없음</p>:ranking.map((f,i)=><div className={'rank-row '+(f.id===player.faction_id?'own-rank':'')} key={f.id}><span className="rank-index">{String(i+1).padStart(2,'0')}</span><FactionMark faction={f} size={expanded?36:24}/><div className="rank-main"><strong>{f.name}</strong>{expanded&&<small>{state.regions.filter(r=>r.faction_id===f.id).length}개 블록 · 공격력 {number(f.power)}</small>}<div className="rank-bar"><span style={{backgroundColor:f.color,width:`${Math.max(4,Math.min(100,f.score/Math.max(1,ranking[0]?.score??1)*100))}%`}}/></div></div><b>{number(f.score)}</b></div>)}</div>
  const regionActions=()=>{
    if(!selected||!selectedFeature)return <EmptyPanel onSelect={state.capital_id?()=>select(state.capital_id!):undefined}/>
    const name=selectedFeature.properties.name
    return <>
      <div className="tile-summary">
        <div className="tile-kicker"><span className={'badge '+(own?'accent-badge':'neutral-badge')}>{own?'MY FACTION':owner?'OTHER FACTION':'NEUTRAL'}</span><span className="tiny-text" title={selected.id}>{selected.id.slice(-9).toUpperCase()}</span></div>
        <h3>{name}</h3><div className="tile-owner"><span className="color-dot" style={{background:owner?.color??'#73899e'}}/>{owner?.name??'중립 지역'}<span>· Lv.{selected.level}</span></div>
        {protectedLeft>0&&<div className="inline-hint"><Icon name="lock" size={14}/> 보호 상태 ({protectedLeft}초)</div>}
      </div>
      <div className="tile-metrics"><div><small>내 공격력</small><strong className="accent-text">{number(player.power)}</strong></div><div><small>{own?'국가 공격력':'상대 방어력'}</small><strong>{owner?number(owner.power):'95'}</strong></div></div>
      <div className="line-detail"><span>면적 단위</span><b>H3 R10</b></div><div className="line-detail"><span>인접 블록</span><b>{neighbors.length}</b></div>
      <div className="section-break"/>
      {own?<><div className="eyebrow">OWNED TERRITORY</div><p className="action-copy">도시를 성장시키고 기술을 연구해 국가를 강화하세요.</p><ActionButton disabled={Boolean(buildReason)} reason={buildReason} primary icon="city" onClick={()=>onBuild(selected.id)}>발전 · 재료 30</ActionButton><ActionButton disabled={Boolean(researchReason)} reason={researchReason} icon="research" onClick={()=>onResearch(selected.id)}>연구 · 재료/에너지 20</ActionButton></>:<>
        <div className="eyebrow">TERRITORY EXPANSION</div>
        <p className="action-copy">내 국가에 인접한 육각형 블록과 영향력을 경쟁합니다.</p>
        {adjacentOwn.length>1?<label className="select-label">출발 블록<select value={from?.id??''} onChange={e=>setSourceId(e.target.value)}>{adjacentOwn.map(r=><option key={r.id} value={r.id}>{regionName(r.id)}</option>)}</select></label>:<div className="line-detail"><span>출발 블록</span><b>{from?regionName(from.id):'없음'}</b></div>}
        <ActionButton disabled={Boolean(competeReason)} reason={competeReason} primary icon="power" onClick={()=>from&&promptAction('COMPETE',{from_id:from.id,to_id:selected.id},'영향력 경쟁을 시작할까요?',`${regionName(from.id)}에서 ${name}으로 확장합니다. 재료 10, 에너지 15가 필요하며 결과는 서버에서 결정됩니다.`)}>영향력 경쟁 시작</ActionButton>
        {!selected.faction_id&&<ActionButton disabled={Boolean(independenceReason)} reason={independenceReason} icon="flag" onClick={()=>promptAction('INDEPENDENCE_PROPOSE',{region_id:selected.id},'독립 신청',`${name}에서 새 가상 국가를 설립합니다. 재료 40·에너지 25가 필요합니다.`)}>독립 신청</ActionButton>}
      </>}
      <div className="tile-footer"><Icon name="lock" size={14}/> 가상 영향력 게임 · 실제 지리 소유권과 무관</div>
    </>
  }
  const panelTitle=NAV.find(n=>n.id===view)!
  return <div className="game-shell">
    <header className="topbar"><Logo/><div className="hud"><Stat label="식량 FOOD" value={res.food} icon="food" accent="food-color"/><Stat label="재료 MATERIALS" value={res.materials} icon="materials" accent="materials-color"/><Stat label="에너지 ENERGY" value={res.energy} icon="energy" accent="energy-color"/></div><div className="topbar-right"><div className="season-box"><small>SEASON 01</small><strong><Icon name="clock" size={15}/>{clockLabel(timeLeft)}</strong></div><span className={'badge status-chip '+(connection==='online'?'status-online':'status-offline')}><span className="status-dot"/>{connection==='online'?'LOCAL LIVE':'연결 끊김'}</span><button className="account-button" onClick={()=>chooseView('settings')} title="설정"><FactionMark faction={myFaction??{id:player.faction_id,color:'#8197ad'}} size={33}/><span><strong>{player.alias}</strong><small>{player.platform==='mobile'?'MOBILE':'DESKTOP'}</small></span></button></div></header>
    <main className="workspace">
      <aside className={'sidebar '+(mobileSidebar?'sidebar-open':'')} aria-label="게임 메뉴"><div className="side-scroll"><h2 className="eyebrow side-label">COMMAND CENTER</h2><div className="nation-card"><FactionMark faction={myFaction??{id:player.faction_id,color:'#4dcebe'}} size={43}/><div><h3>{myFaction?.name??player.faction_id}</h3><p>{owned.length}개 영토 · {myRank>0?`RANK #${myRank}`:'—'}</p></div><span className="country-stripe" style={{background:myFaction?.color??'#4dcebe'}}/></div>
        <nav className="nav-list">{NAV.map(item=><button key={item.id} className={'nav-item '+(view===item.id?'nav-active':'')} onClick={()=>chooseView(item.id)} aria-current={view===item.id?'page':undefined}><Icon name={item.icon} size={19}/><span><strong>{item.label}</strong><small>{item.sub}</small></span>{view===item.id&&<Icon name="chevron" size={14} className="nav-chevron"/>}</button>)}</nav>
        <div className="sidebar-rank"><div className="section-break"/><h2 className="eyebrow side-label">TOP FACTIONS</h2>{rankRows()}</div>
      </div><div className="device-footer"><span className="eyebrow">DEVICE CAPACITY</span><div><Icon name={player.platform} size={18}/><strong title={player.capacity_tier}>{capacityLabel(player.capacity_tier)}</strong><b className="accent-text">{percentage(player.compute_bonus)}</b></div><small>검증된 게임용 데모 보너스</small><button className="btn-text" onClick={()=>chooseView('compute')}>연산 설정 <Icon name="chevron" size={12}/></button></div></aside>
      <section className="map-section"><div className="map-head"><div><div className="eyebrow">WORLD ATLAS / DEMO SECTOR</div><h1>{view==='world'?'세계 지도':panelTitle.label}</h1><p><span className="status-dot"/> 원주 인근 · 가상 육각형 영토</p></div><div className="map-tools"><button className={'map-toggle '+(follow?'selected':'')} aria-pressed={follow} onClick={()=>setFollow(v=>!v)} title="영토 확장에 맞춰 자동 이동"><Icon name="expand" size={17}/><span>자동 확장 {follow?'ON':'OFF'}</span></button><button className="icon-button" title="최신 세계 상태" aria-label="세계 상태 새로고침" onClick={()=>void refreshState()}><Icon name="refresh" size={18}/></button><button className="mobile-menu-toggle icon-button" aria-label="메뉴 열기" onClick={()=>setMobileSidebar(v=>!v)}><Icon name="settings"/></button></div></div>
        <div className="map-stage"><WorldMap geojson={geojson} regions={state.regions} factions={state.factions} selectedId={selectedId} capitalId={state.capital_id} ownFactionId={state.me.faction_id} onSelect={select} follow={follow}/>{connection==='offline'&&<div className="map-connection-overlay"><Icon name="alert"/> 서버 연결 끊김. 마지막 상태를 표시하고 있습니다. <button className="btn-text" onClick={()=>void refreshState()}>재연결</button></div>}</div>
        <div className="map-footer"><span><b>{owned.length}</b> 내 국가 블록</span><span><b>{state.regions.length}</b> 데모 블록</span>{(state.regions.length!==geojson.features.length||mapSyncError)&&<span className="map-sync-indicator" role="status">지도 확장 동기화 중</span>}<span className="map-footer-label"><Icon name="map" size={13}/> 실제 지리 / 가상 게임 상태</span><span className="version-tag">REV {state.version}</span></div>
      </section>
      <aside className="detail-panel" aria-label="명령 패널"><PanelHeading eyebrow={view==='world'?'SELECTED TERRITORY':panelTitle.sub.toUpperCase()} title={view==='world'?'영토 정보':panelTitle.label} action={<button className="icon-button panel-back" aria-label="지도 메뉴" title="지도 메뉴" onClick={()=>chooseView('world')}><Icon name="map" size={16}/></button>}/>
        <div className="detail-content">
          {view==='world'&&regionActions()}
          {view==='city'&&<><div className="metric-banner"><Icon name="city" size={22}/><div><small>영토 수</small><strong>{owned.length} <span>개 블록</span></strong></div></div><ActionRow title="생산 시설 발전" detail="보유 영토의 레벨을 높여 자원 및 국가 경쟁력을 개선합니다." value={ownedChosen?`Lv.${ownedChosen.level}`:'—'}>{ownedChosen&&<div className="line-detail"><span>대상</span><b>{regionName(ownedChosen.id)}</b></div>}<ActionButton primary icon="city" disabled={Boolean(buildReason)} reason={buildReason} onClick={()=>ownedChosen&&onBuild(ownedChosen.id)}>발전 · 재료 30</ActionButton></ActionRow><h4 className="eyebrow">OWNED HEXES</h4><div className="owned-list">{owned.map(r=><button className="owned-row" key={r.id} onClick={()=>select(r.id)}><span>{regionName(r.id)}</span><b>Lv.{r.level}</b><Icon name="chevron" size={14}/></button>)}</div></>}
          {view==='research'&&<><div className="metric-banner"><Icon name="research" size={24}/><div><small>연구 레벨</small><strong>{player.research_level} <span>/ 3</span></strong></div></div><ActionRow title="기술 연구" detail="내 국가의 영토를 선택해 연구를 시작하세요." value={researchLeft>0?`${researchLeft}s`:undefined}>{ownedChosen&&<div className="line-detail"><span>대상 영토</span><b>{regionName(ownedChosen.id)}</b></div>}<ActionButton primary disabled={Boolean(researchReason)} icon="research" onClick={()=>ownedChosen&&onResearch(ownedChosen.id)} reason={researchReason}>연구 · 재료/에너지 20</ActionButton></ActionRow><div className="info-card"><Icon name="chip"/><div><strong>공격력과 연산</strong><p>기술 연구, 선택형 연산 성능 등급, 제한된 부스트는 서버의 공격력 계산에 반영됩니다.</p></div></div></>}
          {view==='independence'&&<><div className="action-card"><Icon name="flag" size={27}/><h3>새로운 국가를 세우세요</h3><p>인접 중립 영토의 독립을 신청하고 지지를 얻어 가상 국가를 설립하세요.</p></div>{state.petition?<ActionRow title="독립 신청 진행 중" detail={regionName(state.petition.region_id)} value={`${state.petition.supports}/${state.petition.required}`}><div className="progress-track"><span style={{width:`${Math.min(100,state.petition.supports/state.petition.required*100)}%`}}/></div><p className="muted">초기 NPC 지지는 시뮬레이션입니다. 실제 참여자 지지도 서버에서 검증합니다.</p><ActionButton disabled={disabled||state.petition.supported} reason={baseReason??(state.petition.supported?'이미 지지했습니다.':undefined)} icon="flag" primary onClick={()=>void perform('INDEPENDENCE_SUPPORT',{petition_id:state.petition!.id})}>독립 지지</ActionButton>{state.petition.proposer_id===player.id&&<ActionButton disabled={disabled||state.petition.supports<state.petition.required} reason={baseReason??'필요 지지 수를 충족하세요.'} icon="check" onClick={()=>promptAction('INDEPENDENCE_FINALIZE',{petition_id:state.petition!.id},'독립을 확정할까요?','새로운 가상 국가로 이전합니다. 기존 국가 영토는 이전되지 않습니다.')}>독립 확정</ActionButton>}</ActionRow>:<><ActionButton disabled={Boolean(independenceReason)} reason={independenceReason} primary icon="flag" onClick={()=>selected&&promptAction('INDEPENDENCE_PROPOSE',{region_id:selected.id},'독립 신청',`${regionName(selected.id)}에서 독립을 신청합니다. 재료 40·에너지 25가 필요합니다.`)}>신청 시작 · 재료 40/에너지 25</ActionButton><p className="muted">지도에서 중립 블록을 클릭해 상세 명령을 실행할 수 있습니다.</p></>}</>}
          {view==='rank'&&<><div className="metric-banner"><Icon name="rank" size={24}/><div><small>내 국가 순위</small><strong>#{myRank||'—'}</strong></div></div>{rankRows(true)}<div className="section-break"/><h4 className="eyebrow">PLAYER SCORE / 개인 순위</h4><div className="player-rank-list">{rankError?<p className="muted">개인 랭킹 불러오기에 실패했습니다.</p>:playerRanks.length===0?<p className="muted">개인 순위를 불러오는 중입니다.</p>:playerRanks.slice(0,20).map(r=><div className={'player-rank-row '+(r.id===player.id?'own-rank':'')} key={r.id}><span>#{r.rank}</span><strong>{r.alias}{r.id===player.id?' (나)':''}</strong><b>{number(r.score)}</b></div>)}</div><div className="info-card"><Icon name="alert"/><div><strong>랭킹의 기준</strong><p>국가의 현재 서버 점수만 표시합니다. 연산 기여(CP), 실제 금액과는 별도입니다.</p></div></div></>}
          {view==='store'&&<><div className="badge neutral-badge">모의 상점 · 실제 결제 없음</div><ActionRow title="프리미엄 성장 부스트" detail="데모 공격력 보너스 +5%. 실제 결제가 발생하지 않습니다." value={percentage(player.paid_bonus)}><ActionButton primary icon="box" disabled={disabled||player.paid_bonus>0} reason={baseReason??(player.paid_bonus>0?'모의 부스트가 적용 중입니다.':undefined)} onClick={()=>promptAction('MOCK_BOOST',{},'모의 부스트를 적용할까요?','실제 결제 없이 서버에 테스트 효과만 기록합니다. 최대 +5% 효과입니다.')}>모의 구매</ActionButton></ActionRow><ActionRow title="무료 성장 부스트" detail="동일한 최대 +5%의 무료 보너스. 서버 조건 검증 후 적용." value={percentage(player.free_bonus)}><ActionButton disabled={disabled||Boolean(player.free_claimed)||!player.has_built||player.research_level<1} reason={baseReason??(player.free_claimed?'이미 사용했습니다.':'발전 및 연구 레벨 1이 필요합니다.')} icon="check" onClick={()=>void perform('FREE_BOOST')}>무료 보너스 받기</ActionButton></ActionRow><p className="muted">무료 및 모의 구매 효과가 중첩되지는 않습니다.</p></>}
          {view==='compute'&&<div className="compute-view"><div className="badge local-badge">OPT-IN / LOCAL ONLY</div><div className="metric-banner"><Icon name="chip" size={22}/><div><small>현재 기기 보너스</small><strong>{percentage(player.compute_bonus)} <span>{player.platform==='mobile'?'상한 +10%':'상한 +50%'}</span></strong></div></div><ComputePanel key={token} token={token} platform={player.platform} onCapacity={()=>void refreshState()}/></div>}
          {view==='settings'&&<><ActionRow title="기기 프로필" detail="이 선택은 데모용이며 고유 하드웨어 정보는 수집하지 않습니다." value={player.platform==='mobile'?'모바일':'PC'}><div className="line-detail"><span>연산 보너스 상한</span><b>{player.platform==='mobile'?'+10%':'+50%'}</b></div><div className="line-detail"><span>연산 등급</span><b title={player.capacity_tier}>{capacityLabel(player.capacity_tier)}</b></div></ActionRow><ActionRow title="지도 자동 확장" detail="새로운 영토로 성장할 때 카메라를 이동합니다."><button className={'btn btn-secondary toggle-button '+(follow?'toggle-on':'')} onClick={()=>setFollow(v=>!v)} aria-pressed={follow}><span>자동 확장</span><span className="switch-track"><i/></span></button></ActionRow><ActionRow title="세션 종료" detail="화면을 벗어나도 계산이 진행되지 않도록 종료합니다."><button className="btn btn-secondary" onClick={()=>void logout()}><Icon name="logout"/> 로비로 돌아가기</button></ActionRow></>}
        </div>
      </aside>
      <section className={'activity-panel '+(!showActivity?'activity-collapsed':'')}><button className="activity-heading" onClick={()=>setShowActivity(v=>!v)} aria-expanded={showActivity}><div><span className="activity-dot"/><strong>ACTIVITY FEED</strong><span>최근 확인된 서버 이벤트</span></div><span>{showActivity?'접기 −':'펼치기 +'}</span></button>{showActivity&&<div className="activity-list">{state.events.length===0?<div className="activity-empty">아직 이벤트가 없습니다. 도시 발전이나 경쟁을 실행해 보세요.</div>:state.events.slice(0,20).map(evt=><div className="event-row" key={evt.id}><time>{safeTime(evt.time)}</time><span className={'event-type event-'+evt.type.toLowerCase()}>{evt.type.replaceAll('_',' ')}</span><p>{evt.message}</p></div>)}</div>}</section>
    </main>
    <footer className="statusbar"><span><span className="status-dot"/> LOCAL ALPHA · GAME DATA ONLY</span><span>실제 지도 위 가상 게임 · 개인 위치 사용 없음 · 실제 결제 없음</span><span>v0.1.0</span></footer>
    <div className="mobile-nav">{NAV.filter(n=>['world','city','research','compute','settings'].includes(n.id)).map(n=><button key={n.id} className={view===n.id?'active':''} onClick={()=>chooseView(n.id)}><Icon name={n.icon} size={19}/><span>{n.label.split(' ')[0]}</span></button>)}<button className={mobileSidebar?'active':''} onClick={()=>setMobileSidebar(v=>!v)}><Icon name="box" size={19}/><span>전체</span></button></div>
    {notice&&<div className="toast-region"><ErrorBar notice={notice} onClose={()=>setNotice(null)}/></div>}
    {(!active||timeLeft===0)&&<div className="season-finished-banner" role="status"><Icon name="flag"/> 시즌 종료 · 국가 결과 <button onClick={()=>chooseView('rank')} className="btn-text">순위 보기</button></div>}
    {confirm&&<div className="modal-backdrop" onClick={()=>setConfirm(null)}><section className="confirm-modal" role="dialog" aria-modal="true" aria-labelledby="confirm-title" onClick={e=>e.stopPropagation()}><div className="modal-icon"><Icon name="flag" size={27}/></div><h2 id="confirm-title">{confirm.title}</h2><p>{confirm.detail}</p><div className="button-row"><button className="btn btn-secondary" onClick={()=>setConfirm(null)}>취소</button><button className="btn btn-primary" autoFocus onClick={()=>void perform(confirm.type,confirm.payload)} disabled={disabled}>확인</button></div></section></div>}
    {mobileSidebar&&<div className="mobile-sidebar-overlay" onClick={()=>setMobileSidebar(false)}/>}
  </div>
}
