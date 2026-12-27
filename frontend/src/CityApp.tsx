import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import WorldMap from './WorldMap'
const ComputePanel=lazy(()=>import('./ComputePanel'))

type Platform = 'desktop' | 'mobile'
type Time = string | number | null
type Region = {id:string;city_id:string;owner_id:string|null;owner_alias:string|null;alliance_id:string|null;faction_id:string|null;level:number;protected_until:string|null}
type City = {id:string;name:string;center:[number,number];alliance_id:string;population:number;owned_count:number;total_cells:number;radius:number;mayor_id?:string|null;mayor_alias?:string|null;power:number}
type Alliance = {id:string;name:string;color:string;city_count:number;population:number;power:number;representative_id?:string|null;score?:number}
type UnitKind='TANK'|'AIRCRAFT'
type UnitStatus='producing'|'ready'|'engaged'|'damaged'|'repairing'|'cooldown'
type GameCost={food:number;materials:number;energy:number}
type UnitItem={id:string;kind:UnitKind;status:UnitStatus;power:number;available_at:Time;repair_cost:GameCost;repair_seconds:number}
type UnitCatalog={kind:UnitKind;power:number;production_seconds:number;production_cost:GameCost;repair_seconds:number;repair_cost:GameCost;cooldown_seconds:number}
type UnitState={items:UnitItem[];catalog:UnitCatalog[];limit:number;ready_power:number;contribution_cap:number;occupied:number}
type Player = {id:string;alias:string;city_id:string;alliance_id:string;platform:Platform;resources:{food:number;materials:number;energy:number};owned_count:number;slot_limit:number;capacity_tier:string;compute_bonus:number;power:number;cp:number;invite_code:string;invite_qualified_count:number;research_level:number;total_invite_qualified_count?:number;research_due_at?:Time;units?:UnitState;coins?:number;coin_ledger?:Array<{id:string|number;delta:number;balance:number;reason:string;time:Time}>}
type Candidate={id:string;alias:string;votes:number}
type Election={id:string;scope:'city'|'alliance';city_id:string|null;alliance_id:string|null;status:string;eligible:boolean;eligible_count:number;votes_count:number;ends_at:Time;my_vote:string|null;my_candidate:boolean;candidates:Candidate[];winner_id?:string|null;can_finalize:boolean}
type Proposal={id:string;city_id:string;type:'JOIN_ALLIANCE'|'LEAVE_ALLIANCE'|'CITY_CONTEST';target_id:string;status:string;eligible:boolean;eligible_count:number;yes:number;no:number;my_vote:boolean|null;ends_at:Time;can_finalize:boolean}
type Contest={id:string;attacker_city_id:string;defender_city_id:string;attacker_alliance_id:string;defender_alliance_id:string;status:string;eligible:boolean;eligible_count:number;support_count:number;my_vote:boolean;ends_at?:Time;end_at?:Time;attacker_power:number;defender_power:number;winner_city_id:string|null;can_finalize:boolean}
type Council={city_id:string;player_id:string;alias:string;rank:number}
type Representative={alliance_id:string;representative_id:string;representative_alias:string;city_id:string}
type Governance={elections:Election[];proposals:Proposal[];contests:Contest[];council:Council[];alliance_representatives:Representative[]}
type GameEvent={id:string|number;type:string;message:string;time:string}
type GameState={version:number;server_time:Time;me:Player;cities:City[];alliances:Alliance[];regions:Region[];governance:Governance;events:GameEvent[];capital_id:string|null}
type MapFeature={id:string;geometry:unknown;properties:{id:string;city_id:string;neighbors:string[];name:string;claimable:boolean;center:[number,number];cell_area_km2?:number}}
type MapData={type:'FeatureCollection';features:MapFeature[]}
type View='world'|'city'|'research'|'council'|'alliance'|'contest'|'invite'|'rank'|'compute'|'settings'|'units'
type ActionType='CLAIM'|'BUILD'|'RESEARCH'|'MOCK_SLOT'|'INVITE_CLAIM'|'COIN_REDEEM'|'ELECTION_OPEN'|'ELECTION_NOMINATE'|'ELECTION_VOTE'|'ELECTION_FINALIZE'|'PROPOSAL_OPEN'|'PROPOSAL_VOTE'|'PROPOSAL_FINALIZE'|'CONTEST_SUPPORT'|'CONTEST_FINALIZE'|'UNIT_PRODUCE'|'UNIT_REPAIR'
type Notice={type:'success'|'error'|'info';title:string;message:string}
type ActionRequest={type:ActionType;payload:Record<string,unknown>;title:string;detail:string}

const API='/api/v4'
// App identity uses the Android WebView UA marker or debug browser query.
// The server independently scopes the issued session and blocks app-only forbidden APIs.
const ANDROID_MODE=typeof window!=='undefined'&&(navigator.userAgent.includes('ComputeWarAndroid/4.0')||new URLSearchParams(window.location.search).get('client')==='android')
const SESSION_KEY=ANDROID_MODE?'compute-war-v4-android-session':'compute-war-v4-session'
const ANDROID_SELECTION_KEY='compute-war-v4-android-selection'
const number=(n?:number)=>Number.isFinite(n)?Math.round(n!).toLocaleString('ko-KR'):'—'
const percentage=(n?:number)=>'+'+Math.round((Number.isFinite(n)?n!:0)*100)+'%'
const capacityLabel=(tier?:string)=>({MOBILE_DEMO:'모바일 데모',DESKTOP_HIGH_DEMO:'PC 상급',DESKTOP_MID_DEMO:'PC 중급',DESKTOP_LOW_DEMO:'PC 기본',BASE:'기본',baseline:'기본'}[tier??'BASE']??'검증 등급')
function millis(t:Time|undefined){return typeof t==='number'?(t>1e12?t:t*1000):typeof t==='string'?Date.parse(t):NaN}
function remaining(t:Time|undefined,now:number){const m=millis(t);return Number.isFinite(m)?Math.max(0,Math.ceil((m-now)/1000)):0}
const clockLabel=(s:number)=>String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0')
const safeTime=(t?:Time)=>Number.isFinite(millis(t))?new Date(millis(t)).toLocaleTimeString('ko-KR',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'}):'—'
const cityUI:Record<string,{ko:string;en:string;color:string;desc:string}>={
  wonju:{ko:'원주',en:'WONJU',color:'#4dcebe',desc:'내륙의 도시 · 실제 지역도로 포함'},
  chuncheon:{ko:'춘천',en:'CHUNCHEON',color:'#d2a25f',desc:'호반의 도시 · 실제 세계 지리'},
  gangneung:{ko:'강릉',en:'GANGNEUNG',color:'#a79be8',desc:'동해의 도시 · 실제 세계 지리'}
}
const cityName=(city?:City|null)=>city?(cityUI[city.id]?.ko??city.name):'—'
const defaultColors=[{id:'aster',name:'Aster',color:'#4dcebe'},{id:'novaris',name:'Novaris',color:'#d2a25f'},{id:'vesper',name:'Vesper',color:'#a79be8'}]
const NAV_ALL:{id:View;label:string;sub:string;icon:string}[]=[
 {id:'world',label:'세계 지도',sub:'World map',icon:'map'},
 {id:'city',label:'나의 도시',sub:'City & residence',icon:'city'},
 {id:'research',label:'기술 연구',sub:'Research',icon:'research'},
 {id:'council',label:'시장·의원 선거',sub:'Elections',icon:'flag'},
 {id:'alliance',label:'연맹 & 제안',sub:'Alliances',icon:'box'},
 {id:'contest',label:'도시 대전',sub:'City contest',icon:'power'},
 {id:'units',label:'전력 생산·정비',sub:'Game units',icon:'repair'},
 {id:'invite',label:'초대 & 영토 한도',sub:'Slots & invites',icon:'expand'},
 {id:'compute',label:'연산 네트워크',sub:'Compute',icon:'chip'},
 {id:'rank',label:'도시 랭킹',sub:'Leaderboard',icon:'rank'},
 {id:'settings',label:'설정',sub:'Settings',icon:'settings'}
]
const NAV=ANDROID_MODE?NAV_ALL.filter(n=>n.id!=='compute'):NAV_ALL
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
    case 'repair':path=<><path d="M5 13l8-8 6 6-8 8H5zM9 17l-3-3M12 3l9 9M3 21h18"/></>;break
    case 'tank':path=<><rect x="3" y="9" width="18" height="10" rx="3"/><path d="M6 12h12M7 16h2m2 0h2m2 0h2M8 9l4-5 4 5"/></>;break
    case 'aircraft':path=<><path d="m12 3 8 15-8-4-8 4zM12 14v7"/></>;break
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
  if(ANDROID_MODE)headers['X-Compute-War-Client']='android'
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
function getSavedSelection(){if(!ANDROID_MODE||!getToken())return null;try{const v=sessionStorage.getItem(ANDROID_SELECTION_KEY);return v&&/^[0-9a-f]{15,16}$/i.test(v)?v:null}catch{return null}}
function persistSelection(value:string|null){if(!ANDROID_MODE)return;try{if(value)sessionStorage.setItem(ANDROID_SELECTION_KEY,value);else sessionStorage.removeItem(ANDROID_SELECTION_KEY)}catch{/* mobile storage may be disabled */}}
function newActionId(){return globalThis.crypto.randomUUID()}
function userError(e:unknown){return e instanceof Error ? e.message : '알 수 없는 문제가 발생했습니다.'}

function Stat({label,value,icon,accent}:{label:string;value:number;icon:string;accent:string}){return <div className="hud-stat"><span className={'hud-icon '+accent}><Icon name={icon} size={19}/></span><div><small>{label}</small><strong>{number(value)}</strong></div></div>}
function PanelHeading({eyebrow,title,description,action}:{eyebrow:string;title:string;description?:string;action?:ReactNode}){return <div className="panel-heading"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2>{description&&<p>{description}</p>}</div>{action}</div>}
function ActionButton({children,onClick,disabled=false,primary=false,icon,reason}:{children:ReactNode;onClick:()=>void;disabled?:boolean;primary?:boolean;icon?:string;reason?:string}){return <div className="action-slot"><button className={primary?'btn btn-primary':'btn btn-secondary'} disabled={disabled} onClick={onClick} type="button">{icon&&<Icon name={icon} size={17}/>}<span>{children}</span><Icon name="chevron" className="btn-chevron" size={16}/></button>{disabled&&reason&&<small className="disabled-reason">{reason}</small>}</div>}
function FactionMark({faction,size=32}:{faction:{name?:string;color:string;id:string};size?:number}){return <span className="faction-mark" style={{'--faction':faction.color,width:size,height:size} as React.CSSProperties}>{(faction.name??faction.id).slice(0,1).toUpperCase()}</span>}
function EmptyPanel({onSelect}:{onSelect?:()=>void}){return <div className="empty-state"><span className="empty-icon"><Icon name="map" size={32}/></span><h3>영토를 선택하세요</h3><p>지도에서 육각형 블록을 선택하면 개인 소유권과 도시 소속, 실행 가능한 명령이 표시됩니다.</p>{onSelect&&<button className="btn btn-secondary" onClick={onSelect}>내 시작 영토</button>}</div>}
function ErrorBar({notice,onClose}:{notice:Notice;onClose:()=>void}){return <div className={'notice notice-'+notice.type} role={notice.type==='error'?'alert':'status'}><Icon name={notice.type==='error'?'alert':notice.type==='success'?'check':'flag'} size={18}/><div><strong>{notice.title}</strong><p>{notice.message}</p></div><button className="icon-button" aria-label="알림 닫기" onClick={onClose}><Icon name="close" size={16}/></button></div>}


function Lobby({geojson,cities,busy,error,onJoin,onRetry}:{geojson:MapData|null;cities:City[];busy:boolean;error:string|null;onJoin:(city:string,p:Platform,code:string)=>void;onRetry:()=>void}){
  const [chosen,setChosen]=useState('wonju')
  const [platform,setPlatform]=useState<Platform>(ANDROID_MODE||window.matchMedia('(max-width:760px)').matches?'mobile':'desktop')
  const [invite,setInvite]=useState('')
  const actual=cities.some(c=>c.id===chosen)?chosen:cities[0]?.id
  return <div className={"lobby city-lobby"+(ANDROID_MODE?" android-client":"")}><div className="lobby-backdrop">{geojson&&<WorldMap geojson={geojson} regions={[]} factions={defaultColors} cities={cities} selectedId={null} capitalId={null} onSelect={()=>{}} follow={false}/>}</div><div className="lobby-shade"/><header className="lobby-header"><Logo/><span className="badge local-badge"><span className="status-dot"/> {ANDROID_MODE?'ANDROID · 비공개 테스트':'도시 연맹 · 비공개 데모'}</span></header>
    <main className="lobby-content"><section className="lobby-intro"><div className="eyebrow"><span className="tiny-line"/> CITY FEDERATION / TERRITORY PROTOCOL</div><h1>내 도시에서<br/><em>세계로 나아가다.</em></h1><p>실제 세계지도의 도시에서 개인 육각형 영토를 발전시키고, 투표로 정부와 연맹을 결정하세요. 도시는 시민 모두의 합의로 경쟁합니다.</p><div className="lobby-features"><span><Icon name="map"/> 실제 세계지도</span><span><Icon name="city"/> 개인 영토</span><span><Icon name="flag"/> 시민 민주주의</span></div><div className="lobby-warning"><Icon name="lock"/><span>{ANDROID_MODE?'초기 개인 영토 1개, 기본 한도 7개. Android 테스트판에는 백그라운드 연산, 기기 벤치마크, 실제 결제 기능이 없습니다.':'초기 개인 영토 1개, 기본 한도 7개. 실제 결제·상업적 연산은 없으며, 연산 테스트는 명시적 선택 사항입니다.'}</span></div></section>
    <section className="lobby-card"><div className="step-label"><span>01</span> SELECT CITY</div><h2>거주할 도시를 선택하세요.</h2><p>공개된 실제 도시 좌표 기반의 가상 게임 구역입니다. 기기 위치를 요구하지 않습니다.</p>
      <div className="faction-options city-options">{cities.map(c=>{const info=cityUI[c.id];return <button key={c.id} className={'faction-option'+(actual===c.id?' chosen':'')} style={{'--faction':info?.color??'#4dcebe'} as React.CSSProperties} onClick={()=>setChosen(c.id)} aria-pressed={actual===c.id} disabled={busy}><FactionMark faction={{id:c.id,name:info?.en??c.name,color:info?.color??'#4dcebe'}} size={40}/><span><strong>{cityName(c)}</strong><small>{info?.en??c.name} · 시민 {number(c.population)} · 블록 {number(c.total_cells)}</small></span><span className="radio-dot"/>{actual===c.id&&<Icon name="check" size={16}/>}</button>})}</div>
      <div className="step-label"><span>02</span> {ANDROID_MODE?'ANDROID PROFILE':'DEVICE PROFILE'}</div>{ANDROID_MODE?<div className="android-profile"><Icon name="mobile" size={22}/><div><strong>Android 모바일 전용</strong><small>게임 플레이 · 위치 및 연산 권한 불필요</small></div><Icon name="lock" size={16}/></div>:<div className="profile-options">{(['desktop','mobile'] as const).map(p=><button key={p} className={'profile-option'+(platform===p?' chosen':'')} onClick={()=>setPlatform(p)} aria-pressed={platform===p} disabled={busy}><Icon name={p}/><strong>{p==='desktop'?'데스크톱':'모바일'}</strong><small>게임 연산 상한 {p==='desktop'?'+50%':'+10%'}</small></button>)}</div>}
      <label className="invite-field"><span>초대 코드 <small>선택 사항</small></span><input value={invite} onChange={e=>setInvite(e.target.value.slice(0,80))} placeholder="지인에게 받은 코드" autoComplete="off" maxLength={80}/></label>
      <p className="profile-disclaimer">{ANDROID_MODE?'Play 출시 준비용 비공개 테스트판입니다. 스토어 공개, 실제 결제, 위치 수집은 없습니다.':'프로필 선택은 로컬 데모용. 실제 기기 검증·결제·현금 보상은 없습니다.'}</p>
      {error&&<div className="lobby-error" role="alert"><Icon name="alert"/>{error}<button className="btn-text" onClick={onRetry}>재시도</button></div>}
      <button className="btn btn-primary start-button" disabled={busy||!geojson||!actual} onClick={()=>actual&&onJoin(actual,ANDROID_MODE?'mobile':platform,invite.trim())}><span>{busy?'연결 중…':'시민으로 입장'}</span><Icon name="chevron"/></button>
      {!cities.length&&!error&&<p className="muted">도시 정보를 불러오는 중입니다.</p>}<footer>도시 연맹 v4 · 개인 영토 소유 · 위치 권한 불필요</footer>
    </section></main><div className="lobby-bottom">COMPUTE WAR CITY FEDERATION <span>NO REAL PAYMENTS · NO BACKGROUND COMPUTE</span></div></div>
}
function Card({title,description,value,children}:{title:string;description?:string;value?:string;children?:ReactNode}){return <article className="feature-card"><div className="feature-card-title"><div><h3>{title}</h3>{description&&<p>{description}</p>}</div>{value&&<span className="big-value">{value}</span>}</div>{children}</article>}
function Hint({children,icon='alert'}:{children:ReactNode;icon?:string}){return <div className="v4-hint"><Icon name={icon} size={16}/><span>{children}</span></div>}
function Metric({label,value,sub,icon='city'}:{label:string;value:string;sub?:string;icon?:string}){return <div className="metric-banner"><Icon name={icon} size={23}/><div><small>{label}</small><strong>{value} {sub&&<span>{sub}</span>}</strong></div></div>}
function Progress({value,max}:{value:number;max:number}){return <div className="progress-track" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={Math.max(1,max)}><span style={{width:String(Math.min(100,Math.max(0,value/Math.max(1,max)*100)))+'%'}}/></div>}
const govStatus=(s:string)=>({open:'진행 중',active:'진행 중',finalized:'확정',rejected:'부결',cancelled:'취소'}[s]??s)
const proposalNames={JOIN_ALLIANCE:'연맹 가입',LEAVE_ALLIANCE:'연맹 탈퇴',CITY_CONTEST:'도시 대전'}
const isOpen=(x:{status:string})=>x.status==='open'||x.status==='active'
const EMPTY_GOV:Governance={elections:[],proposals:[],contests:[],council:[],alliance_representatives:[]}
function displayResult(type:ActionType):string {return ({CLAIM:'개인 영토 확장 완료',BUILD:'시설 발전 완료',RESEARCH:'연구 명령 승인',MOCK_SLOT:'모의 영토 한도 확장 완료',INVITE_CLAIM:'초대 한도 보상 기록됨',COIN_REDEEM:'게임 코인 교환 완료',ELECTION_OPEN:'선거 개설',ELECTION_NOMINATE:'후보 등록',ELECTION_VOTE:'투표 접수',ELECTION_FINALIZE:'선거 판정 완료',PROPOSAL_OPEN:'제안 개설',PROPOSAL_VOTE:'제안 투표 접수',PROPOSAL_FINALIZE:'제안 판정 완료',CONTEST_SUPPORT:'도시 대전 참여',CONTEST_FINALIZE:'도시 대전 판정 완료',UNIT_PRODUCE:'전력 생산 명령 승인',UNIT_REPAIR:'전력 정비 명령 승인'} as Record<ActionType,string>)[type]}
export default function CityApp(){
  const [token,setToken]=useState<string|null>(getToken)
  const [state,setState]=useState<GameState|null>(null)
  const [geojson,setGeojson]=useState<MapData|null>(null)
  const [cities,setCities]=useState<City[]>([])
  const [view,setView]=useState<View>('world')
  // Android opens contextual territory controls only after an explicit map selection.
  const [contextOpen,setContextOpen]=useState(false)
  const [detailOpen,setDetailOpen]=useState(false)
  const [selected,setSelected]=useState<string|null>(getSavedSelection)
  const [selectedCityId,setSelectedCityId]=useState<string|null>(null)
  const [source,setSource]=useState<string|null>(null)
  const [follow,setFollow]=useState(true)
  const [connection,setConnection]=useState<'loading'|'online'|'offline'>('loading')
  const [loading,setLoading]=useState(false)
  const [initError,setInitError]=useState<string|null>(null)
  const [mapError,setMapError]=useState(false)
  const [pending,setPending]=useState(false)
  const [notice,setNotice]=useState<Notice|null>(null)
  const [confirm,setConfirm]=useState<ActionRequest|null>(null)
  const [showActivity,setShowActivity]=useState(true)
  const [landscapeActivityOpen,setLandscapeActivityOpen]=useState(false)
  const [mobileMenu,setMobileMenu]=useState(false)
  const [joinAlliance,setJoinAlliance]=useState('')
  const [contestTarget,setContestTarget]=useState('')
  const [now,setNow]=useState(Date.now())
  const tokenRef=useRef(token)
  const stateRef=useRef<GameState|null>(null)
  const requestId=useRef(0)
  const mapRequest=useRef(0)
  const pendingRef=useRef(false)
  const init=useCallback(async(signal?:AbortSignal)=>{
    try{
      const c=await api<City[]|{cities:City[]}>('/cities',null,undefined,signal)
      if(signal?.aborted)return
      const list=Array.isArray(c)?c:c.cities
      if(!Array.isArray(list)||!list.length)throw new Error('도시 정보가 없습니다.')
      setCities(list);setInitError(null)
    }catch(e){if(!signal?.aborted)setInitError('도시 정보를 불러오지 못했습니다. '+userError(e))}
  },[])
  const loadMap=useCallback(async(expected=0,signal?:AbortSignal)=>{
    const id=++mapRequest.current
    try{
      const m=await api<MapData>('/map',null,undefined,signal)
      if(signal?.aborted||id!==mapRequest.current)return
      if(m.type!=='FeatureCollection'||!Array.isArray(m.features)||m.features.length<Math.max(expected,stateRef.current?.regions.length??0))throw new Error('확장 지도 동기화 중')
      setGeojson(m);setMapError(false)
    }catch(e){if(!signal?.aborted&&id===mapRequest.current){setMapError(true);if(!stateRef.current)setInitError('지도 데이터를 불러오지 못했습니다. '+userError(e))}}
  },[])
  useEffect(()=>{const c=new AbortController();void init(c.signal);void loadMap(0,c.signal);return()=>c.abort()},[init,loadMap])
  const clearSession=useCallback(()=>{
    tokenRef.current=null;persistToken(null);setToken(null);stateRef.current=null;setState(null);setSelected(null);persistSelection(null);setContextOpen(false);setDetailOpen(false);setLandscapeActivityOpen(false);setSelectedCityId(null);setSource(null);setFollow(true);setView('world');setConfirm(null);pendingRef.current=false;setPending(false);setConnection('loading')
  },[])
  const refresh=useCallback(async(t=tokenRef.current,signal?:AbortSignal)=>{
    if(!t)return
    const id=++requestId.current
    try{
      const s=await api<GameState>('/state',t,undefined,signal)
      if(signal?.aborted||tokenRef.current!==t)return
      if(!s.me||!Array.isArray(s.regions)||!Array.isArray(s.cities))throw new Error('상태 계약 불일치')
      if(ANDROID_MODE&&s.me.platform!=='mobile'){clearSession();setInitError('Android 모바일 세션 확인에 실패했습니다. 다시 입장하세요.');return}
      if(!stateRef.current||s.version>=stateRef.current.version){stateRef.current=s;setState(s)}
      setConnection('online');setSelected(old=>old&&s.regions.some(r=>r.id===old)?old:s.capital_id);setSelectedCityId(old=>old&&s.cities.some(c=>c.id===old)?old:s.me.city_id)
    }catch(e){
      if(signal?.aborted||tokenRef.current!==t)return
      if(e instanceof ApiError&&e.status===401){clearSession();setInitError('세션이 만료되었습니다. 다시 도시를 선택하세요.');return}
      if(id>=requestId.current-1)setConnection('offline')
    }
  },[clearSession])
  useEffect(()=>{
    if(!token)return
    const ctrl=new AbortController();let busy=false
    const poll=async()=>{if(document.hidden||busy||ctrl.signal.aborted)return;busy=true;try{await refresh(token,ctrl.signal)}finally{busy=false}}
    void poll();const timer=window.setInterval(poll,1600);document.addEventListener('visibilitychange',poll)
    return()=>{ctrl.abort();clearInterval(timer);document.removeEventListener('visibilitychange',poll)}
  },[token,refresh])
  useEffect(()=>{
    const expected=state?.regions.length??0
    if(!expected||geojson?.features.length===expected)return
    const ctrl=new AbortController();let busy=false
    const sync=async()=>{if(document.hidden||busy||ctrl.signal.aborted)return;busy=true;try{await loadMap(expected,ctrl.signal)}finally{busy=false}}
    void sync();const timer=window.setInterval(sync,2000);document.addEventListener('visibilitychange',sync)
    return()=>{ctrl.abort();clearInterval(timer);document.removeEventListener('visibilitychange',sync)}
  },[state?.regions.length,geojson?.features.length,loadMap])
  useEffect(()=>{if(ANDROID_MODE&&token)persistSelection(selected)},[selected,token])
  useEffect(()=>{const t=window.setInterval(()=>setNow(Date.now()),500);return()=>clearInterval(t)},[])
  useEffect(()=>{if(!notice)return;const t=window.setTimeout(()=>setNotice(null),notice.type==='error'?12000:5500);return()=>clearTimeout(t)},[notice])
  useEffect(()=>{const f=(e:KeyboardEvent)=>{if(e.key==='Escape'){setConfirm(null);setMobileMenu(false);setLandscapeActivityOpen(false);if(ANDROID_MODE){setContextOpen(false);setDetailOpen(false);setView('world')}}};document.addEventListener('keydown',f);return()=>document.removeEventListener('keydown',f)},[])
  const join=async(city:string,platform:Platform,invite:string)=>{
    setLoading(true);setInitError(null)
    try{const r=await api<{token:string}>('/session',null,{city_id:city,platform:ANDROID_MODE?'mobile':platform,...(invite?{invite_code:invite}:{})});if(!r.token)throw new Error('세션 토큰이 없습니다.');tokenRef.current=r.token;persistToken(r.token);setToken(r.token);void refresh(r.token)}
    catch(e){setInitError(userError(e))}finally{setLoading(false)}
  }
  const logout=async()=>{const t=tokenRef.current;clearSession();setNotice(null);setInitError(null);if(t){try{await api('/logout',t,{})}catch{/* worker already unmounted; lease times out */}}void init()}
  const perform=async(type:ActionType,payload:Record<string,unknown>={})=>{
    if(ANDROID_MODE&&type==='MOCK_SLOT'){setNotice({type:'info',title:'Android 무료 테스트판',message:'이 앱에서는 결제 또는 모의 구매 기능을 사용할 수 없습니다.'});return}
    const s=stateRef.current,t=tokenRef.current
    if(!s||!t||pendingRef.current)return
    pendingRef.current=true;setPending(true);setConfirm(null)
    try{
      const r=await api<{ok:true;version:number;data:Record<string,unknown>}>('/actions',t,{action_id:newActionId(),expected_version:s.version,type,payload})
      if(tokenRef.current!==t)return
      const actual=typeof r.data?.message==='string'?r.data.message:'서버에서 처리했습니다. 최신 도시 상태를 확인하세요.'
      setNotice({type:'success',title:displayResult(type),message:actual});await refresh(t)
    }catch(e){if(tokenRef.current===t){setNotice({type:'error',title:e instanceof ApiError&&e.code==='STALE_VERSION'?'상태 갱신 필요':'명령을 실행하지 못했습니다',message:userError(e)});await refresh(t)}}
    finally{pendingRef.current=false;setPending(false)}
  }
  const ask=(type:ActionType,payload:Record<string,unknown>,title:string,detail:string)=>{if(ANDROID_MODE&&type==='MOCK_SLOT')return;setConfirm({type,payload,title,detail})}
  const chooseView=(v:View)=>{const next=ANDROID_MODE&&v==='compute'?'world':v;setView(next);setMobileMenu(false);if(ANDROID_MODE){setContextOpen(false);setDetailOpen(next!=='world');setLandscapeActivityOpen(false)}}
  const selectHex=(id:string)=>{setSelected(id);setSource(null);setView('world');if(ANDROID_MODE){setDetailOpen(false);setContextOpen(true);setMobileMenu(false);setLandscapeActivityOpen(false)}}
  const selectCity=(id:string)=>{setSelectedCityId(id);setView('city');if(ANDROID_MODE){setContextOpen(false);setDetailOpen(true);setMobileMenu(false)}}
  const closeCommandPanel=()=>{if(ANDROID_MODE){setDetailOpen(false);setContextOpen(false);setView('world')}else chooseView('world')}
  const featureIndex=useMemo(()=>new Map(geojson?.features.map(f=>[f.properties.id??f.id,f])??[]),[geojson])
  const regionIndex=useMemo(()=>new Map(state?.regions.map(r=>[r.id,r])??[]),[state?.regions])
  const copyInvite=async()=>{
    if(!state?.me.invite_code)return
    try{await navigator.clipboard.writeText(state.me.invite_code);setNotice({type:'success',title:'초대 코드 복사',message:'다른 시민에게 이 코드를 전달할 수 있습니다.'})}
    catch{setNotice({type:'info',title:'직접 복사',message:'초대 코드 입력란의 텍스트를 선택하여 복사하세요.'})}
  }
  if(!token)return <Lobby geojson={geojson} cities={cities} busy={loading} error={initError} onJoin={join} onRetry={()=>{void init();void loadMap()}}/>
  if(!state||!geojson)return <main className="loading-screen"><Logo/><div className="loader-ring"/><h2>{connection==='offline'||initError?'도시 연결 실패':'도시와 개인 영토를 불러오는 중'}</h2><p>{initError??'서버 연결 및 H3 영토 데이터를 확인합니다.'}</p><div className="button-row"><button className="btn btn-secondary" onClick={()=>{void loadMap();void refresh()}}>다시 시도</button><button className="btn btn-secondary" onClick={()=>void logout()}>로비</button></div></main>

  const me=state.me,res=me.resources
  const home=state.cities.find(c=>c.id===me.city_id)
  const alliance=state.alliances.find(a=>a.id===me.alliance_id)
  const viewedCity=state.cities.find(c=>c.id===selectedCityId)??home
  const gov=state.governance??EMPTY_GOV
  const own=state.regions.filter(r=>r.owner_id===me.id)
  const tile=selected?regionIndex.get(selected):undefined
  const feature=selected?featureIndex.get(selected):undefined
  const myTile=Boolean(tile?.owner_id===me.id)
  const tileCity=state.cities.find(c=>c.id===tile?.city_id)
  const tileAlliance=state.alliances.find(a=>a.id===tile?.alliance_id)
  const adjacent=(feature?.properties.neighbors??[]).map(id=>regionIndex.get(id)).filter((r):r is Region=>Boolean(r&&r.owner_id===me.id))
  const from=adjacent.find(r=>r.id===source)??adjacent[0]
  const ownedSelected=myTile?tile:own.find(r=>r.id===state.capital_id)??own[0]
  const cityRanking=[...state.cities].sort((a,b)=>b.power-a.power||a.id.localeCompare(b.id))
  const mayor=home?.mayor_id===me.id
  const controlled=me.owned_count??own.length
  const slotLimit=me.slot_limit??7
  const disable=connection!=='online'||pending
  const unavailable=connection!=='online'?'서버 연결을 확인하세요.':pending?'서버 응답을 기다리는 중입니다.':undefined
  const time=millis(state.server_time);const serverNow=Number.isFinite(time)?Math.max(time,Math.min(now,time+5000)):now
  const researchLeft=remaining(me.research_due_at,serverNow)
  const protection=remaining(tile?.protected_until,serverNow)
  const buildReason=unavailable??(!ownedSelected?'내 영토가 없습니다.':ownedSelected.level>=3?'최대 레벨입니다.':res.materials<30?'재료 30 필요':undefined)
  const researchReason=unavailable??(!ownedSelected?'내 영토가 없습니다.':researchLeft>0?'연구 진행 중':me.research_level>=3?'최대 연구 레벨입니다.':res.materials<20||res.energy<20?'재료 20 · 에너지 20 필요':undefined)
  const claimReason=unavailable??(!tile||!feature?.properties.claimable?'점령 가능한 블록을 선택하세요.':tile.owner_id?'이미 소유자가 있습니다.':tile.city_id!==me.city_id?'거주 도시에서만 개인 영토를 확장할 수 있습니다.':!from?'내 개인 영토와 인접해야 합니다.':protection>0?'현재 보호 중인 블록입니다.':controlled>=slotLimit?'영토 한도에 도달했습니다. 초대 또는 모의 슬롯을 확인하세요.':res.materials<10||res.energy<10?'재료 10 · 에너지 10 필요':undefined)
  const regionName=(id:string)=>featureIndex.get(id)?.properties.name??id
  const cityLabel=(id:string)=>cityName(state.cities.find(c=>c.id===id))||id
  const allianceName=(id:string)=>state.alliances.find(a=>a.id===id)?.name??id
  const visibleElections=[...(gov.elections??[])].sort((a,b)=>Number(isOpen(b))-Number(isOpen(a)))
  const visibleProposals=[...(gov.proposals??[])].sort((a,b)=>Number(isOpen(b))-Number(isOpen(a)))
  const visibleContests=[...(gov.contests??[])].sort((a,b)=>Number(isOpen(b))-Number(isOpen(a)))
  const otherAlliances=state.alliances.filter(a=>a.id!==me.alliance_id)
  const rivals=state.cities.filter(c=>c.id!==me.city_id&&c.alliance_id!==me.alliance_id)
  const chosenAlliance=otherAlliances.some(a=>a.id===joinAlliance)?joinAlliance:otherAlliances[0]?.id
  const chosenRival=rivals.some(c=>c.id===contestTarget)?contestTarget:rivals[0]?.id
  const cityCouncil=(gov.council??[]).filter(c=>c.city_id===home?.id)
  const representative=(gov.alliance_representatives??[]).find(r=>r.alliance_id===me.alliance_id)
  const panel=NAV.find(v=>v.id===view)!
  const ranks=(expanded=false)=><div className={'rank-list '+(expanded?'rank-expanded':'')}>{cityRanking.map((c,i)=><div className={'rank-row '+(c.id===me.city_id?'own-rank':'')} key={c.id}><span className="rank-index">{String(i+1).padStart(2,'0')}</span><FactionMark faction={{id:c.id,name:cityUI[c.id]?.en??c.name,color:state.alliances.find(a=>a.id===c.alliance_id)?.color??'#7c95a8'}} size={expanded?35:25}/><div className="rank-main"><strong>{cityName(c)}</strong>{expanded&&<small>시민 {number(c.population)} · {number(c.owned_count)}개 보유</small>}<div className="rank-bar"><span style={{backgroundColor:state.alliances.find(a=>a.id===c.alliance_id)?.color??'#7e9cae',width:String(Math.max(4,Math.min(100,c.power/Math.max(1,cityRanking[0]?.power??1)*100)))+'%'}}/></div></div><b>{number(c.power)}</b></div>)}</div>
  const tileActions=()=>{
    if(!feature||!tile)return <EmptyPanel onSelect={state.capital_id?()=>selectHex(state.capital_id!):undefined}/>
    const ownTag=myTile?'내 개인 영토':tile.owner_id?'다른 시민 소유':'중립 블록'
    return <><div className="tile-summary"><div className="tile-kicker"><span className={'badge '+(myTile?'accent-badge':'neutral-badge')}>{ownTag}</span><span className="tiny-text" title={tile.id}>{tile.id.slice(-9).toUpperCase()}</span></div><h3>{feature.properties.name}</h3><div className="tile-owner"><span className="color-dot" style={{background:tileAlliance?.color??'#7890a3'}}/>{cityName(tileCity)} · {tileAlliance?.name??'중립'}<span>Lv.{tile.level}</span></div>{protection>0&&<div className="inline-hint"><Icon name="lock" size={14}/> 보호 {protection}초</div>}</div>
      <div className="tile-metrics"><div><small>개인 공격력</small><strong className="accent-text">{number(me.power)}</strong></div><div><small>내 영토 한도</small><strong>{controlled}/{slotLimit}</strong></div></div>
      <div className="line-detail"><span>개인 소유자</span><b>{myTile?'나':tile.owner_alias??(tile.owner_id?'다른 시민':'없음')}</b></div><div className="line-detail"><span>도시</span><b>{cityName(tileCity)}</b></div><div className="line-detail"><span>H3 해상도</span><b>R10</b></div><div className="section-break"/>
      {myTile?<><div className="eyebrow">PERSONAL DEVELOPMENT</div><p className="action-copy">개인 소유 영토와 건물은 연맹이 바뀌어도 유지됩니다.</p><ActionButton primary icon="city" disabled={Boolean(buildReason)} reason={buildReason} onClick={()=>void perform('BUILD',{region_id:tile.id})}>발전 · 재료 30</ActionButton><ActionButton icon="research" disabled={Boolean(researchReason)} reason={researchReason} onClick={()=>void perform('RESEARCH',{region_id:tile.id})}>연구 · 재료/에너지 20</ActionButton></>:<><div className="eyebrow">PERSONAL EXPANSION</div><p className="action-copy">자신이 거주하는 도시의 인접 중립 블록만 확보할 수 있습니다. 개인 간 공격은 없습니다.</p>{adjacent.length>1?<label className="select-label">출발 블록<select value={from?.id??''} onChange={e=>setSource(e.target.value)}>{adjacent.map(r=><option value={r.id} key={r.id}>{regionName(r.id)}</option>)}</select></label>:<div className="line-detail"><span>출발 블록</span><b>{from?regionName(from.id):'인접 개인 영토 없음'}</b></div>}<ActionButton primary icon="expand" disabled={Boolean(claimReason)} reason={claimReason} onClick={()=>from&&ask('CLAIM',{from_id:from.id,to_id:tile.id},'개인 영토를 확장할까요?',regionName(tile.id)+'을 확보합니다. 재료 10, 에너지 10 소모.')}>육각형 영토 확보</ActionButton>{controlled>=slotLimit&&<ActionButton icon="box" onClick={()=>chooseView('invite')}>영토 한도 확장</ActionButton>}</>}
      <div className="tile-footer"><Icon name="lock" size={14}/> 실제 지도 위 가상 소유권 · 실제 재산과 무관</div>
    </>
  }
  const compactTerritory=()=>{
    if(!tile||!feature||!contextOpen||detailOpen||view!=='world')return null
    const reason=myTile?buildReason:claimReason
    const ownership=myTile?'내 개인 영토':tile.owner_alias??(tile.owner_id?'다른 시민':'중립')
    return <section className="territory-context" aria-label="선택 영토">
      <div className="context-heading"><div className="context-identity"><span className="context-hex" style={{'--context-color':tileAlliance?.color??'#90a4b4'} as React.CSSProperties}><Icon name={myTile?'city':'map'} size={21}/></span><div><h2>{feature.properties.name}</h2><small>{ownership} · {cityName(tileCity)} · Lv.{tile.level}</small></div></div><button className="icon-button context-close" aria-label="선택 영토 닫기" onClick={()=>setContextOpen(false)}><Icon name="close" size={20}/></button></div>
      <div className="context-actions">
        {myTile?<button className="btn btn-primary context-action" disabled={Boolean(buildReason)} onClick={()=>void perform('BUILD',{region_id:tile.id})}><Icon name="city" size={18}/> 발전 · 재료 30</button>:<button className="btn btn-primary context-action" disabled={Boolean(claimReason)} onClick={()=>from&&ask('CLAIM',{from_id:from.id,to_id:tile.id},'개인 영토를 확장할까요?',regionName(tile.id)+'을 확보합니다. 재료 10, 에너지 10 소모.')}><Icon name="expand" size={18}/> 육각형 영토 확보</button>}
        <button className="btn btn-secondary context-detail" aria-label="영토 상세 보기" onClick={()=>{setContextOpen(false);setDetailOpen(true)}}><Icon name="chevron" size={16}/> 상세</button>
      </div>
      <small className="context-hint">{reason??(myTile?'개인 시설을 한 단계 발전시킵니다.':'재료 10 · 에너지 10')}</small>
    </section>
  }
  const cityPanel=()=> <><Metric label={viewedCity?.id===me.city_id?'MY CITY / 내 거주 도시':'선택 도시'} value={cityName(viewedCity)} sub={viewedCity?allianceName(viewedCity.alliance_id):undefined}/><div className="city-metric-grid"><div><small>시민 수</small><strong>{number(viewedCity?.population)}</strong></div><div><small>도시 영향력</small><strong>{number(viewedCity?.power)}</strong></div><div><small>보유 블록</small><strong>{number(viewedCity?.owned_count)}</strong></div><div><small>전체 구역</small><strong>{number(viewedCity?.total_cells)}</strong></div></div><Card title="도시 정부" description="시장이 선출되어야 도시 제안을 개설할 수 있습니다."><div className="line-detail"><span>시장</span><b>{viewedCity?.mayor_alias??'선출 전'}</b></div><div className="line-detail"><span>현재 연맹</span><b>{viewedCity?allianceName(viewedCity.alliance_id):'—'}</b></div>{viewedCity?.id===me.city_id&&<ActionButton primary icon="flag" onClick={()=>chooseView('council')}>선거와 의회</ActionButton>}</Card>{viewedCity?.id===me.city_id&&<Card title="도시 전력 관리" description="가상 게임 유닛 생산 및 정비 상태를 확인합니다."><ActionButton primary icon="repair" onClick={()=>chooseView('units')}>전력 생산·정비</ActionButton></Card>}<Card title="나의 소유 영토" value={controlled+'/'+slotLimit}><Progress value={controlled} max={slotLimit}/><div className="owned-list">{own.slice(0,37).map(r=><button className="owned-row" key={r.id} onClick={()=>selectHex(r.id)}><span>{regionName(r.id)}</span><b>Lv.{r.level}</b><Icon name="chevron" size={14}/></button>)}</div></Card>{viewedCity?.id!==me.city_id&&<ActionButton icon="city" onClick={()=>setSelectedCityId(me.city_id)}>내 도시 보기</ActionButton>}</>
  const electionCard=(e:Election)=>{
    const active=isOpen(e),left=remaining(e.ends_at,serverNow)
    const canVote=active&&e.eligible&&e.my_vote==null&&left>0&&!disable
    return <Card key={e.id} title={e.scope==='city'?cityLabel(e.city_id??me.city_id)+' 시장·의원 선거':'연맹 대표 선거'} description={(e.scope==='alliance'?allianceName(e.alliance_id??me.alliance_id):'시민 1인 1표')+' · '+govStatus(e.status)} value={active?clockLabel(left):'완료'}><div className="line-detail"><span>투표 참여</span><b>{e.votes_count}/{e.eligible_count}</b></div><Progress value={e.votes_count} max={e.eligible_count}/>{e.candidates.length===0&&<p className="muted">등록된 후보가 없습니다.</p>}<div className="candidate-list">{e.candidates.map(c=><div className="candidate-row" key={c.id}><div><strong>{c.alias}{c.id===me.id?' (나)':''}</strong><small>{number(c.votes)}표{e.winner_id===c.id?' · 당선':''}{e.my_vote===c.id?' · 내 투표':''}</small></div>{active&&<button className="mini-btn" disabled={!canVote} onClick={()=>ask('ELECTION_VOTE',{election_id:e.id,candidate_id:c.id},'최종 투표 확인',c.alias+' 후보에게 1표를 행사합니다. 투표 후 변경할 수 없습니다.')}>투표</button>}</div>)}</div>{active&&<><ActionButton icon="flag" disabled={disable||!e.eligible||e.my_candidate||left===0} reason={unavailable??(!e.eligible?'투표 자격 없음':e.my_candidate?'이미 후보입니다.':left===0?'선거가 종료되었습니다.':undefined)} onClick={()=>void perform('ELECTION_NOMINATE',{election_id:e.id})}>내 후보 등록</ActionButton><ActionButton icon="check" primary disabled={disable||!e.can_finalize} reason={unavailable??'종료 시각 또는 전원 투표 후 확정'} onClick={()=>void perform('ELECTION_FINALIZE',{election_id:e.id})}>선거 결과 확정</ActionButton></>}{!active&&e.winner_id==null&&<Hint>당선 결과가 없습니다. 동점 또는 유효표 부족일 수 있습니다.</Hint>}</Card>
  }
  const electionPanel=()=> <><Metric label="CIVIC VOTE / 시민 1인 1표" value={cityName(home)} sub={mayor?'시장':'시민'} icon="flag"/><Card title="현재 선출직" description="하드웨어·결제와 투표권은 관련 없습니다."><div className="line-detail"><span>시장</span><b>{home?.mayor_alias??'미선출'}</b></div>{cityCouncil.length===0?<p className="muted">선출된 의원이 없습니다.</p>:cityCouncil.map(c=><div className="line-detail" key={c.player_id}><span>의원 {c.rank}</span><b>{c.alias}</b></div>)}<div className="line-detail"><span>연맹 대표</span><b>{representative?.representative_alias??'미선출'}</b></div></Card><ActionButton primary icon="flag" disabled={disable||visibleElections.some(e=>isOpen(e)&&e.scope==='city'&&e.city_id===me.city_id)} reason={unavailable??'현재 진행 중인 도시 선거가 있습니다.'} onClick={()=>void perform('ELECTION_OPEN',{scope:'city'})}>시장·의원 선거 개설</ActionButton><ActionButton icon="flag" disabled={disable||!mayor||visibleElections.some(e=>isOpen(e)&&e.scope==='alliance'&&e.alliance_id===me.alliance_id)} reason={unavailable??(!mayor?'선출 시장만 연맹 대표 선거 개설 가능':'진행 중인 대표 선거가 있습니다.')} onClick={()=>void perform('ELECTION_OPEN',{scope:'alliance'})}>연맹 대표 선거 개설</ActionButton><Hint>로컬 선거 기간 60초 · 참여 시민 자격은 서버의 선거 시점 스냅샷으로 결정.</Hint><h4 className="eyebrow">ELECTIONS / 선거</h4>{visibleElections.length?visibleElections.slice(0,12).map(electionCard):<p className="muted">선거가 없습니다.</p>}</>
  const proposalCard=(p:Proposal)=>{
    const active=isOpen(p),left=remaining(p.ends_at,serverNow),unvoted=p.my_vote==null
    return <Card key={p.id} title={proposalNames[p.type]??p.type} description={cityLabel(p.city_id)+' · '+(p.type==='CITY_CONTEST'?cityLabel(p.target_id):p.type==='JOIN_ALLIANCE'?allianceName(p.target_id):'독립 연맹')+' · '+govStatus(p.status)} value={active?clockLabel(left):'완료'}><div className="vote-tally"><div><small>찬성</small><strong>{p.yes}</strong></div><div><small>반대</small><strong>{p.no}</strong></div><div><small>유권자</small><strong>{p.eligible_count}</strong></div></div><Progress value={p.yes} max={p.eligible_count}/>{p.my_vote!=null&&<Hint icon="check">내 투표: {p.my_vote?'찬성':'반대'}</Hint>}{active&&<><div className="button-row"><button className="btn btn-primary" disabled={disable||!p.eligible||!unvoted||left===0} onClick={()=>ask('PROPOSAL_VOTE',{proposal_id:p.id,approve:true},'찬성 투표','시민 1인 1표. 찬성을 기록합니다.')}>찬성</button><button className="btn btn-secondary" disabled={disable||!p.eligible||!unvoted||left===0} onClick={()=>ask('PROPOSAL_VOTE',{proposal_id:p.id,approve:false},'반대 투표','시민 1인 1표. 반대를 기록합니다.')}>반대</button></div><ActionButton icon="check" disabled={disable||!p.can_finalize} reason={unavailable??'다수결 또는 종료 후 확정 가능'} onClick={()=>void perform('PROPOSAL_FINALIZE',{proposal_id:p.id})}>제안 결과 확정</ActionButton></>}</Card>
  }
  const alliancePanel=()=> <><Metric label="현재 소속 연맹" value={alliance?.name??me.alliance_id} sub={String(alliance?.city_count??0)+' 도시'} icon="box"/><Card title="연맹 현황" description="도시별 소속은 시민 투표 또는 도시 대전 결과로 변경됩니다.">{state.cities.filter(c=>c.alliance_id===me.alliance_id).map(c=><button key={c.id} className="owned-row" onClick={()=>selectCity(c.id)}><span>{cityName(c)}</span><b>{number(c.power)}</b><Icon name="chevron" size={14}/></button>)}<div className="line-detail"><span>대표</span><b>{representative?.representative_alias??'미선출'}</b></div></Card><Card title="연맹 가입·탈퇴 제안" description="시장만 제안할 수 있고 전체 자격 시민의 과반이 찬성해야 합니다."><label className="select-label">가입 대상 연맹<select value={chosenAlliance??''} onChange={e=>setJoinAlliance(e.target.value)} disabled={!otherAlliances.length}>{otherAlliances.map(a=><option value={a.id} key={a.id}>{a.name}</option>)}</select></label><ActionButton primary icon="box" disabled={disable||!mayor||!chosenAlliance} reason={unavailable??(!mayor?'선출 시장만 제안 가능':'가입 대상 없음')} onClick={()=>chosenAlliance&&ask('PROPOSAL_OPEN',{type:'JOIN_ALLIANCE',target_id:chosenAlliance},'연맹 가입 제안','시민 투표를 개설합니다. 확정 전까지 소속은 유지됩니다.')}>가입 제안 개설</ActionButton><ActionButton icon="flag" disabled={disable||!mayor} reason={unavailable??'선출 시장만 제안 가능'} onClick={()=>ask('PROPOSAL_OPEN',{type:'LEAVE_ALLIANCE',target_id:''},'연맹 탈퇴 제안','시민 과반 찬성 후 단독 연맹이 됩니다.')}>탈퇴 제안 개설</ActionButton></Card><h4 className="eyebrow">PROPOSALS / 시민 제안</h4>{visibleProposals.filter(p=>p.type!=='CITY_CONTEST').length?visibleProposals.filter(p=>p.type!=='CITY_CONTEST').slice(0,12).map(proposalCard):<p className="muted">연맹 제안 없음.</p>}</>
  const contestCard=(c:Contest)=>{
    const left=remaining(c.ends_at??c.end_at,serverNow),active=isOpen(c)
    const max=Math.max(1,c.attacker_power,c.defender_power)
    return <Card key={c.id} title={cityLabel(c.attacker_city_id)+' vs '+cityLabel(c.defender_city_id)} description={govStatus(c.status)+' · 가상 도시 영향력 경쟁'} value={active?clockLabel(left):'완료'}><div className="contest-power"><div><span>{cityLabel(c.attacker_city_id)}</span><b>{number(c.attacker_power)}</b></div><Progress value={c.attacker_power} max={max}/><div><span>{cityLabel(c.defender_city_id)}</span><b>{number(c.defender_power)}</b></div><Progress value={c.defender_power} max={max}/></div><div className="line-detail"><span>시민 참여</span><b>{c.support_count}/{c.eligible_count}</b></div>{c.winner_city_id&&<Hint icon="check">서버 판정 승리 도시: {cityLabel(c.winner_city_id)}. 개인 영토와 건물은 유지됩니다.</Hint>}{active&&<><ActionButton primary icon="power" disabled={disable||!c.eligible||c.my_vote||left===0} reason={unavailable??(!c.eligible?'대전 참가 자격 없음':c.my_vote?'이미 참여했습니다.':'대전 종료')} onClick={()=>void perform('CONTEST_SUPPORT',{contest_id:c.id})}>도시 대전 참여</ActionButton><ActionButton icon="check" disabled={disable||!c.can_finalize} reason={unavailable??'종료 또는 전원 참여 후 확정'} onClick={()=>void perform('CONTEST_FINALIZE',{contest_id:c.id})}>대전 결과 확정</ActionButton></>}</Card>
  }
  const contestPanel=()=> <><Metric icon="power" label="CITY CONTEST / 내 도시 영향력" value={number(home?.power)} sub={cityName(home)}/><Hint icon="lock">개인 간 공격 없음. 같은 연맹은 대전 불가. 승리한 도시의 연맹으로 상대 도시 소속만 변경되고, 개인 영토·건물은 유지됩니다.</Hint><Card title="가상 전력 기여" description="대전에 참여한 시민의 준비된 유닛은 게임 점수에 반영되며, 대전 동안 잠기고 판정 후 손상될 수 있습니다."><ActionButton icon="repair" onClick={()=>chooseView('units')}>전력 생산·정비</ActionButton></Card><Card title="도시 대전 제안" description="시장 제안 및 시민 과반수 찬성 시 즉시 대전을 개설합니다."><label className="select-label">경쟁 도시<select disabled={!chosenRival} value={chosenRival??''} onChange={e=>setContestTarget(e.target.value)}>{rivals.map(c=><option key={c.id} value={c.id}>{cityName(c)} · {allianceName(c.alliance_id)}</option>)}</select></label><ActionButton primary icon="power" disabled={disable||!mayor||!chosenRival} reason={unavailable??(!mayor?'시장만 대전 제안 가능':'다른 연맹 도시가 없습니다.')} onClick={()=>chosenRival&&ask('PROPOSAL_OPEN',{type:'CITY_CONTEST',target_id:chosenRival},'도시 대전 제안','시민 투표를 개설합니다. 같은 연맹은 경쟁할 수 없습니다.')}>대전 제안 개설</ActionButton></Card><h4 className="eyebrow">CONTEST VOTES / 대전 투표</h4>{visibleProposals.filter(p=>p.type==='CITY_CONTEST').length?visibleProposals.filter(p=>p.type==='CITY_CONTEST').slice(0,12).map(proposalCard):<p className="muted">대전 제안 없음.</p>}<div className="section-break"/><h4 className="eyebrow">ONGOING CONTESTS / 도시 대전</h4>{visibleContests.length?visibleContests.slice(0,12).map(contestCard):<p className="muted">도시 대전 없음. 데모 라운드는 60초입니다.</p>}</>
  const unitNames:Record<UnitKind,string>={TANK:'전차',AIRCRAFT:'항공기'}
  const unitIcons:Record<UnitKind,string>={TANK:'tank',AIRCRAFT:'aircraft'}
  const unitStatuses:Record<UnitStatus,string>={producing:'생산 중',ready:'준비 완료',engaged:'대전 잠김',damaged:'손상',repairing:'정비 중',cooldown:'재정비 대기'}
  const costText=(c:GameCost)=>'식량 '+number(c.food)+' · 재료 '+number(c.materials)+' · 에너지 '+number(c.energy)
  const canAfford=(c:GameCost)=>res.food>=c.food&&res.materials>=c.materials&&res.energy>=c.energy
  const unitsPanel=()=>{
    const units=me.units
    if(!units||!Array.isArray(units.items)||!Array.isArray(units.catalog))return <Hint>전력 데이터를 불러오지 못했습니다. 최신 서버 상태를 확인하세요.</Hint>
    return <>
      <Metric icon="power" label="GAME UNIT POWER / 준비된 전력" value={'+'+number(units.ready_power)} sub={'반영 상한 '+number(units.contribution_cap)}/>
      <div className="unit-fleet-summary"><span>보유 전력 <b>{units.occupied}/{units.limit}</b></span><Progress value={units.occupied} max={units.limit}/><small>준비 완료된 유닛만 게임 점수에 기여합니다.</small></div>
      <Hint icon="lock">가상 게임 자원과 추상 점수입니다. 대전 참여 시 준비된 유닛은 잠기며, 판정 후 일부는 손상되거나 재정비 대기 상태가 될 수 있습니다. 개인 간 공격은 없습니다.</Hint>
      <h4 className="eyebrow">PRODUCTION / 전력 생산</h4>
      <div className="unit-catalog">{units.catalog.map(c=>{
        const reason=unavailable??(units.occupied>=units.limit?'보유 전력 한도에 도달했습니다.':!canAfford(c.production_cost)?'생산 자원이 부족합니다.':undefined)
        return <Card key={c.kind} title={unitNames[c.kind]} description={'게임 점수 +'+number(c.power)+' · 생산 '+number(c.production_seconds)+'초'}><div className="unit-card-identity"><span className="unit-symbol"><Icon name={unitIcons[c.kind]} size={27}/></span><div><small>생산 필요 자원</small><strong>{costText(c.production_cost)}</strong></div></div><ActionButton primary icon="box" disabled={Boolean(reason)} reason={reason} onClick={()=>ask('UNIT_PRODUCE',{kind:c.kind},unitNames[c.kind]+' 생산 확인',costText(c.production_cost)+'을 소모합니다. 서버 기준 생산 시간 '+number(c.production_seconds)+'초, 준비 완료 시 게임 점수 +'+number(c.power)+'.')}>{unitNames[c.kind]} 생산</ActionButton></Card>
      })}</div>
      <h4 className="eyebrow">FLEET / 전력 정비</h4>
      {units.items.length===0?<p className="muted">아직 생산한 유닛이 없습니다.</p>:<div className="unit-fleet">{units.items.map((u,i)=>{
        const left=remaining(u.available_at,serverNow)
        const timer=['producing','repairing','cooldown'].includes(u.status)||(u.status==='damaged'&&left>0)
        const repairReason=unavailable??(u.status!=='damaged'?'손상된 유닛만 정비할 수 있습니다.':left>0?'서버 재정비 대기 시간이 남았습니다.':!canAfford(u.repair_cost)?'정비 자원이 부족합니다.':undefined)
        return <article className="feature-card unit-fleet-card" key={u.id} data-unit-id={u.id} data-unit-status={u.status}><div className="unit-card-header"><span className="unit-symbol"><Icon name={unitIcons[u.kind]} size={23}/></span><div><strong>{unitNames[u.kind]} {i+1}</strong><small>게임 점수 +{number(u.power)}</small></div><span className={'unit-status unit-status-'+u.status}>{unitStatuses[u.status]??u.status}</span></div>
        {timer&&<div className="line-detail"><span>남은 시간</span><b className="unit-countdown">{left>0?clockLabel(left):'서버 갱신 중'}</b></div>}
        {u.status==='engaged'&&<p className="muted">도시 대전 판정까지 사용·정비 불가</p>}
        {u.status==='damaged'&&<><div className="unit-repair-cost"><small>정비 필요 자원 · {number(u.repair_seconds)}초</small><strong>{costText(u.repair_cost)}</strong></div><ActionButton primary icon="repair" disabled={Boolean(repairReason)} reason={repairReason} onClick={()=>ask('UNIT_REPAIR',{unit_id:u.id},unitNames[u.kind]+' 정비 확인',costText(u.repair_cost)+'을 추가 소모합니다. 서버 기준 정비 시간 '+number(u.repair_seconds)+'초 동안 점수에 기여하지 않습니다.')}>{unitNames[u.kind]} 정비</ActionButton></>}
        </article>
      })}</div>}
      <Hint>실제 결제나 현금·연산 보상이 없는 게임 자원 전용 기능입니다.</Hint>
    </>
  }
  const coinReason=unavailable??(!Number.isFinite(me.coins)?'코인 상태를 확인할 수 없습니다.':me.coins!<5?'게임 코인 5개가 필요합니다.':res.materials>490?'재료 저장 상한에 도달했습니다.':undefined)
  const invitePanel=()=> <><Metric label="PERSONAL SLOTS / 개인 영토" value={controlled+'/'+slotLimit} sub="최대 37칸" icon="expand"/><Progress value={controlled} max={slotLimit}/><Card title="친구 초대 코드" description="유효한 신규 시민이 의미 있는 행동 2회, 데모 거주 60초를 충족하면 영토 한도 +1."><div className="invite-copy"><input aria-label="나의 초대 코드" readOnly value={me.invite_code??''} onFocus={e=>e.target.select()}/><button className="mini-btn" onClick={()=>void copyInvite()}>복사</button></div><div className="line-detail"><span>받을 수 있는 보상</span><b>{number(me.invite_qualified_count)}개</b></div><ActionButton primary icon="check" disabled={disable||me.invite_qualified_count<=0||slotLimit>=37} reason={unavailable??(slotLimit>=37?'최대 한도입니다.':'자격 충족 초대가 없습니다.')} onClick={()=>void perform('INVITE_CLAIM')}>초대 한도 보상 받기</ActionButton></Card>{!ANDROID_MODE&&<Card title="모의 영토 슬롯" description="실제 결제 없이 +1칸을 적용하는 로컬 테스트입니다." value="+1"><span className="badge neutral-badge">실제 결제 없음</span><ActionButton icon="box" disabled={disable||slotLimit>=37} reason={unavailable??'최대 한도입니다.'} onClick={()=>ask('MOCK_SLOT',{},'모의 슬롯 확장','영토 한도를 1칸 늘립니다. 실제 결제나 현금 거래가 발생하지 않습니다.')}>모의 슬롯 확장</ActionButton></Card>}<Card title="게임 코인" description={ANDROID_MODE?'게임 내 활동으로 획득하는 비현금 자원입니다. 실제 화폐·거래·결제 기능과 무관합니다.':'DB에만 기록되는 비현금 게임 자원입니다. 유효한 영토·발전·연구 행동으로 획득하며 연산 CP와 별개입니다.'} value={number(me.coins)}><ActionButton primary icon="materials" disabled={Boolean(coinReason)} reason={coinReason} onClick={()=>ask('COIN_REDEEM',{},'게임 코인 교환','게임 코인 5개를 소비하여 게임 재료 10개를 얻습니다. 현금 가치나 거래 기능은 없습니다.')}>코인 5 → 재료 10</ActionButton>{Array.isArray(me.coin_ledger)&&me.coin_ledger.length>0&&<div className="coin-history">{me.coin_ledger.slice(0,5).map(e=><div className="line-detail" key={e.id}><span>{e.reason}</span><b title={safeTime(e.time)}>{e.delta>0?'+':''}{number(e.delta)} · {number(e.balance)} 잔액</b></div>)}</div>}</Card><Hint>{ANDROID_MODE?'기본 한도 7개, 초대 보상으로 확장 최대 37개. 실제 결제 없이 진행되는 무료 테스트판입니다.':'기본 한도 7개, 확장 최대 37개. 데모의 초대 검증은 로컬이며 실서비스의 부정 가입 방지 체계는 아직 검증되지 않았습니다.'}</Hint></>
  const researchPanel=()=> <><Metric icon="research" label="연구 레벨" value={number(me.research_level)} sub="/ 3"/><Card title="기술 연구" description="연구 레벨마다 개인 공격력 +3%. 도시 대전에는 서버가 계산한 시민 힘을 사용합니다.">{ownedSelected&&<div className="line-detail"><span>대상 영토</span><b>{regionName(ownedSelected.id)}</b></div>}<ActionButton primary icon="research" disabled={Boolean(researchReason)} reason={researchReason} onClick={()=>ownedSelected&&void perform('RESEARCH',{region_id:ownedSelected.id})}>연구 · 재료/에너지 20</ActionButton></Card><Hint>{ANDROID_MODE?'모바일 게임에서도 모든 시민 권리와 기본 플레이가 동일합니다.':'연산 참여와 투표권은 서로 독립적입니다. 연산 없이도 시민 권리와 기본 플레이를 사용할 수 있습니다.'}</Hint></>
  return <div className={"game-shell city-shell"+(ANDROID_MODE?" android-client map-first":"")}>
    <header className="topbar"><Logo/><div className="hud"><Stat label="식량 FOOD" value={res.food} icon="food" accent="food-color"/><Stat label="재료 MATERIALS" value={res.materials} icon="materials" accent="materials-color"/><Stat label="에너지 ENERGY" value={res.energy} icon="energy" accent="energy-color"/></div><div className="topbar-right"><div className="season-box"><small>PERSONAL HEX</small><strong><Icon name="expand" size={15}/>{controlled}/{slotLimit}</strong></div><span className={'badge status-chip '+(connection==='online'?'status-online':'status-offline')}><span className="status-dot"/>{connection==='online'?'LOCAL LIVE':'연결 끊김'}</span>{ANDROID_MODE&&<div className="android-edge-controls"><button className="icon-button" title="최신 상태" aria-label="세계 상태 새로고침" onClick={()=>{void refresh();if(mapError)void loadMap(state.regions.length)}}><Icon name="refresh" size={19}/></button><button className="icon-button" aria-label="최근 활동 기록" aria-expanded={landscapeActivityOpen} title="최근 활동 기록" onClick={()=>{setShowActivity(true);setLandscapeActivityOpen(v=>!v);setContextOpen(false);setDetailOpen(false);setView('world')}}><Icon name="clock" size={19}/></button></div>}<button className="account-button" onClick={()=>chooseView('settings')} title="설정" aria-label="설정"><FactionMark faction={{id:me.city_id,color:alliance?.color??'#8197ad',name:cityUI[me.city_id]?.en}} size={33}/><span><strong>{me.alias}</strong><small>{ANDROID_MODE?'ANDROID TEST':me.platform==='mobile'?'MOBILE':'DESKTOP'}</small></span></button></div></header>
    <main className="workspace"><aside className={'sidebar '+(mobileMenu?'sidebar-open':'')} aria-label="게임 메뉴"><div className="side-scroll"><h2 className="eyebrow side-label">CITY COMMAND CENTER</h2><div className="nation-card"><FactionMark faction={{id:me.city_id,color:alliance?.color??'#4dcebe',name:cityUI[me.city_id]?.en}} size={43}/><div><h3>{cityName(home)}</h3><p>{alliance?.name??me.alliance_id} · {mayor?'시장':'시민'}</p></div><span className="country-stripe" style={{background:alliance?.color??'#4dcebe'}}/></div>
      <div className="side-territory"><span>내 영토 <b>{controlled}/{slotLimit}</b></span><Progress value={controlled} max={slotLimit}/><span>게임 코인 <b>{number(me.coins)}</b></span></div>
      <nav className="nav-list">{NAV.map(n=><button key={n.id} className={'nav-item '+(view===n.id?'nav-active':'')} onClick={()=>chooseView(n.id)} aria-current={view===n.id?'page':undefined}><Icon name={n.icon} size={18}/><span><strong>{n.label}</strong><small>{n.sub}</small></span>{view===n.id&&<Icon name="chevron" size={14} className="nav-chevron"/>}</button>)}</nav><div className="sidebar-rank"><div className="section-break"/><h2 className="eyebrow side-label">CITY RANK</h2>{ranks()}</div></div>
      <div className="device-footer">{ANDROID_MODE?<><span className="eyebrow">ANDROID / FREE TEST</span><div><Icon name="mobile" size={18}/><strong>모바일 전용</strong></div><small>개인 공격력 {number(me.power)} · 무료 테스트판</small></>:<><span className="eyebrow">DEVICE CAPACITY</span><div><Icon name={me.platform} size={18}/><strong title={me.capacity_tier}>{capacityLabel(me.capacity_tier)}</strong><b className="accent-text">{percentage(me.compute_bonus)}</b></div><small>개인 공격력 {number(me.power)} · 게임용 데모</small><button className="btn-text" onClick={()=>chooseView('compute')}>연산 설정 <Icon name="chevron" size={12}/></button></>}</div></aside>
      <section className="map-section"><div className="map-head"><div><div className="eyebrow">WORLD ATLAS / CITY FEDERATION</div><h1>{view==='world'?'세계 지도':panel.label}</h1><p><span className="status-dot"/> {cityName(home)} 시민 · 실제 지리 기반 가상 도시</p></div><div className="map-tools"><button className={'map-toggle '+(follow?'selected':'')} aria-pressed={follow} onClick={()=>setFollow(v=>!v)} title="개인 영토 자동 확장"><Icon name="expand" size={17}/><span>자동 확장 {follow?'ON':'OFF'}</span></button><button className="icon-button" title="최신 상태" aria-label="세계 상태 새로고침" onClick={()=>{void refresh();if(mapError)void loadMap(state.regions.length)}}><Icon name="refresh" size={18}/></button>{ANDROID_MODE&&<button className="landscape-feed-toggle icon-button" aria-label="최근 활동 기록" aria-expanded={landscapeActivityOpen} title="최근 활동 기록" onClick={()=>{setShowActivity(true);setLandscapeActivityOpen(v=>!v)}}><Icon name="clock" size={18}/></button>}<button className="mobile-menu-toggle icon-button" aria-label="메뉴 열기" onClick={()=>setMobileMenu(v=>!v)}><Icon name="settings"/></button></div></div>
        <div className="map-stage"><WorldMap geojson={geojson} regions={state.regions} factions={state.alliances} selectedId={selected} capitalId={state.capital_id} ownPlayerId={me.id} ownCityId={me.city_id} ownFactionId={me.alliance_id} cities={state.cities} onCitySelect={selectCity} onSelect={selectHex} follow={follow}/>{connection==='offline'&&<div className="map-connection-overlay"><Icon name="alert"/> 마지막 서버 상태를 표시 중입니다. <button className="btn-text" onClick={()=>void refresh()}>재연결</button></div>}</div>
        <div className="map-footer"><span><b>{controlled}</b> 개인 블록</span><span><b>{number(home?.owned_count)}/{number(home?.total_cells)}</b> 거주 도시</span><span><b>{state.regions.length}</b> 전체 데모</span>{(state.regions.length!==geojson.features.length||mapError)&&<span className="map-sync-indicator" role="status">지도 동기화 중</span>}<span className="map-footer-label"><Icon name="map" size={13}/> 실제 지리 / 가상 게임</span><span className="version-tag">REV {state.version}</span></div>
      </section>
      {ANDROID_MODE&&compactTerritory()}
      {(!ANDROID_MODE||detailOpen)&&<aside className={"detail-panel"+(ANDROID_MODE?" command-overlay":"")} aria-label="명령 패널"><PanelHeading eyebrow={view==='world'?'PERSONAL TERRITORY':panel.sub.toUpperCase()} title={view==='world'?'개인 영토 정보':panel.label} action={<button className="icon-button panel-back" aria-label={ANDROID_MODE?"명령 패널 닫기":"지도 메뉴"} onClick={closeCommandPanel}><Icon name={ANDROID_MODE?"close":"map"} size={ANDROID_MODE?20:16}/></button>}/>
      <div className="detail-content">
        {view==='world'&&tileActions()}
        {view==='city'&&cityPanel()}
        {view==='research'&&researchPanel()}
        {view==='council'&&electionPanel()}
        {view==='alliance'&&alliancePanel()}
        {view==='contest'&&contestPanel()}
        {view==='units'&&unitsPanel()}
        {view==='invite'&&invitePanel()}
        {view==='rank'&&<><Metric label="내 도시 순위" icon="rank" value={'#'+(cityRanking.findIndex(c=>c.id===me.city_id)+1)} sub="현재 서버 영향력"/>{ranks(true)}<Card title="연맹 순위" description="각 연맹의 도시 수와 서버 공격력 합계.">{[...state.alliances].sort((a,b)=>b.power-a.power).map((a,i)=><div className="rank-row" key={a.id}><span>{i+1}</span><FactionMark faction={a} size={27}/><div className="rank-main"><strong>{a.name}</strong><small>도시 {a.city_count} · 시민 {a.population}</small></div><b>{number(a.power)}</b></div>)}</Card></>}
        {!ANDROID_MODE&&view==='compute'&&<div className="compute-view"><div className="badge local-badge">OPT-IN / LOCAL ONLY</div><Metric icon="chip" label="기기 게임 보너스" value={percentage(me.compute_bonus)} sub={me.platform==='mobile'?'상한 +10%':'상한 +50%'}/><Suspense fallback={<p className="muted">연산 패널 준비 중…</p>}><ComputePanel key={token} token={token} platform={me.platform} onCapacity={()=>void refresh()}/></Suspense></div>}
        {view==='settings'&&<><Card title={ANDROID_MODE?'Android 테스트판':'기기 프로필'} description={ANDROID_MODE?'게임 플레이 전용. 위치 권한이나 기기 연산 테스트, 결제 기능을 사용하지 않습니다.':'이 설정은 데모용이며 실제 하드웨어 인증이 아닙니다.'} value={ANDROID_MODE?'모바일':me.platform==='mobile'?'모바일':'PC'}>{ANDROID_MODE?<div className="line-detail"><span>서비스 상태</span><b>비공개 무료 테스트</b></div>:<><div className="line-detail"><span>기기 보너스 상한</span><b>{me.platform==='mobile'?'+10%':'+50%'}</b></div><div className="line-detail"><span>검증 등급</span><b>{capacityLabel(me.capacity_tier)}</b></div></>}</Card><Card title="지도 자동 확장" description="개인 보유 블록이 늘어날 때 지도 범위를 확장합니다."><button className={'btn btn-secondary toggle-button '+(follow?'toggle-on':'')} onClick={()=>setFollow(v=>!v)} aria-pressed={follow}>자동 확장<span className="switch-track"><i/></span></button></Card><Card title="세션 종료" description={ANDROID_MODE?'세션을 종료하고 로비로 이동합니다.':'연산 패널이 즉시 종료된 후 로비로 이동합니다.'}><button className="btn btn-secondary" onClick={()=>void logout()}><Icon name="logout"/> 로비로 돌아가기</button></Card></>}
      </div></aside>}
      <section className={'activity-panel '+(!showActivity?'activity-collapsed':'')+(landscapeActivityOpen?' landscape-feed-open':'')}><button className="activity-heading" onClick={()=>{if(ANDROID_MODE)setLandscapeActivityOpen(false);else setShowActivity(v=>!v)}} aria-expanded={showActivity}><div><span className="activity-dot"/><strong>ACTIVITY FEED</strong><span>최근 확인된 서버 이벤트</span></div><span className="activity-normal-label">{showActivity?'접기 −':'펼치기 +'}</span><span className="activity-landscape-close">닫기 ×</span></button>{showActivity&&<div className="activity-list">{state.events.length?state.events.slice(0,20).map(e=><div className="event-row" key={e.id}><time>{safeTime(e.time)}</time><span className="event-type">{e.type.replaceAll('_',' ')}</span><p>{e.message}</p></div>):<div className="activity-empty">영토 확장이나 선거를 시작해 보세요.</div>}</div>}</section>
    </main><footer className="statusbar"><span><span className="status-dot"/> LOCAL ALPHA · CITY FEDERATION</span><span>실제 재산·소유권과 무관 · 실제 결제 없음 · 민주 투표 독립</span><span>v4.0</span></footer>
    <div className="mobile-nav">{NAV.filter(n=>(ANDROID_MODE?['world','city','council','contest','invite']:['world','city','council','contest','compute']).includes(n.id)).map(n=><button key={n.id} className={view===n.id?'active':''} onClick={()=>chooseView(n.id)}><Icon name={n.icon} size={19}/><span>{n.id==='council'?'선거':n.id==='contest'?'대전':n.label.split(' ')[0]}</span></button>)}<button className={mobileMenu?'active':''} onClick={()=>setMobileMenu(v=>!v)}><Icon name="box" size={19}/><span>전체</span></button></div>
    {notice&&<div className="toast-region"><ErrorBar notice={notice} onClose={()=>setNotice(null)}/></div>}
    {confirm&&<div className="modal-backdrop" onClick={()=>setConfirm(null)}><section className="confirm-modal" role="dialog" aria-modal="true" aria-labelledby="confirm-title" onClick={e=>e.stopPropagation()}><div className="modal-icon"><Icon name="flag" size={27}/></div><h2 id="confirm-title">{confirm.title}</h2><p>{confirm.detail}</p><div className="button-row"><button className="btn btn-secondary" onClick={()=>setConfirm(null)}>취소</button><button autoFocus className="btn btn-primary" disabled={disable} onClick={()=>void perform(confirm.type,confirm.payload)}>확인</button></div></section></div>}{mobileMenu&&<div className="mobile-sidebar-overlay" onClick={()=>setMobileMenu(false)}/>}
  </div>
}
