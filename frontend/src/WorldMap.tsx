import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import maplibregl, { type GeoJSONSource, type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import "./map.css";

type Coord=[number,number];
type Region={id:string;faction_id:string|null;city_id?:string;owner_id?:string|null;owner_alias?:string|null;alliance_id?:string|null;level:number;protected_until:string|null};
type Faction={id:string;name:string;color:string};
type City={id:string;name:string;center:Coord;alliance_id:string;population?:number;total_cells?:number;owned_count?:number};
type MapProps={geojson:any;regions:Region[];factions:Faction[];selectedId:string|null;capitalId:string|null;onSelect:(id:string)=>void;follow:boolean;ownFactionId?:string|null;ownPlayerId?:string|null;cities?:City[];ownCityId?:string|null;onCitySelect?:(id:string)=>void};
type Collection={type:"FeatureCollection";features:any[];metadata?:Record<string,unknown>};
const EMPTY:Collection={type:"FeatureCollection",features:[]};
const CENTER:Coord=[127.945278,37.351389];
const NEUTRAL="#829197";
const PERSONAL="#baffdc";
const LEGACY_CITY:City={id:"wonju",name:"원주",center:CENTER,alliance_id:"aster"};
const CITY_SHORT:Record<string,string>={wonju:"원주",chuncheon:"춘천",gangneung:"강릉"};
const CITY_MARKER_MIN_ZOOM=6.3;
const CONTINENTS:Array<{name:string;at:Coord}>=[{name:"N. AMERICA",at:[-107,49]},{name:"S. AMERICA",at:[-61,-17]},{name:"EUROPE",at:[20,54]},{name:"AFRICA",at:[20,13]},{name:"ASIA",at:[96,50]},{name:"OCEANIA",at:[134,-25]}];
const OWNER_COLORS:Record<string,string>={aster:"#50dbc5",novaris:"#e7b768",vesper:"#a995ed"};
const LAND="/data/land.geojson",ROADS="/data/roads.geojson";
const ICONS:Record<string,string>={
 globe:"M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20ZM2 12h20M12 2c3 3 4.5 6.3 4.5 10S15 19 12 22c-3-3-4.5-6.3-4.5-10S9 5 12 2Z",
 city:"M4 21V8h6V3h5v7h5v11M2 21h20M7 11v2m0 3v2m5-12v2m0 3v2m5 0v2",
 locate:"M12 2v4m0 12v4M2 12h4m12 0h4M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10Z",
 plus:"M12 5v14M5 12h14",minus:"M5 12h14",hex:"M12 2 21 7v10l-9 5-9-5V7Z",
 layers:"m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5m-20 5 10 5 10-5"
};
function Icon({name}:{name:string}){return <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[name]||ICONS.hex}/></svg>}
const isCoord=(v:any):v is Coord=>Array.isArray(v)&&v.length>=2&&Number.isFinite(v[0])&&Number.isFinite(v[1]);
const safe=(v:any):Collection=>v?.type==="FeatureCollection"&&Array.isArray(v.features)?{type:"FeatureCollection",features:v.features,metadata:v.metadata}:EMPTY;
const idOf=(f:any)=>String(f?.properties?.id??f?.id??"");
function vertices(geometry:any):Coord[]{
 const out:Coord[]=[];
 function visit(v:any){if(isCoord(v)){out.push([v[0],v[1]]);return}if(Array.isArray(v))v.forEach(visit)}
 visit(geometry?.coordinates);return out;
}
function centerOf(f:any):Coord{
 if(isCoord(f?.properties?.center))return [f.properties.center[0],f.properties.center[1]];
 const vs=vertices(f?.geometry);return vs.length?[vs.reduce((a,v)=>a+v[0],0)/vs.length,vs.reduce((a,v)=>a+v[1],0)/vs.length]:CENTER;
}
function renderTerritories(geojson:any,regions:Region[],factions:Faction[],cities:City[],selected:string|null,capital:string|null,ownPlayerId?:string|null,ownFactionId?:string|null):Collection{
 const rmap=new Map(regions.map(r=>[r.id,r])), colors=new Map(factions.map(f=>[f.id,f.color])), cityMap=new Map(cities.map(c=>[c.id,c]));
 return{type:"FeatureCollection",features:safe(geojson).features.filter(f=>idOf(f)&&["Polygon","MultiPolygon"].includes(f.geometry?.type)).map(f=>{
  const id=idOf(f),s=rmap.get(id),cityId=s?.city_id??f.properties?.city_id??"",city=cityMap.get(cityId),v4=!!cityId||s?.owner_id!==undefined;
  const owner=v4?(s?.owner_id??null):(s?s.faction_id:(f.properties?.spawn_faction??null));
  const alliance=v4?(s?.alliance_id??s?.faction_id??city?.alliance_id??null):owner;
  const allianceColor=alliance?(colors.get(alliance)||OWNER_COLORS[alliance]||"#70bad0"):NEUTRAL;
  const personal=!!owner&&(v4?(ownPlayerId!=null&&owner===ownPlayerId):(ownFactionId!=null&&owner===ownFactionId));
  return{...f,id,properties:{...f.properties,id,city_id:cityId,owner:owner||"",owner_alias:s?.owner_alias??"",alliance_id:alliance||"",owned:!!owner,personal,color:owner?allianceColor:NEUTRAL,city_color:allianceColor,level:s?.level??0,capital:capital===id,selected:selected===id,claimable:f.properties?.claimable!==false,protected:!!s?.protected_until&&Date.parse(s.protected_until)>Date.now()}};
 })};
}
function ownedFeatures(data:Collection,capital:string|null,faction?:string|null,player?:string|null):any[]{
 if(player!=null)return data.features.filter(x=>x.properties.owner===player);
 if(data.features.some(x=>x.properties.city_id))return data.features.filter(x=>x.properties.personal);
 if(faction)return data.features.filter(x=>x.properties.owner===faction);
 const f=data.features.find(x=>idOf(x)===capital);
 return f?.properties.owner?data.features.filter(x=>x.properties.owner===f.properties.owner):f?[f]:[];
}
function cityShapes(data:Collection,cities:City[],factions:Faction[]):{edges:Collection;centers:Collection;cluster:Collection}{
 const colors=new Map(factions.map(f=>[f.id,f.color]));
 const edges:any[]=[],centers:any[]=[];
 for(const city of cities){
  // Only unmatched H3 polygon edges. This is a playable cluster outline, not a real municipal boundary.
  const segments=new Map<string,{line:Coord[];count:number}>();
  const key=(p:Coord)=>p.map(v=>v.toFixed(8)).join(",");
  for(const f of data.features.filter(f=>f.properties.city_id===city.id)){
   const polys=f.geometry?.type==="Polygon"?[f.geometry.coordinates]:f.geometry?.type==="MultiPolygon"?f.geometry.coordinates:[];
   for(const poly of polys)for(const ring of poly)for(let i=0;i+1<ring.length;i++){
    const a=ring[i],b=ring[i+1];if(!isCoord(a)||!isCoord(b))continue;const pair=[key(a),key(b)].sort().join("|");
    const prev=segments.get(pair);if(prev)prev.count++;else segments.set(pair,{line:[a,b],count:1});
   }
  }
  const color=colors.get(city.alliance_id)||OWNER_COLORS[city.alliance_id]||"#5ab9c4",props={id:city.id,name:city.name,alliance_id:city.alliance_id,color};
  const lines=[...segments.values()].filter(x=>x.count===1).map(x=>x.line);
  if(lines.length)edges.push({type:"Feature",properties:props,geometry:{type:"MultiLineString",coordinates:lines}});
  centers.push({type:"Feature",properties:props,geometry:{type:"Point",coordinates:city.center}});
 }
 const mean:Coord=cities.length?[cities.reduce((n,c)=>n+c.center[0],0)/cities.length,cities.reduce((n,c)=>n+c.center[1],0)/cities.length]:CENTER;
 return{edges:{type:"FeatureCollection",features:edges},centers:{type:"FeatureCollection",features:centers},cluster:{type:"FeatureCollection",features:cities.length?[{type:"Feature",properties:{count:cities.length},geometry:{type:"Point",coordinates:mean}}]:[]}};
}
const expansionZoom=(n:number)=>n<=1?16:n<=3?15.65:n<=7?15.35:n<=19?14.8:n<=37?14.35:13.85;
const stage=(z:number)=>z>=15?"PERSONAL HEX":z>=11.5?"CITY DISTRICT":z>=7?"CITY ATLAS":z>=3.5?"REGION":"WORLD";
function style():StyleSpecification{
 return{version:8,sources:{
  land:{type:"geojson",data:LAND},
  countries:{type:"geojson",data:EMPTY as any},
  water:{type:"geojson",data:"/data/water.geojson"},
  buildings:{type:"geojson",data:"/data/buildings.geojson"},
  roads:{type:"geojson",data:EMPTY as any},
  territories:{type:"geojson",data:EMPTY as any},
  "city-edges":{type:"geojson",data:EMPTY as any},
  "city-centers":{type:"geojson",data:EMPTY as any},
  "city-cluster":{type:"geojson",data:EMPTY as any}
 },layers:[
  {id:"sea",type:"background",paint:{"background-color":"#081924"}},
  {id:"land",type:"fill",source:"land",paint:{"fill-color":"#1a3038","fill-antialias":true}},
  {id:"coastline",type:"line",source:"land",paint:{"line-color":"#47646e","line-width":["interpolate",["linear"],["zoom"],1,.65,10,1.2],"line-opacity":.85}},
  {id:"countries",type:"line",source:"countries",maxzoom:7.5,paint:{"line-color":"#8a9ea0","line-opacity":.36,"line-width":["interpolate",["linear"],["zoom"],0,.35,5,.9]}},
  {id:"local-water",type:"fill",source:"water",minzoom:11,paint:{"fill-color":"#0b2639","fill-opacity":.96}},
  {id:"local-buildings",type:"fill",source:"buildings",minzoom:14,paint:{"fill-color":"#34494e","fill-outline-color":"#415960","fill-opacity":.76}},
  {id:"roads-shadow",type:"line",source:"roads",minzoom:12.5,layout:{"line-cap":"round","line-join":"round"},paint:{"line-color":"#0c1d28","line-width":["interpolate",["linear"],["zoom"],12.5,1,17,6]}},
  {id:"roads",type:"line",source:"roads",minzoom:12.5,layout:{"line-cap":"round","line-join":"round"},paint:{"line-color":["match",["get","highway"],["motorway","trunk","primary","secondary"],"#7d8f97",["tertiary","residential","unclassified"],"#536c78","#3d5966"],"line-opacity":.9,"line-width":["interpolate",["linear"],["zoom"],12.5,.65,16,1.8,19,4.5]}},
  {id:"territory-fill",type:"fill",source:"territories",minzoom:10.5,paint:{"fill-color":["get","color"],"fill-opacity":["case",["==",["get","selected"],true],.53,["==",["get","personal"],true],.64,["==",["get","owned"],true],.36,["==",["get","claimable"],false],.04,.08]}},
  {id:"territory-border",type:"line",source:"territories",minzoom:10.5,layout:{"line-join":"round","line-cap":"round"},paint:{"line-color":["case",["==",["get","personal"],true],PERSONAL,["get","color"]],"line-opacity":["case",["==",["get","personal"],true],1,["==",["get","owned"],true],.83,.42],"line-width":["interpolate",["linear"],["zoom"],10.5,.45,14,1,17,1.6]}},
  {id:"city-group-outline",type:"line",source:"city-edges",minzoom:9.2,layout:{"line-cap":"round","line-join":"round"},paint:{"line-color":["get","color"],"line-opacity":.72,"line-width":["interpolate",["linear"],["zoom"],9.2,.65,13,2.2,17,1.8]}},
  {id:"personal-outline",type:"line",source:"territories",minzoom:10.5,filter:["==",["get","personal"],true],paint:{"line-color":PERSONAL,"line-opacity":.97,"line-width":1.8}},
  {id:"protected-border",type:"line",source:"territories",minzoom:10.5,filter:["==",["get","protected"],true],paint:{"line-color":"#f9d38a","line-width":1.2,"line-dasharray":[2,2]}},
  {id:"highlight-glow",type:"line",source:"territories",minzoom:10.5,filter:["==",["get","selected"],true],paint:{"line-color":"#e3fff4","line-opacity":.2,"line-width":6}},
  {id:"highlight-border",type:"line",source:"territories",minzoom:10.5,filter:["==",["get","selected"],true],paint:{"line-color":"#d4ffeb","line-width":2.6}},
  {id:"city-halo",type:"circle",source:"city-centers",minzoom:CITY_MARKER_MIN_ZOOM,maxzoom:11.5,paint:{"circle-color":["get","color"],"circle-opacity":.20,"circle-radius":15}},
  {id:"city-center",type:"circle",source:"city-centers",minzoom:CITY_MARKER_MIN_ZOOM,maxzoom:11.5,paint:{"circle-color":["get","color"],"circle-stroke-color":"#e8fff9","circle-stroke-width":1.25,"circle-radius":5.5}},
  {id:"city-cluster-halo",type:"circle",source:"city-cluster",maxzoom:CITY_MARKER_MIN_ZOOM,paint:{"circle-color":"#58dbc2","circle-opacity":.15,"circle-radius":13}},
  {id:"city-cluster-center",type:"circle",source:"city-cluster",maxzoom:CITY_MARKER_MIN_ZOOM,paint:{"circle-color":"#5de1c7","circle-stroke-color":"#e8fff9","circle-stroke-width":1.5,"circle-radius":5.5}}
 ]};
}
function capitalNode(){
 const el=document.createElement("div");el.className="cw-capital-marker";el.title="내 시작 영토 | Home hex";
 el.innerHTML='<span><svg viewBox="0 0 24 24" width="17" height="17" fill="currentColor" aria-hidden="true"><path d="M6 2v20h2v-7h12l-4-5 4-6H8V2Z"/></svg></span>';return el;
}
function cityNode(city:City,color:string,allianceName:string){
 const el=document.createElement("button");el.type="button";el.className="cw-city-marker";el.dataset.cityId=city.id;
 el.title=(CITY_SHORT[city.id]||city.name)+" 도시 보기";el.setAttribute("aria-label",el.title);
 el.style.setProperty("--city-accent",color);
 const label=document.createElement("span");label.className="cw-city-marker-name";label.textContent=CITY_SHORT[city.id]||city.name;
 const info=document.createElement("small");info.className="cw-city-marker-alliance";info.textContent=allianceName;
 el.append(label,info);return el;
}
function clusterNode(count:number){
 const el=document.createElement("button");el.type="button";el.className="cw-district-marker";el.textContent=count+" CITIES · KOREA";el.title="시범 도시 전체 보기";el.setAttribute("aria-label",el.title);return el;
}

export default function WorldMap({geojson,regions,factions,selectedId,capitalId,onSelect,follow,ownFactionId,ownPlayerId,cities,ownCityId,onCitySelect}:MapProps){
 const container=useRef<HTMLDivElement>(null), map=useRef<maplibregl.Map|null>(null), loaded=useRef(false);
 const capitalMarker=useRef<maplibregl.Marker|null>(null),clusterMarker=useRef<maplibregl.Marker|null>(null);
 const cityMarkers=useRef<maplibregl.Marker[]>([]);
 const nameMarkers=useRef<maplibregl.Marker[]>([]),continentMarkers=useRef<maplibregl.Marker[]>([]),namesRef=useRef<Collection>(EMPTY);
 const [ready,setReady]=useState(false),[fallback,setFallback]=useState(false),[zoom,setZoom]=useState(16),[center,setCenter]=useState<Coord>(CENTER);
 const [land,setLand]=useState<Collection>(EMPTY),[roads,setRoads]=useState<Collection>(EMPTY),[water,setWater]=useState<Collection>(EMPTY),[buildings,setBuildings]=useState<Collection>(EMPTY),[roadStatus,setRoadStatus]=useState("loading");
 const [roadNames,setRoadNames]=useState<Collection>(EMPTY),[countries,setCountries]=useState<Collection>(EMPTY);
 const [paused,setPaused]=useState(false),pauseRef=useRef(false),[grid,setGrid]=useState(true);
 const cityList=useMemo(()=>{
  if(cities?.length)return cities.filter(c=>isCoord(c.center));
  const groups=new Map<string,Coord[]>();
  for(const f of safe(geojson).features){if(typeof f.properties?.city_id!=="string"||!isCoord(f.properties?.center))continue;const id=f.properties.city_id;const found=groups.get(id)||[];found.push(f.properties.center);groups.set(id,found)}
  const derived=[...groups.entries()].map(([id,points])=>({id,name:CITY_SHORT[id]||id,center:[points.reduce((a,p)=>a+p[0],0)/points.length,points.reduce((a,p)=>a+p[1],0)/points.length] as Coord,alliance_id:""}));
  return derived.length?derived:[LEGACY_CITY];
 },[cities,geojson]);
 const territory=useMemo(()=>renderTerritories(geojson,regions,factions,cityList,selectedId,capitalId,ownPlayerId,ownFactionId),[geojson,regions,factions,cityList,selectedId,capitalId,ownPlayerId,ownFactionId]);
 const cityOverlay=useMemo(()=>cityShapes(safe(geojson),cityList,factions),[geojson,cityList,factions]);
 const owned=useMemo(()=>ownedFeatures(territory,capitalId,ownFactionId,ownPlayerId),[territory,capitalId,ownFactionId,ownPlayerId]);
 const capital=useMemo(()=>territory.features.find(f=>idOf(f)===capitalId),[territory,capitalId]);
 const capitalCenter=useMemo(()=>capital?centerOf(capital):cityList.find(c=>c.id===ownCityId)?.center??cityList[0]?.center??CENTER,[capital,cityList,ownCityId]);
 const flagVisible=!!capital&&(ownPlayerId!=null?capital.properties.owner===ownPlayerId:!!capital.properties.personal||(!ownFactionId&&!!capital.properties.owned));
 const refs=useRef({territory,owned,capitalCenter,onSelect,capitalId,flagVisible,cityList,cityOverlay,onCitySelect,factions,ownCityId});refs.current={territory,owned,capitalCenter,onSelect,capitalId,flagVisible,cityList,cityOverlay,onCitySelect,factions,ownCityId};
 namesRef.current=roadNames;
 const previous=useRef({capital:null as string|null,count:0,follow:false});
 const drag=useRef<{x:number;y:number;center:Coord}|null>(null),moved=useRef(false);
 const pause=()=>{pauseRef.current=true;setPaused(true)};
 const resume=()=>{pauseRef.current=false;setPaused(false)};
 function fit(animate=true){
  const {owned:cells,capitalCenter:at}=refs.current,target=expansionZoom(cells.length||1),points=cells.flatMap(f=>vertices(f.geometry));
  if(map.current&&loaded.current){
   if(cells.length<=1||!points.length)map.current.easeTo({center:cells.length===1?centerOf(cells[0]):at,zoom:target,bearing:0,pitch:0,duration:animate?600:0});
   else {const bounds=new maplibregl.LngLatBounds();points.forEach(p=>bounds.extend(p));map.current.fitBounds(bounds,{padding:{top:65,left:45,bottom:70,right:45},maxZoom:target,duration:animate?700:0});}
  }else{const c=cells.length===1?centerOf(cells[0]):cells.length?[(Math.min(...points.map(v=>v[0]))+Math.max(...points.map(v=>v[0])))/2,(Math.min(...points.map(v=>v[1]))+Math.max(...points.map(v=>v[1])))/2] as Coord:at;setCenter(c);setZoom(target)}
 }
 function updateRoadLabels(){
  nameMarkers.current.forEach(marker=>marker.remove());nameMarkers.current=[];const m=map.current;if(!m||!loaded.current||m.getZoom()<15.1)return;
  const {clientWidth:w,clientHeight:h}=m.getCanvas();const shown:Array<{x:number;y:number}>=[], used=new Set<string>();
  const ordered=[...namesRef.current.features].sort((a,b)=>vertices(b.geometry).length-vertices(a.geometry).length);
  for(const f of ordered){const label=f.properties?.name,vs=vertices(f.geometry);if(typeof label!=="string"||!label||used.has(label)||!vs.length)continue;
   const anchor=vs[Math.floor(vs.length/2)],point=m.project(anchor);if(point.x<75||point.x>w-110||point.y<100||point.y>h-88||shown.some(q=>Math.hypot(q.x-point.x,q.y-point.y)<90))continue;
   const el=document.createElement("span");el.className="cw-road-label";el.textContent=label;const marker=new maplibregl.Marker({element:el,anchor:"center"}).setLngLat(anchor).addTo(m);
   nameMarkers.current.push(marker);shown.push(point);used.add(label);if(shown.length>=7)break;
  }
 }
 function cityFocus(cityId:string){
  const city=refs.current.cityList.find(c=>c.id===cityId);if(!city)return;
  pause();refs.current.onCitySelect?.(cityId);
  const cells=refs.current.territory.features.filter(f=>f.properties.city_id===cityId),points=cells.flatMap(f=>vertices(f.geometry));
  if(map.current&&loaded.current){
   if(points.length){const bounds=new maplibregl.LngLatBounds();points.forEach(p=>bounds.extend(p));map.current.fitBounds(bounds,{padding:{top:60,left:38,bottom:68,right:45},maxZoom:14.1,duration:650})}
   else map.current.easeTo({center:city.center,zoom:13.8,duration:650});
  }else{setCenter(city.center);setZoom(13.8)}
 }
 function showCities(){
  const all=refs.current.cityList;if(!all.length)return;pause();
  if(map.current&&loaded.current){const bounds=new maplibregl.LngLatBounds();all.forEach(c=>bounds.extend(c.center));map.current.fitBounds(bounds,{padding:{top:85,left:35,bottom:90,right:42},maxZoom:10.2,duration:660})}
  else{setCenter([all.reduce((a,c)=>a+c.center[0],0)/all.length,all.reduce((a,c)=>a+c.center[1],0)/all.length]);setZoom(8.2)}
 }
 function markerVisibility(z:number){
  cityMarkers.current.forEach(marker=>{marker.getElement().style.display=z>=CITY_MARKER_MIN_ZOOM&&z<11.5?"flex":"none"});
  if(clusterMarker.current)clusterMarker.current.getElement().style.display=z<CITY_MARKER_MIN_ZOOM?"flex":"none";
 }
 function updateCityMarkers(){
  const m=map.current;if(!m||!loaded.current)return;
  cityMarkers.current.forEach(x=>x.remove());cityMarkers.current=[];clusterMarker.current?.remove();clusterMarker.current=null;
  const {cityList:all,factions:alliances,cityOverlay:overlay}=refs.current;
  for(const city of all){
   const alliance=alliances.find(f=>f.id===city.alliance_id),node=cityNode(city,alliance?.color||OWNER_COLORS[city.alliance_id]||"#5ab9c4",alliance?.name??"가상 도시");
   node.addEventListener("click",()=>cityFocus(city.id));
   cityMarkers.current.push(new maplibregl.Marker({element:node,anchor:"top",offset:[0,10]}).setLngLat(city.center).addTo(m))
  }
  if(all.length){const node=clusterNode(all.length);node.addEventListener("click",showCities);clusterMarker.current=new maplibregl.Marker({element:node,anchor:"top",offset:[0,11]}).setLngLat(overlay.cluster.features[0].geometry.coordinates).addTo(m)}
  markerVisibility(m.getZoom())
 }
 function showCapital(){resume();fit()}
 function showWorld(){pause();if(map.current&&loaded.current)map.current.fitBounds([[-179,-78],[179,81]],{padding:{top:48,bottom:56,left:30,right:40},maxZoom:1.25,duration:700});else{setCenter([0,5]);setZoom(.5)}}
 function changeZoom(d:number){pause();if(map.current&&loaded.current)map.current.easeTo({zoom:Math.max(-1.5,Math.min(19,map.current.getZoom()+d)),duration:220});else setZoom(z=>Math.max(-1.5,Math.min(19,z+d)))}
 useEffect(()=>{
  let live=true;
  Promise.all([fetch(LAND).then(r=>r.ok?r.json():EMPTY).catch(()=>EMPTY),fetch(ROADS).then(r=>r.ok?r.json():EMPTY).catch(()=>EMPTY),fetch("/data/water.geojson").then(r=>r.ok?r.json():EMPTY).catch(()=>EMPTY),fetch("/data/buildings.geojson").then(r=>r.ok?r.json():EMPTY).catch(()=>EMPTY),fetch("/data/roads_names.geojson").then(r=>r.ok?r.json():EMPTY).catch(()=>EMPTY),fetch("/data/countries.geojson").then(r=>r.ok?r.json():EMPTY).catch(()=>EMPTY)]).then(([l,r,w,b,n,c])=>{
   if(!live)return;setLand(safe(l));setWater(safe(w));setBuildings(safe(b));setRoadNames(safe(n));setCountries(safe(c));const real=safe(r);setRoads(real);setRoadStatus(real.features.length?"real":"unavailable");
  });
  return()=>{live=false}
 },[]);
 useEffect(()=>{
  if(!container.current)return;
  let m:maplibregl.Map;
  try{m=new maplibregl.Map({container:container.current,style:style(),center:CENTER,zoom:16,minZoom:-1.5,maxZoom:19,pitch:0,bearing:0,attributionControl:false,renderWorldCopies:false,dragRotate:false,pitchWithRotate:false,maxPitch:0,fadeDuration:0})}
  catch(error){console.warn("WebGL unavailable; using offline local geographic fallback.",error);setFallback(true);return}
  map.current=m;
  const canvas=m.getCanvas();canvas.setAttribute("aria-label","실제 세계지도 위 가상 육각형 영토. 방향키로 이동하고 확대/축소할 수 있습니다.");
  function sync(){const p=m.getCenter(),z=m.getZoom();setCenter([p.lng,p.lat]);setZoom(z);continentMarkers.current.forEach(marker=>{marker.getElement().style.display=z<3.5?"block":"none"});markerVisibility(z);if(capitalMarker.current)capitalMarker.current.getElement().style.display=z>=10.5&&refs.current.flagVisible?"flex":"none"}
  m.on("move",sync);m.on("moveend",updateRoadLabels);m.on("dragstart",pause);m.on("zoomstart",e=>{if((e as any).originalEvent)pause()});
  m.on("load",()=>{
   loaded.current=true;setReady(true);(m.getSource("territories") as GeoJSONSource).setData(refs.current.territory as any);
   m.on("click","territory-fill",e=>{const hit=e.features?.[0];const id=String(hit?.properties?.id??hit?.id??"");if(id&&hit?.properties?.claimable!==false)refs.current.onSelect(id)});
   m.on("mouseenter","territory-fill",()=>{m.getCanvas().style.cursor="pointer"});
   m.on("mouseleave","territory-fill",()=>{m.getCanvas().style.cursor=""});
   m.on("click","city-center",e=>{const id=e.features?.[0]?.properties?.id;if(typeof id==="string")cityFocus(id)});
   m.on("click","city-cluster-center",showCities);
   updateCityMarkers();
   capitalMarker.current=new maplibregl.Marker({element:capitalNode(),anchor:"center"}).setLngLat(refs.current.capitalCenter).addTo(m);
   continentMarkers.current=CONTINENTS.map(c=>{const el=document.createElement("span");el.className="cw-continent-label";el.textContent=c.name;return new maplibregl.Marker({element:el,anchor:"center"}).setLngLat(c.at).addTo(m)});
   fit(false);sync();updateRoadLabels();
  });
  m.on("error",e=>{console.warn("Map error",e.error?.message);if(!loaded.current&&e.error?.message?.toLowerCase().includes("webgl")){loaded.current=false;setFallback(true)}});
  canvas.addEventListener("webglcontextlost",()=>{loaded.current=false;setFallback(true)});
  const observer=typeof ResizeObserver!=="undefined"?new ResizeObserver(()=>m.resize()):null;observer?.observe(container.current);
  return()=>{observer?.disconnect();loaded.current=false;nameMarkers.current.forEach(marker=>marker.remove());nameMarkers.current=[];continentMarkers.current.forEach(marker=>marker.remove());continentMarkers.current=[];capitalMarker.current?.remove();clusterMarker.current?.remove();cityMarkers.current.forEach(x=>x.remove());cityMarkers.current=[];capitalMarker.current=null;clusterMarker.current=null;m.remove();map.current=null};
 },[]);
 useEffect(()=>{if(ready&&loaded.current&&map.current){(map.current.getSource("territories") as GeoJSONSource)?.setData(territory as any);capitalMarker.current?.setLngLat(capitalCenter);if(capitalMarker.current)capitalMarker.current.getElement().style.display=map.current.getZoom()>=10.5&&flagVisible?"flex":"none"}},[territory,capitalCenter,flagVisible,ready]);
 useEffect(()=>{if(ready&&loaded.current&&map.current){(map.current.getSource("city-edges") as GeoJSONSource)?.setData(cityOverlay.edges as any);(map.current.getSource("city-centers") as GeoJSONSource)?.setData(cityOverlay.centers as any);(map.current.getSource("city-cluster") as GeoJSONSource)?.setData(cityOverlay.cluster as any)}},[cityOverlay,ready]);
 const markerKey=cityList.map(c=>[c.id,c.name,c.center.join(","),c.alliance_id,factions.find(f=>f.id===c.alliance_id)?.color,factions.find(f=>f.id===c.alliance_id)?.name].join(":")).join("|");
 useEffect(()=>{if(ready&&loaded.current)updateCityMarkers()},[markerKey,ready]);
 useEffect(()=>{if(ready&&loaded.current&&map.current)(map.current.getSource("roads") as GeoJSONSource)?.setData(roads as any)},[roads,ready]);
 useEffect(()=>{if(ready&&loaded.current)updateRoadLabels()},[roadNames,ready]);
 useEffect(()=>{if(ready&&loaded.current&&map.current)(map.current.getSource("countries") as GeoJSONSource)?.setData(countries as any)},[countries,ready]);
 useEffect(()=>{if(ready&&loaded.current&&map.current)["territory-fill","territory-border","personal-outline","protected-border","highlight-glow","highlight-border"].forEach(l=>map.current?.setLayoutProperty(l,"visibility",grid?"visible":"none"))},[grid,ready]);
 useEffect(()=>{
  const p=previous.current; const changed=capitalId!==p.capital,expanded=owned.length>p.count,resumed=follow&&!p.follow;
  previous.current={capital:capitalId,count:owned.length,follow};
  if(changed||resumed){resume();if(capitalId)fit()}
  else if(expanded&&follow&&!pauseRef.current)fit()
 },[capitalId,owned.length,follow,ready]);
 // Accurate local map fallback for browser contexts where WebGL cannot render.
 const W=900,H=540,scale=(z:number)=>512*Math.pow(2,z)/(2*Math.PI);
 const mercator=(lat:number)=>Math.log(Math.tan(Math.PI/4+Math.max(-85,Math.min(85,lat))*Math.PI/360));
 function project(p:Coord):Coord{
  let dx=p[0]-center[0];if(zoom>2.5)dx=((dx+540)%360)-180;
  const s=scale(zoom);return[W/2+dx*Math.PI/180*s,H/2-(mercator(p[1])-mercator(center[1]))*s];
 }
 const line=(points:any[])=>points.filter(isCoord).map((p,i)=>(i?"L":"M")+project(p).map(v=>Math.round(v*10)/10).join(" ")).join(" ");
 const polygon=(g:any)=>g?.type==="Polygon"?g.coordinates.map((r:any[])=>line(r)+" Z").join(" "):g?.type==="MultiPolygon"?g.coordinates.flatMap((p:any[])=>p.map(r=>line(r)+" Z")).join(" "):"";
 const fallbackLand=useMemo(()=>fallback?land.features.map(f=>polygon(f.geometry)):[],[fallback,land,center,zoom]);
 const selected=territory.features.find(f=>idOf(f)===selectedId);
 const metersPerPixel=40075016.686*Math.cos(center[1]*Math.PI/180)/(512*Math.pow(2,zoom));
 const niceScale=Math.pow(10,Math.floor(Math.log10(metersPerPixel*65)));
 const scaleValue=[1,2,5,10].map(x=>x*niceScale).filter(x=>x<=metersPerPixel*92).pop()||niceScale;
 const scaleLabel=scaleValue>=1000?(scaleValue/1000)+" km":scaleValue+" m";
 const exactArea=owned.every(f=>Number.isFinite(f.properties?.cell_area_km2));
 const displayArea=owned.reduce((sum,f)=>sum+(Number.isFinite(f.properties?.cell_area_km2)?Number(f.properties.cell_area_km2):.015),0);
 const nearest=cityList.map(c=>({c,d:Math.hypot(c.center[0]-center[0],c.center[1]-center[1])})).sort((a,b)=>a.d-b.d)[0];
 const visibleCity=zoom>=11.5&&nearest&&nearest.d<.08?nearest.c:null;
 const inWonjuExtract=zoom>=11.5&&center[0]>=127.93&&center[0]<=127.959&&center[1]>=37.339&&center[1]<=37.364;
 const coverageText=zoom<11.5?"세계 지리 개요":roadStatus==="loading"?"지도 레이어 확인":inWonjuExtract&&roadStatus==="real"?"실제 원주 도로·수계·건물 일부":"실제 지리 · 상세 도로 미포함";
 const selectedLabel=selected?.properties?.name||(selectedId?"HEX "+selectedId.slice(-5).toUpperCase():null);
 return <section className="cw-map-frame" aria-label="세계 지도">
  <div ref={container} className="cw-map-canvas" style={fallback?{display:"none"}:undefined}/>
  {fallback&&<svg className="cw-map-fallback" viewBox="0 0 900 540" preserveAspectRatio={zoom<3.5?"xMidYMid meet":"xMidYMid slice"} aria-label="실제 지리 데이터 지도 (경량 모드)" onPointerDown={e=>{drag.current={x:e.clientX,y:e.clientY,center};moved.current=false}} onPointerMove={e=>{
   const a=drag.current;if(!a)return;const dx=e.clientX-a.x,dy=e.clientY-a.y;
   if(Math.abs(dx)+Math.abs(dy)>6){moved.current=true;pause();const s=scale(zoom);setCenter([((a.center[0]-dx/s*180/Math.PI+540)%360)-180,Math.max(-80,Math.min(80,a.center[1]+dy/s*180/Math.PI*Math.cos(a.center[1]*Math.PI/180)))])}
  }} onPointerUp={()=>{drag.current=null}} onPointerLeave={()=>{drag.current=null}}>
   <rect width={W} height={H} fill="#081924"/>
   {fallbackLand.map((d,i)=><path key={i} d={d} fill="#1a3038" stroke="#43606a" strokeWidth=".8" strokeLinejoin="round" fillRule="evenodd"/>)}
   {zoom<7.5&&countries.features.map((f,i)=><path key={"country"+i} d={polygon(f.geometry)} fill="none" stroke="#8a9ea0" strokeOpacity=".36" strokeWidth=".55"/>)}
   {zoom<3.5&&CONTINENTS.map(c=><text key={c.name} x={project(c.at)[0]} y={project(c.at)[1]} fontSize="9" letterSpacing=".9" textAnchor="middle" fill="#9bb4ba" opacity=".83">{c.name}</text>)}
   {zoom>=11&&water.features.map((f,i)=><path key={"water"+i} d={polygon(f.geometry)} fill="#0b2639"/>)}
   {zoom>=14&&buildings.features.map((f,i)=><path key={"building"+i} d={polygon(f.geometry)} fill="#34494e" stroke="#415960" strokeWidth=".6" fillOpacity=".76"/>)}
   {zoom>=12.5&&roads.features.map((f,i)=><path key={i} d={f.geometry?.type==="LineString"?line(f.geometry.coordinates):f.geometry?.type==="MultiLineString"?f.geometry.coordinates.map(line).join(" "):""} fill="none" stroke="#627683" strokeWidth="1.4" strokeLinecap="round"/>)}
   {zoom>=9.2&&cityOverlay.edges.features.map(f=><path key={f.properties.id} d={f.geometry.coordinates.map(line).join(" ")} fill="none" stroke={f.properties.color} strokeWidth="2" strokeOpacity=".75"/>)}
   {grid&&zoom>=10.5&&territory.features.map(f=><path key={idOf(f)} d={polygon(f.geometry)} fill={f.properties.color} fillOpacity={f.properties.selected ? .55 : f.properties.personal ? .64 : f.properties.owned ? .36 : .08} stroke={f.properties.selected?"#e5fff1":f.properties.personal?PERSONAL:f.properties.color} strokeOpacity={f.properties.owned||f.properties.selected?1:.6} strokeWidth={f.properties.selected?2.5:f.properties.personal?1.8:1.1} style={{cursor:"pointer"}} role="button" tabIndex={0} aria-label={f.properties.name||idOf(f)} onClick={()=>{if(!moved.current&&f.properties.claimable!==false)refs.current.onSelect(idOf(f))}} onKeyDown={e=>{if((e.key==="Enter"||e.key===" ")&&f.properties.claimable!==false)refs.current.onSelect(idOf(f))}}/>)}
   {zoom<CITY_MARKER_MIN_ZOOM&&cityOverlay.cluster.features[0]&&<g transform={"translate("+project(cityOverlay.cluster.features[0].geometry.coordinates).join(" ")+")"} style={{cursor:"pointer"}} role="button" tabIndex={0} aria-label="시범 도시 전체 보기" onClick={showCities} onKeyDown={e=>{if(e.key==="Enter"||e.key===" ")showCities()}}><circle r="12" fill="#50dbc5" opacity=".2"/><circle r="5" fill="#50dbc5" stroke="#dcfff3" strokeWidth="1.5"/><text x="0" y="24" textAnchor="middle" fill="#e9fff5" fontSize="11">{cityList.length} CITIES · KOREA</text></g>}
   {zoom>=CITY_MARKER_MIN_ZOOM&&zoom<11.5&&cityList.map(city=><g key={city.id} transform={"translate("+project(city.center).join(" ")+")"} style={{cursor:"pointer"}} role="button" tabIndex={0} aria-label={(CITY_SHORT[city.id]||city.name)+" 도시 보기"} onClick={()=>cityFocus(city.id)} onKeyDown={e=>{if(e.key==="Enter"||e.key===" ")cityFocus(city.id)}}><circle r="12" fill={factions.find(f=>f.id===city.alliance_id)?.color||OWNER_COLORS[city.alliance_id]||"#70bad0"} opacity=".22"/><circle r="5" fill={factions.find(f=>f.id===city.alliance_id)?.color||OWNER_COLORS[city.alliance_id]||"#70bad0"} stroke="#dcfff3" strokeWidth="1.5"/><text x="0" y="23" textAnchor="middle" fill="#e9fff5" fontSize="11">{CITY_SHORT[city.id]||city.name}</text></g>)}
   {zoom>=10.5&&flagVisible&&<g transform={"translate("+project(capitalCenter).join(" ")+")"} pointerEvents="none"><circle r="8" fill="#112b35" stroke="#a8ffdc" strokeWidth="2"/><path d="M-3 5V-6L5-6 2-2 5 1H-3" stroke="#bcffe5" strokeWidth="1.4" fill="#bcffe5"/></g>}
  </svg>}
  {!ready&&!fallback&&<div className="cw-map-loading"><span/>지도 준비 중</div>}
  <div className="cw-map-shade" aria-hidden="true"/>
  <div className="cw-map-top">
   <div className="cw-map-identity">
    <div className="cw-map-kicker"><span className="cw-map-live-dot"/>WORLD ATLAS <span className="cw-map-kicker-line"/> {stage(zoom)}</div>
    <div className="cw-map-title">도시 연합 지도 <span className="cw-map-stage-badge">LOCAL DEMO</span></div>
    <div className="cw-map-subtitle">{visibleCity?(CITY_SHORT[visibleCity.id]||visibleCity.name)+" 시범 도시권":cityList.length+"개 시범 도시"} · 실제 지리 위 가상 도시 연합</div>
   </div>
   <div className="cw-map-mini-stats"><span><b>{owned.length.toLocaleString("ko-KR")}</b> 내 HEX</span><span><b>{displayArea.toFixed(3)}</b> ㎢ {exactArea?"":"평균 추정"}</span></div>
  </div>
  <div className="cw-map-toolbar" aria-label="지도 도구">
   <button type="button" className="cw-map-tool" onClick={showWorld} title="세계 전체 보기"><Icon name="globe"/><span>세계</span></button>
   <button type="button" className="cw-map-tool" onClick={showCities} title="시범 도시 전체 보기"><Icon name="city"/><span>도시</span></button>
   <button type="button" className="cw-map-tool cw-map-tool-accent" onClick={showCapital} title="내 영토 중심으로 카메라 복귀"><Icon name="locate"/><span>내 영토</span></button>
   <button type="button" className={"cw-map-tool "+(grid?"cw-map-tool-active":"")} aria-pressed={grid} onClick={()=>setGrid(v=>!v)} title="육각형 격자 표시/숨김"><Icon name="layers"/><span>격자</span></button>
   <div className="cw-map-zoom-tools"><button type="button" onClick={()=>changeZoom(1)} aria-label="확대" title="확대"><Icon name="plus"/></button><button type="button" onClick={()=>changeZoom(-1)} aria-label="축소" title="축소"><Icon name="minus"/></button></div>
  </div>
  <div className="cw-map-city-strip" aria-label="시범 도시 이동">
   {cityList.map(city=>{const a=factions.find(f=>f.id===city.alliance_id);return <button key={city.id} type="button" title={(CITY_SHORT[city.id]||city.name)+" 도시로 이동"} className={"cw-map-city-chip "+(visibleCity?.id===city.id?"cw-map-city-chip-current":"")} style={{"--city-accent":a?.color||OWNER_COLORS[city.alliance_id]||"#70bad0"} as CSSProperties} onClick={()=>cityFocus(city.id)}><i/>{CITY_SHORT[city.id]||city.name}{city.id===ownCityId&&<small>내 도시</small>}</button>})}
  </div>
  <div className="cw-map-status">
   <span className="cw-map-mode"><span className={follow&&!paused?"cw-map-green":"cw-map-amber"}/>{follow&&!paused?"자동 확장":"수동 탐색"}</span>
   <span className="cw-map-mode">{(fallback?"경량 지도 · ":"")+coverageText}</span>
   {selectedLabel&&<span className="cw-map-mode cw-map-selected">선택 · {selectedLabel}</span>}
  </div>
  <div className="cw-map-legend"><div className="cw-map-legend-title"><Icon name="hex"/> 연합 색상 / 개인 보유 <span>H3 · R10</span></div><div className="cw-map-legend-items">
   {factions.map(f=><span key={f.id}><i style={{background:f.color||OWNER_COLORS[f.id]||"#70bad0"}}/>{f.name}</span>)}
   <span><i style={{background:NEUTRAL,opacity:.65}}/>중립</span>
   <span><i className="cw-map-personal-key"/>내 보유</span>
  </div></div>
  <div className="cw-map-coordinates"><span>ZOOM {zoom.toFixed(1)}</span><span className="cw-map-scale" style={{width:Math.round(scaleValue/metersPerPixel)}}>{scaleLabel}</span><span>{Math.abs(center[1]).toFixed(3)}° {center[1]>=0?"N":"S"} · {Math.abs(center[0]).toFixed(3)}° {center[0]>=0?"E":"W"}</span></div>
  <div className="cw-map-credit"><a href="https://www.naturalearthdata.com/" target="_blank" rel="noreferrer">Natural Earth</a>{roadStatus==="real"&&<> · <a href="https://openfreemap.org" target="_blank" rel="noreferrer">OpenFreeMap</a> · <a href="https://www.openmaptiles.org/" target="_blank" rel="noreferrer">© OpenMapTiles</a> · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a></>} · 도시 시범 구역은 실제 행정 경계가 아님</div>
 </section>;
}
