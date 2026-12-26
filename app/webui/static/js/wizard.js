let TOKEN=null;
const W={ name:"Северный участок", prefix:"UCH", contour:null, srcKind:"GPX", srcName:"",
  source:"sat", wifi:true,
  grid:{ps:100,pk:20,az:34,start:"59.93430, 30.33510",pidx:"010",kidx:"001",crs:"ГСК-2011"},
  network:null,
  fields:[
    {id:"litologiya",name:"Литология",type:"list",options:["песок","суглинок","глина"],icon:"▦"},
    {id:"moshchnost",name:"Мощность, м",type:"number",options:[],icon:"#"},
    {id:"kod_proby",name:"Код пробы",type:"text",options:[],icon:"T"},
    {id:"cvet",name:"Цвет пробы",type:"list",options:["светло-серый","бурый"],icon:"≣"},
    {id:"primechanie",name:"Примечание",type:"text",options:[],icon:"🎤"},
  ],
  required:["litologiya","moshchnost","kod_proby"], trackSec:5, dayStart:"07:00", code:"" };
let step=1, maxStep=1; const LAST=9;
const MODE=(new URLSearchParams(location.search).get("type")||"geochemical");
const $=(id)=>document.getElementById(id);
const esc=(s)=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const uuid=()=>crypto.randomUUID();
const SECTIONS=["Название и участок","Контур участка","Подложки","Параметры сети",
  "Предпросмотр сети","Форма документирования","Критерий «отобрана»","Настройки проекта","Код руководителя"];
const NEXTLBL={4:"Построить сеть",5:"Подтвердить сеть",9:"✓ Сохранить проект"};
const PREVLBL={5:"Изменить"};

async function login(){
  try{const r=await fetch("/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({login:"glavgeolog",password:"ChangeMe123!"})});
    if(r.ok){TOKEN=(await r.json()).access_token; $("auth").textContent="вход выполнен";}
    else $("auth").textContent="нет входа";
  }catch(e){$("auth").textContent="нет входа";}
}
function render(){
  maxStep=Math.max(maxStep,step);
  $("count").textContent=step+" / 9";
  $("seclabel").textContent=SECTIONS[step-1];
  $("seg").innerHTML=SECTIONS.map((_,i)=>`<i class="${i<step?'on':''}"></i>`).join("");
  $("rail").innerHTML=SECTIONS.map((s,i)=>{const n=i+1;
    const cls=n===step?"active":(n<step?"done":(n<=maxStep?"":"lock"));
    return `<div class="ri ${cls}" data-go="${n}"><span class="n">${n<step?'✓':n}</span><b>${esc(s)}</b></div>`;}).join("");
  $("rail").querySelectorAll("[data-go]").forEach(e=>e.onclick=()=>{const n=+e.dataset.go; if(n<=maxStep){saveStep(); step=n; render();}});
  $("prev").style.display=step>1?"block":"none";
  $("prev").textContent=PREVLBL[step]||"Назад";
  $("next").textContent=NEXTLBL[step]||"Далее";
  $("body").innerHTML=PANELS[step]();
  if(step===5) drawPreview(); if(step===2) drawContour("cmap");
  bindPanel();
}
const PANELS={
 1:()=>`<div class="card">
    <label class="lbl">Название проекта</label><input id="f_name" value="${esc(W.name)}">
    <label class="lbl">Код участка</label><input id="f_prefix" value="${esc(W.prefix)}">
    <div class="hint">Станет префиксом имён точек (B6).</div></div>
  <div class="tint"><div class="cap">Так будут называться точки</div>
    <div class="code" id="codePrev">${esc(W.prefix)}-010-056</div><div class="sub">участок · профиль · пикет</div></div>`,
 2:()=>`<div class="card"><div class="upload">
      <div class="ic" style="width:46px;height:46px;font-size:20px">↥</div>
      <div class="ttl">Выберите файл контура</div>
      <div class="hint">GPX — приоритетно · KML · KMZ (B2–B4)</div>
      <button class="btn-green btn-sm" id="pick">📁 Выбрать файл</button>
      <input type="file" id="cf" accept=".gpx,.kml,.kmz" hidden></div></div>
    <div class="card"><canvas id="cmap"></canvas><div id="cchip">${W.contour?contourChip():'<span class="hint">контур не загружен</span>'}</div></div>`,
 3:()=>`<div class="card"><label class="lbl">Источник карты</label>
    ${radio("sat","🛰","Спутник","ESRI World Imagery")}
    ${radio("topo","🗺","Топокарта","OpenTopoMap")}
    ${radio("file","📄","Свой файл","MBTiles / GeoTIFF с телефона")}</div>
  <div class="card"><div style="display:flex;justify-content:space-between;align-items:center">
      <b style="font-size:14px">Загрузка в кэш</b><span class="chip">Масштабы 10–17</span></div>
    <div style="display:flex;justify-content:space-between;font-size:13px"><span>148 из 240 МБ</span><b>62%</b></div>
    <div class="bar"><i style="width:62%"></i></div>
    <div class="hint">Докачается сама, если связь пропадёт (B5).</div></div>
  <div class="card"><div class="lrow"><div class="ic">📶</div><div class="t"><b>Только по Wi-Fi</b></div>
    <div class="switch ${W.wifi?'on':''}" id="wifi"><i></i></div></div></div>`,
 4:()=>`<div class="card">
    <div class="grid2"><div><label class="lbl">Шаг профилей, м</label><input id="g_ps" type="number" value="${W.grid.ps}"></div>
      <div><label class="lbl">Шаг пикетов, м</label><input id="g_pk" type="number" value="${W.grid.pk}"></div></div>
    <label class="lbl">Азимут профилей, °</label><input id="g_az" type="number" value="${W.grid.az}">
    <div class="hint">0–360°, от севера по часовой</div>
    <label class="lbl">Начальная точка</label><input id="g_start" value="${esc(W.grid.start)}">
    <div class="hint">Внутри контура — выбрать на карте</div>
    <div class="grid2"><div><label class="lbl">Нач. профиль</label><input id="g_pidx" value="${esc(W.grid.pidx)}"></div>
      <div><label class="lbl">Нач. пикет</label><input id="g_kidx" value="${esc(W.grid.kidx)}"></div></div>
    <label class="lbl">Система координат</label>
    <select id="g_crs"><option ${W.grid.crs=='ГСК-2011'?'selected':''}>ГСК-2011</option>
      <option ${W.grid.crs=='WGS 84 / UTM'?'selected':''}>WGS 84 / UTM</option></select>
    <div class="hint">или WGS 84 / UTM</div></div>`,
 5:()=>`<div class="card"><canvas id="pmap"></canvas>
    <div class="chip" style="align-self:flex-start">Старт · ${esc(W.prefix)}-010-001</div></div>
  <div class="stats"><div class="stat"><b id="s_prof">0</b><div>профилей</div></div>
    <div class="stat"><b id="s_pts">0</b><div>точек</div></div>
    <div class="stat"><b id="s_area">—</b><div>км²</div></div></div>
  <div class="hint">Имена: ${esc(W.prefix)}-010-001 … ${esc(W.prefix)}-026-0xx</div>`,
 6:()=>`<div class="card" id="fcard">${W.fields.map((f,i)=>fieldRow(f,i)).join("")}</div>
    <div class="addbtn" id="addF">+ Добавить пункт</div>
    <div class="hint">Тип: число, текст или список с вариантами. Порядок — перетаскиванием (B11).</div>`,
 7:()=>`<div class="hint">Точка станет жёлтой, когда заполнены все отмеченные пункты. Очистили поле — снова красная (B12, E8).</div>
  <div class="card">${W.fields.map(f=>`<label class="lrow"><div class="ic">${f.icon||'•'}</div>
    <div class="t"><b>${esc(f.name)}</b></div>
    <input type="checkbox" data-req="${f.id}" ${W.required.includes(f.id)?"checked":""}></label>`).join("")}</div>
  <div class="card"><label class="lbl">Как это выглядит на карте</label><div class="legend">
    <div class="li"><span class="mk" style="background:var(--red)"></span> не заполнено
      <span style="color:var(--muted)">›</span> <span class="mk" style="background:var(--yellow)"></span> критерий выполнен</div>
    <div class="li"><span class="mk" style="background:var(--purple)"></span> отбор невозможен (E9)</div></div></div>`,
 8:()=>`<div class="card">
    <div class="lrow"><div class="ic">〰</div><div class="t"><b>Интервал записи трека, с</b>
      <div>не ближе 3 м (B14)</div></div><input id="s_track" type="number" value="${W.trackSec}" style="width:72px"></div>
    <div class="lrow"><div class="ic">🌅</div><div class="t"><b>Начало рабочего дня</b>
      <div>новый день в поясе проекта — для подтверждения исполнителей</div></div>
      <input id="s_dayStart" type="time" value="${esc(W.dayStart)}" style="width:96px"></div>
    <div class="lrow"><div class="ic">🎤</div><div class="t"><b>Голосовой ввод офлайн</b><div>Русская модель · 46 МБ</div></div>
      <div class="switch on"><i></i></div></div></div>`,
 9:()=>`<div class="hint">Без кода в поле нельзя менять контур, сеть, форму и настройки (B13).</div>
  <div class="pin" id="pin"></div>
  <div class="hint">Введите 4-значный код с клавиатуры (⌫ — удалить).</div>
  <div id="createMsg"></div>`
};
function radio(v,ic,t,s){return `<div class="radio ${W.source===v?'on':''}" data-src="${v}"><div class="ic">${ic}</div>
  <div class="t"><b>${t}</b><div>${s}</div></div><div class="dot"></div></div>`;}
function fieldRow(f,i){return `<div class="lrow"><div class="ic">${f.icon||'•'}</div>
  <div class="t"><input class="nm" data-i="${i}" value="${esc(f.name)}">
    <div>${f.type==='list'?('Список · '+(f.options||[]).join(', ')):(f.type==='number'?'Число':'Текст')}</div></div>
  <select data-ty="${i}"><option ${f.type=='text'?'selected':''}>text</option>
    <option ${f.type=='number'?'selected':''}>number</option><option ${f.type=='list'?'selected':''}>list</option></select>
  <button class="del" data-del="${i}">×</button></div>`;}
function contourChip(){return `<div class="chip">✓ ${esc(W.srcName)} · 1 полигон · ${(turf.area(W.contour)/1e6).toFixed(1)} км²</div>`;}

function bindPanel(){
  if(step===1){ $("f_prefix").oninput=e=>$("codePrev").textContent=(e.target.value||"UCH").toUpperCase()+"-010-056"; }
  if(step===2){ const cf=$("cf"); $("pick").onclick=()=>cf.click(); cf.onchange=e=>{if(e.target.files.length)handleFile(e.target.files[0]);}; }
  if(step===3){
    $("body").querySelectorAll("[data-src]").forEach(e=>e.onclick=()=>{W.source=e.dataset.src; render();});
    const w=$("wifi"); if(w) w.onclick=()=>{W.wifi=!W.wifi; w.classList.toggle("on");};
  }
  if(step===6){
    const c=$("fcard");
    c.querySelectorAll(".nm").forEach(x=>x.oninput=e=>W.fields[+e.target.dataset.i].name=e.target.value);
    c.querySelectorAll("select[data-ty]").forEach(x=>x.onchange=e=>{W.fields[+e.target.dataset.ty].type=e.target.value; render();});
    c.querySelectorAll("[data-del]").forEach(x=>x.onclick=e=>{W.fields.splice(+e.target.dataset.del,1); render();});
    $("addF").onclick=()=>{W.fields.push({id:"f_"+uuid().slice(0,6),name:"Новое поле",type:"text",options:[],icon:"•"}); render();};
  }
  if(step===9){ renderPin(); }
}
function saveStep(){
  if(step===1){W.name=($("f_name")||{}).value?.trim()||W.name; W.prefix=(($("f_prefix")||{}).value?.trim()||W.prefix).toUpperCase();}
  if(step===4){const g=W.grid; g.ps=+$("g_ps").value; g.pk=+$("g_pk").value; g.az=+$("g_az").value;
    g.start=$("g_start").value; g.pidx=$("g_pidx").value; g.kidx=$("g_kidx").value; g.crs=$("g_crs").value;}
  if(step===7){W.required=[...document.querySelectorAll("[data-req]:checked")].map(x=>x.dataset.req);}
  if(step===8){W.trackSec=+$("s_track").value||5; W.dayStart=$("s_dayStart").value||"07:00";}
}
// --- PIN ---
function renderPin(){ $("pin").innerHTML=[0,1,2,3].map(i=>`<div class="box ${i===W.code.length?'cur':''}">${i<W.code.length?'●':''}</div>`).join(""); }
function pinKey(k){ if(k==="del") W.code=W.code.slice(0,-1); else if(W.code.length<4) W.code+=k; renderPin(); }
// --- контур ---
async function handleFile(file){
  const n=file.name.toLowerCase();
  try{let xml="";
    if(n.endsWith(".kmz")){const z=await JSZip.loadAsync(file);const e=Object.values(z.files).find(f=>f.name.toLowerCase().endsWith(".kml"));
      if(!e)throw new Error("В KMZ нет .kml"); xml=await e.async("text"); W.srcKind="KMZ";}
    else if(n.endsWith(".kml")){xml=await file.text(); W.srcKind="KML";}
    else if(n.endsWith(".gpx")){xml=await file.text(); W.srcKind="GPX";}
    else throw new Error("Формат: GPX, KML, KMZ");
    W.contour=n.endsWith(".gpx")?parseGpx(xml):parseKml(xml); W.srcName=file.name;
    $("cchip").innerHTML=contourChip(); drawContour("cmap");
  }catch(e){ $("cchip").innerHTML=`<span class="hint" style="color:var(--red)">${esc(e.message)}</span>`; }
}
function parseGpx(x){const d=new DOMParser().parseFromString(x,"application/xml");
  if(d.querySelector("parsererror"))throw new Error("Битый GPX");
  const p=[...d.querySelectorAll("trkpt,rtept")]; if(p.length<3)throw new Error("Мало точек");
  return closeRing(p.map(e=>[+e.getAttribute("lon"),+e.getAttribute("lat")]));}
function parseKml(x){const d=new DOMParser().parseFromString(x,"application/xml");
  if(d.querySelector("parsererror"))throw new Error("Битый KML");
  const o=d.querySelector("Polygon outerBoundaryIs LinearRing coordinates, LinearRing coordinates");
  if(!o)throw new Error("Нет <Polygon>");
  return closeRing(o.textContent.trim().split(/\s+/).map(s=>{const[a,b]=s.split(",").map(Number);return[a,b];}).filter(c=>!isNaN(c[0])));}
function closeRing(c){if(c.length<3)throw new Error("Контур < 3 вершин");
  const f=c[0],l=c[c.length-1]; if(f[0]!==l[0]||f[1]!==l[1])c.push([...f]);
  return {type:"Feature",geometry:{type:"Polygon",coordinates:[c]},properties:{}};}
function proj(ring,cv){const xs=ring.map(p=>p[0]),ys=ring.map(p=>p[1]);
  const minx=Math.min(...xs),maxx=Math.max(...xs),miny=Math.min(...ys),maxy=Math.max(...ys),pad=16;
  const latK=Math.cos((miny+maxy)/2*Math.PI/180)||1;      // долгота сжата по широте
  const gw=(maxx-minx)*latK||1, gh=(maxy-miny)||1;
  const s=Math.min((cv.width-2*pad)/gw,(cv.height-2*pad)/gh); // единый масштаб → без растяжения
  const ox=(cv.width-gw*s)/2, oy=(cv.height-gh*s)/2;         // центрируем полигон
  const sx=x=>ox+(x-minx)*latK*s;
  const sy=y=>cv.height-oy-(y-miny)*s;
  return {sx,sy};}
function drawContour(id){const cv=$(id); if(!cv)return; cv.width=cv.clientWidth||600; cv.height=cv.clientHeight||220;
  const ctx=cv.getContext("2d"); ctx.clearRect(0,0,cv.width,cv.height);
  if(!W.contour)return; const ring=W.contour.geometry.coordinates[0],{sx,sy}=proj(ring,cv);
  ctx.beginPath(); ring.forEach((p,i)=>{const x=sx(p[0]),y=sy(p[1]); i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
  ctx.closePath(); ctx.fillStyle="rgba(27,122,67,.12)"; ctx.fill();
  ctx.setLineDash([6,4]); ctx.strokeStyle="#2b3b2f"; ctx.lineWidth=2; ctx.stroke();}
// --- сеть (turf) ---
function genNetwork(){
  const c=W.contour,g=W.grid; const center=turf.center(c),bbox=turf.bbox(c);
  const diag=turf.distance([bbox[0],bbox[1]],[bbox[2],bbox[3]],{units:"kilometers"})*1.4;
  const psKm=g.ps/1000,pkKm=g.pk/1000,perp=(g.az+90)%360;
  const nP=Math.ceil(diag/psKm),nK=Math.ceil(diag/pkKm),feats=[]; let pNo=parseInt(g.pidx)||1;
  for(let i=-Math.floor(nP/2);i<=Math.floor(nP/2);i++){
    const off=i*psKm, origin=off===0?center:turf.destination(center,Math.abs(off),off>0?perp:(perp+180)%360);
    let kNo=parseInt(g.kidx)||1, has=false;
    for(let j=-Math.floor(nK/2);j<=Math.floor(nK/2);j++){
      const al=j*pkKm, pt=al===0?origin:turf.destination(origin,Math.abs(al),al>0?g.az:(g.az+180)%360);
      if(turf.booleanPointInPolygon(pt,c)){ has=true;
        feats.push({type:"Feature",geometry:pt.geometry,properties:{profileNo:pNo,picketNo:kNo,
          name:`${W.prefix}-${String(pNo).padStart(3,"0")}-${String(kNo).padStart(3,"0")}`}}); kNo++; }
    }
    if(has) pNo++;
  }
  W.network={type:"FeatureCollection",features:feats};
}
function drawPreview(){const cv=$("pmap"); if(!cv)return; cv.width=cv.clientWidth||600; cv.height=cv.clientHeight||360;
  const ctx=cv.getContext("2d"); ctx.clearRect(0,0,cv.width,cv.height);
  if(W.contour){const ring=W.contour.geometry.coordinates[0],{sx,sy}=proj(ring,cv);
    ctx.beginPath(); ring.forEach((p,i)=>{const x=sx(p[0]),y=sy(p[1]); i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
    ctx.closePath(); ctx.setLineDash([6,4]); ctx.strokeStyle="#2b3b2f"; ctx.lineWidth=2; ctx.stroke(); ctx.setLineDash([]);
    const rr=proj(ring,cv); ctx.fillStyle="#d14343";
    for(const f of (W.network?.features||[])){const[x,y]=f.geometry.coordinates;ctx.beginPath();ctx.arc(rr.sx(x),rr.sy(y),2.6,0,7);ctx.fill();}}
  if(W.network){$("s_pts").textContent=W.network.features.length;
    $("s_prof").textContent=new Set(W.network.features.map(f=>f.properties.profileNo)).size;
    $("s_area").textContent=(turf.area(W.contour)/1e6).toFixed(1);}
}
// --- публикация ---
function utmZone(lon){return Math.floor((lon+180)/6)+1;}
async function createProject(){
  if(!TOKEN){ $("createMsg").innerHTML='<div class="hint" style="color:var(--red)">Нет входа — обновите страницу</div>'; return; }
  if(W.code.length<4){ $("createMsg").innerHTML='<div class="hint" style="color:var(--red)">Введите 4-значный код</div>'; return; }
  if(!W.contour){ $("createMsg").innerHTML='<div class="hint" style="color:var(--red)">Не загружен контур (шаг 2)</div>'; return; }
  if(!W.network){ $("createMsg").innerHTML='<div class="hint" style="color:var(--red)">Не построена сеть (шаги 4–5)</div>'; return; }
  const cid=uuid(),gid=uuid(),fid=uuid(),pid=uuid();
  const prof={}; W.network.features.forEach(f=>{if(!prof[f.properties.profileNo])prof[f.properties.profileNo]=uuid();});
  let sc=W.grid.start.split(/[, ]+/).map(Number).filter(n=>!isNaN(n));
  const start=sc.length>=2?[sc[1],sc[0]]:turf.center(W.contour).geometry.coordinates;
  const utm=W.grid.crs==="WGS 84 / UTM";
  // crs=WGS84_UTM требует непустой utm_zone (DB CHECK utm_zone_required): берём долготу
  // из точки старта, а если она не распарсилась — из центра контура; зона всегда 1..60.
  let zoneLon=start&&start[0];
  if(!Number.isFinite(zoneLon)) zoneLon=turf.center(W.contour).geometry.coordinates[0];
  const utmZoneVal=utm?Math.min(60,Math.max(1,utmZone(zoneLon))):null;
  const body={
    project:{id:pid,name:W.name,mode:MODE,site_name:W.prefix,timezone:"Asia/Krasnoyarsk",
      crs:utm?"WGS84_UTM":"GSK2011",utm_zone:utmZoneVal,track_interval_s:W.trackSec,
      work_day_start:W.dayStart,edit_code:W.code},
    form_definitions:[{id:fid,scope:"sampling_point",version_no:1,
      fields:W.fields.map(f=>({id:f.id,name:f.name,type:f.type,options:f.options||[],required:W.required.includes(f.id)})),
      sampled_rule:{required:W.required}}],
    contours:[{id:cid,geom:{type:"MultiPolygon",coordinates:[W.contour.geometry.coordinates]},source:W.srcKind,source_file:W.srcName||"contour"}],
    grids:[{id:gid,contour_id:cid,profile_step_m:W.grid.ps,picket_step_m:W.grid.pk,azimuth_deg:W.grid.az,
      start_point:{type:"Point",coordinates:start},algorithm_version:"v1"}],
    profiles:Object.entries(prof).map(([no,id])=>({id,grid_id:gid,upload_id:null,profile_no:+no,name:"ПР-"+no})),
    planned_points:W.network.features.map(f=>({id:uuid(),profile_id:prof[f.properties.profileNo],
      name:f.properties.name,profile_no:f.properties.profileNo,picket_no:f.properties.picketNo,origin:"grid",geom:f.geometry}))
  };
  $("next").disabled=true; $("createMsg").innerHTML='<div class="hint">Публикация…</div>';
  try{const r=await fetch("/projects",{method:"POST",headers:{"Content-Type":"application/json","Authorization":"Bearer "+TOKEN},body:JSON.stringify(body)});
    // Ошибочный ответ может быть не-JSON (500 отдаёт текст "Internal Server Error") —
    // читаем тело как текст и парсим осторожно, иначе r.json() кидает «Unexpected token».
    let txt="",d=null; try{txt=await r.text(); d=txt?JSON.parse(txt):null;}catch(_){}
    if(r.ok) $("createMsg").innerHTML=`<div class="card" style="background:var(--tint)">Проект создан: ${String(d&&d.project_id||"").slice(0,8)}… · точек: ${body.planned_points.length}, профилей: ${body.profiles.length}. <a href="/ui">→ к проектам</a></div>`;
    else{ const info=d?(d.detail!==undefined?JSON.stringify(d.detail):JSON.stringify(d)):(txt||r.statusText);
      $("createMsg").innerHTML=`<div class="hint" style="color:var(--red)">Ошибка ${r.status}: ${esc(info)}</div>`; }
  }catch(e){ $("createMsg").innerHTML=`<div class="hint" style="color:var(--red)">${esc(e.message)}</div>`; }
  $("next").disabled=false;
}
$("next").onclick=async()=>{
  saveStep();
  if(step===4){ if(!W.contour){alert("Сначала загрузите контур (шаг 2)");return;} genNetwork(); }
  if(step===9){ await createProject(); return; }
  if(step<LAST){ step++; render(); }
};
$("prev").onclick=()=>{ if(step>1){ saveStep(); step--; render(); } };
$("x").onclick=()=>location.href="/ui";
$("modeLbl").textContent=(MODE==="geological"?"Геологический маршрут":"Геохимический маршрут");
window.addEventListener("resize",()=>{ if(step===2)drawContour("cmap"); if(step===5)drawPreview(); });
window.addEventListener("keydown",(e)=>{ if(step!==9)return;
  if(e.key==="Backspace"){ e.preventDefault(); pinKey("del"); }
  else if(/^[0-9]$/.test(e.key)){ e.preventDefault(); pinKey(e.key); } });
login().then(render);
