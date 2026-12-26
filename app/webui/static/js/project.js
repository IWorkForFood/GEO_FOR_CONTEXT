let map=null; const PID=new URLSearchParams(location.search).get("id");
const EMPTY={type:"FeatureCollection",features:[]};
const $=(id)=>document.getElementById(id);
const esc=s=>GEO.esc(s), H=()=>GEO.H();
const MODES={geochemical:"геохимический",geological:"геологический"};
const CRS_LABEL={WGS84_DEG:"WGS 84",WGS84_UTM:"WGS 84 · UTM",GSK2011:"ГСК-2011"};
const STLBL={planned:"проектная",in_progress:"в работе",sampled:"отобрана",not_sampled:"отбор невозможен"};
const initials=n=>{const p=String(n||"").trim().split(/\s+/);return((p[0]||"")[0]||"")+((p[1]||"")[0]||"");};

async function loadHeader(){
  const rows=await (await fetch("/projects",{headers:H()})).json();
  // выпадающий список проектов в топбаре
  $("pselect").innerHTML=rows.map(p=>`<option value="${p.id}"${p.id===PID?" selected":""}>${esc(p.name)}</option>`).join("");
  const p=rows.find(x=>x.id===PID);
  if(!p){ $("pselect").innerHTML='<option>проект не найден</option>'; return; }
  $("e_name").value=p.name; $("e_site").value=p.site_name;
  $("pmode").textContent=MODES[p.mode]||p.mode;
  $("ptitlechip").textContent=`${MODES[p.mode]||p.mode} · ${CRS_LABEL[p.crs]||p.crs}`;
  $("meta").textContent=`создан ${p.created_on==="phone"?"с телефона":"на десктопе"} · ${new Date(p.created_at).toLocaleString("ru-RU")}`;
  const cnt={}; (p.entities||[]).forEach(e=>cnt[e.type]=(cnt[e.type]||0)+1);
  $("counts").innerHTML=Object.entries(cnt).map(([k,v])=>`<span class="chip">${k}: ${v}</span>`).join("");
}
$("pselect").onchange=(e)=>{ if(e.target.value&&e.target.value!==PID) location.href="/ui/project?id="+e.target.value; };
$("btnExports").onclick=()=>location.href="/ui/exports?id="+PID;
$("save").onclick=async()=>{
  const r=await fetch("/projects/"+PID,{method:"PATCH",headers:{"Content-Type":"application/json",...H()},
    body:JSON.stringify({name:$("e_name").value,site_name:$("e_site").value})});
  if(r.ok){ await loadHeader(); }
};

// --- карта ---
function initMap(){
  map=new maplibregl.Map({container:"map",center:[60,56],zoom:3,attributionControl:true,
    style:{version:8,sources:{
      osm:{type:"raster",tiles:["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],tileSize:256,attribution:"© OpenStreetMap"},
      contour:{type:"geojson",data:EMPTY}, points:{type:"geojson",data:EMPTY}},
    layers:[{id:"osm",type:"raster",source:"osm"},
      {id:"contour-fill",type:"fill",source:"contour",paint:{"fill-color":"#1e6b4e","fill-opacity":0.1}},
      {id:"contour-line",type:"line",source:"contour",paint:{"line-color":"#1e6b4e","line-width":2.5,"line-dasharray":[2,1]}},
      {id:"points",type:"circle",source:"points",paint:{"circle-radius":5,
        "circle-color":["match",["get","status"],"sampled","#f5c518","not_sampled","#8b4fd0","#e5484d"],
        "circle-stroke-width":1.5,"circle-stroke-color":"#fff"}}]}});
  map.addControl(new maplibregl.NavigationControl(),"top-right");
  map.on("load",loadGeo);
  map.on("mouseenter","points",()=>map.getCanvas().style.cursor="pointer");
  map.on("mouseleave","points",()=>map.getCanvas().style.cursor="");
  map.on("click","points",(e)=>{ if(e.features&&e.features.length) selectPoint(e.features[0]); });
}
// выбранная точка → правая панель
function selectPoint(f){
  const p=f.properties||{}, c=(f.geometry&&f.geometry.coordinates)||[0,0];
  $("sp_empty").hidden=true; $("sp_body").hidden=false;
  $("sp_name").value=p.name||"точка";
  $("sp_coords").textContent=c[0].toFixed(5)+", "+c[1].toFixed(5);
  $("sp_statustxt").textContent=STLBL[p.status]||p.status||"—";
  const dot=$("sp_dot"); dot.className="dot "+(p.status==="sampled"?"samp":p.status==="not_sampled"?"imp":"proj");
  const pill=$("sp_status"); pill.hidden=false;
  pill.className="pill "+(p.status==="sampled"?"wait":p.status==="not_sampled"?"off":"ok");
  pill.textContent=STLBL[p.status]||p.status||"";
}
function bbox(fc){let a=[Infinity,Infinity,-Infinity,-Infinity];
  const w=g=>{ if(typeof g[0]==="number"){a[0]=Math.min(a[0],g[0]);a[1]=Math.min(a[1],g[1]);a[2]=Math.max(a[2],g[0]);a[3]=Math.max(a[3],g[1]);} else g.forEach(w); };
  fc.features.forEach(f=>f.geometry&&w(f.geometry.coordinates)); return isFinite(a[0])?a:null;}
async function loadGeo(){
  try{const fc=await (await fetch(`/planning/projects/${PID}/geojson`,{headers:H()})).json();
    map.getSource("contour").setData({type:"FeatureCollection",features:fc.features.filter(f=>f.properties.kind==="contour")});
    map.getSource("points").setData({type:"FeatureCollection",features:fc.features.filter(f=>f.properties.kind==="point")});
    const b=bbox(fc); if(b) map.fitBounds([[b[0],b[1]],[b[2],b[3]]],{padding:40,duration:0});
  }catch(e){}
}
// фильтры-чипы: Контур / Фактические точки — реально переключают слои
$("filters").querySelectorAll(".fchip").forEach(ch=>ch.onclick=()=>{
  ch.classList.toggle("on"); const on=ch.classList.contains("on"); const L=ch.dataset.layer;
  if(!map)return;
  const vis=v=>on?"visible":"none";
  if(L==="contour"){ ["contour-fill","contour-line"].forEach(id=>map.getLayer(id)&&map.setLayoutProperty(id,"visibility",vis())); }
  if(L==="points"){ map.getLayer("points")&&map.setLayoutProperty("points","visibility",vis()); }
  // grid/tracks: слоёв нет в текущей витрине — чип только визуальный
});

// --- ZIP: добавить изменения в проект ---
$("btnZip").onclick=async()=>{
  const f=$("zip").files[0]; if(!f){ $("zipmsg").textContent="выберите .zip"; return; }
  const buf=await f.arrayBuffer();
  const r=await fetch("/api/v1/sync/package.zip",{method:"POST",headers:{"Content-Type":"application/zip",...H()},body:buf});
  const d=await r.json(); $("zipmsg").textContent="→ "+r.status+": "+JSON.stringify(d).slice(0,160);
  if(r.ok){ loadCards(); loadPoints(); loadGeo(); loadHeader(); }
};
// --- точки ---
async function loadPoints(){
  const el=$("points");
  try{const pts=await (await fetch(`/planning/projects/${PID}/planned-points`,{headers:H()})).json();
    $("ptcount").textContent=pts.length;
    if(!pts.length){el.innerHTML='<div class="muted">точек нет</div>';return;}
    el.innerHTML="<table><thead><tr><th>Проф.</th><th>Пикет</th><th>Имя</th><th></th></tr></thead><tbody>"+
      pts.slice(0,300).map(p=>`<tr><td>${p.profile_no}</td><td>${p.picket_no}</td>
        <td><input id="pn_${p.id}" value="${esc(p.name)}" style="min-width:120px;padding:7px 9px"></td>
        <td><button class="btn ghost sm" style="padding:6px 10px" onclick="savePoint('${p.id}')">✓</button></td></tr>`).join("")+"</tbody></table>";
  }catch(e){el.innerHTML='<div class="muted">ошибка</div>';}
}
window.savePoint=async(id)=>{ await fetch("/planning/planned-points/"+id,{method:"PATCH",
  headers:{"Content-Type":"application/json",...H()},body:JSON.stringify({name:$("pn_"+id).value})}); loadPoints(); };
// --- карточки ---
async function loadCards(){
  const el=$("cards");
  try{const cs=await (await fetch(`/field-data/projects/${PID}/records`,{headers:H()})).json();
    $("cardcount").textContent=cs.length;
    if(!cs.length){el.innerHTML='<div class="muted">карточек нет — импортируйте ZIP с полевыми данными</div>';return;}
    el.innerHTML="<table><thead><tr><th>Точка</th><th>Статус</th><th>Поля</th><th></th></tr></thead><tbody>"+
      cs.map(c=>{const v=c.values||{};
        const flds=Object.keys(v).map(k=>`<span class="fcell"><label>${esc(k)}</label>
          <input class="cvf" data-card="${c.id}" data-key="${esc(k)}" data-type="${typeof v[k]}" value="${esc(v[k])}"></span>`).join("")||'<span class="muted">нет полей</span>';
        return `<tr><td>${esc(c.point_name||c.planned_point_id.slice(0,8))}</td><td>${c.status}</td>
          <td>${flds}</td><td><button class="btn ghost sm" style="padding:6px 10px" onclick="saveCard('${c.id}')">✓</button></td></tr>`;
      }).join("")+"</tbody></table>";
  }catch(e){el.innerHTML='<div class="muted">ошибка</div>';}
}
window.saveCard=async(id)=>{
  const vals={};
  document.querySelectorAll('.cvf[data-card="'+id+'"]').forEach(el=>{
    vals[el.dataset.key]= el.dataset.type==="number"?Number(el.value):el.value; });
  const r=await fetch("/field-data/records/"+id,{method:"PATCH",headers:{"Content-Type":"application/json",...H()},body:JSON.stringify({values:vals})});
  if(!r.ok){ alert("ошибка "+r.status+": "+await r.text()); } loadCards();
};
// --- исполнители проекта ---
const EMPST={confirmed:'<span class="pill ok">подтв.</span>',pending:'<span class="pill wait">ожидает</span>'};
async function loadEmployees(){
  const el=$("emps"), sel=$("emp_sel");
  try{
    const [onProject,roster]=await Promise.all([
      (await fetch(`/projects/${PID}/employees`,{headers:H()})).json(),
      (await fetch(`/employees`,{headers:H()})).json(),
    ]);
    $("empcount").textContent=onProject.length;
    el.innerHTML = onProject.length
      ? onProject.map(e=>`<div class="emp-row">
          <span class="emp-ava">${esc(initials(e.full_name).toUpperCase())||"—"}</span>
          <div><b style="font-weight:500">${esc(e.full_name)}</b>
            <div class="hint">${esc(e.position||"—")} · ${EMPST[e.status]||e.status}</div></div>
          <button class="x" title="удаление — в полной версии" onclick="noRemove()">×</button></div>`).join("")
      : '<div class="muted">на проекте пока нет исполнителей</div>';
    const assigned=new Set(onProject.map(e=>e.id));
    const avail=roster.filter(e=>!assigned.has(e.id));
    sel.innerHTML = avail.length
      ? avail.map(e=>`<option value="${e.id}">${esc(e.full_name)}${e.position?" · "+esc(e.position):""}</option>`).join("")
      : '<option value="">— все из реестра уже на проекте —</option>';
    $("btnEmp").disabled = !avail.length;
  }catch(e){el.innerHTML='<div class="muted">ошибка загрузки</div>';}
}
window.noRemove=()=>{ $("empmsg").textContent="Снятие исполнителя с проекта — в полной версии."; };
$("btnEmp").onclick=async()=>{
  const id=$("emp_sel").value; if(!id){ $("empmsg").textContent="выберите исполнителя из реестра"; return; }
  const r=await fetch(`/projects/${PID}/employees`,{method:"POST",
    headers:{"Content-Type":"application/json",...H()},body:JSON.stringify({employee_id:id})});
  if(r.ok){ $("empmsg").textContent="добавлен на проект"; loadEmployees(); }
  else{ $("empmsg").textContent="ошибка "+r.status+": "+(await r.text()).slice(0,160); }
};
GEO.mountShell("projects").then(()=>{ loadHeader(); initMap(); loadPoints(); loadCards(); loadEmployees(); });
