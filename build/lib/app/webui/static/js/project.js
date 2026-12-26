let TOKEN=null, map=null; const PID=new URLSearchParams(location.search).get("id");
const EMPTY={type:"FeatureCollection",features:[]};
const $=(id)=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function login(){try{const r=await fetch("/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},
  body:JSON.stringify({login:"glavgeolog",password:"ChangeMe123!"})});
  if(r.ok){TOKEN=(await r.json()).access_token;$("auth").textContent="вход выполнен";}else $("auth").textContent="нет входа";
}catch(e){}}
function H(){return TOKEN?{"Authorization":"Bearer "+TOKEN}:{};}
const MODES={geochemical:"геохимический",geological:"геологический"};
async function loadHeader(){
  const rows=await (await fetch("/projects",{headers:H()})).json();
  const p=rows.find(x=>x.id===PID); if(!p){$("pname").textContent="проект не найден";return;}
  $("pname").textContent=p.name; $("e_name").value=p.name; $("e_site").value=p.site_name;
  $("pmode").textContent=MODES[p.mode]||p.mode;
  $("meta").textContent=`CRS ${p.crs} · создан ${p.created_on} · ${new Date(p.created_at).toLocaleString()}`;
  const cnt={}; (p.entities||[]).forEach(e=>cnt[e.type]=(cnt[e.type]||0)+1);
  $("counts").innerHTML=Object.entries(cnt).map(([k,v])=>`<span class="chip">${k}: ${v}</span>`).join("");
}
$("save").onclick=async()=>{
  const r=await fetch("/projects/"+PID,{method:"PATCH",headers:{"Content-Type":"application/json",...H()},
    body:JSON.stringify({name:$("e_name").value,site_name:$("e_site").value})});
  if(r.ok){ await loadHeader(); $("pname").textContent=$("e_name").value; }
};
// --- карта ---
function initMap(){
  map=new maplibregl.Map({container:"map",center:[60,56],zoom:3,attributionControl:true,
    style:{version:8,sources:{
      osm:{type:"raster",tiles:["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],tileSize:256,attribution:"© OpenStreetMap"},
      contour:{type:"geojson",data:EMPTY}, points:{type:"geojson",data:EMPTY}},
    layers:[{id:"osm",type:"raster",source:"osm"},
      {id:"contour-fill",type:"fill",source:"contour",paint:{"fill-color":"#1b7a43","fill-opacity":0.1}},
      {id:"contour-line",type:"line",source:"contour",paint:{"line-color":"#1b7a43","line-width":2.5,"line-dasharray":[2,1]}},
      {id:"points",type:"circle",source:"points",paint:{"circle-radius":5,
        "circle-color":["match",["get","status"],"sampled","#eab308","not_sampled","#8b5cf6","#d14343"],
        "circle-stroke-width":1.5,"circle-stroke-color":"#fff"}}]}});
  map.addControl(new maplibregl.NavigationControl(),"top-right");
  map.on("load",loadGeo);
  const STLBL={planned:"проектная точка",in_progress:"в работе",sampled:"отобрана",not_sampled:"отбор невозможен"};
  map.on("mouseenter","points",()=>map.getCanvas().style.cursor="pointer");
  map.on("mouseleave","points",()=>map.getCanvas().style.cursor="");
  map.on("click","points",(e)=>{ if(!e.features||!e.features.length)return;
    const p=e.features[0].properties, c=e.features[0].geometry.coordinates.slice();
    new maplibregl.Popup({offset:10}).setLngLat(c)
      .setHTML(`<b>${esc(p.name||"точка")}</b><br><span style="color:#6a756c;font-size:12px">${STLBL[p.status]||p.status}</span>`)
      .addTo(map);
  });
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
// --- ZIP: добавить изменения в проект ---
$("btnZip").onclick=async()=>{
  const f=$("zip").files[0]; if(!f){ $("zipmsg").textContent="выберите .zip"; return; }
  const buf=await f.arrayBuffer();
  const r=await fetch("/api/v1/sync/package.zip",{method:"POST",headers:{"Content-Type":"application/zip",...H()},body:buf});
  const d=await r.json(); $("zipmsg").textContent="→ "+r.status+": "+JSON.stringify(d).slice(0,180);
  if(r.ok){ loadCards(); loadPoints(); loadGeo(); loadHeader(); }
};
// --- точки ---
async function loadPoints(){
  const el=$("points");
  try{const pts=await (await fetch(`/planning/projects/${PID}/planned-points`,{headers:H()})).json();
    $("ptcount").textContent="("+pts.length+")";
    if(!pts.length){el.innerHTML='<div class="muted">точек нет</div>';return;}
    el.innerHTML="<table><tr><th>Профиль</th><th>Пикет</th><th>Имя</th><th></th></tr>"+
      pts.slice(0,300).map(p=>`<tr><td>${p.profile_no}</td><td>${p.picket_no}</td>
        <td><input id="pn_${p.id}" value="${esc(p.name)}" style="min-width:160px"></td>
        <td><button class="btn ghost" style="padding:6px 12px" onclick="savePoint('${p.id}')">✓</button></td></tr>`).join("")+"</table>";
  }catch(e){el.innerHTML='<div class="muted">ошибка</div>';}
}
window.savePoint=async(id)=>{ await fetch("/planning/planned-points/"+id,{method:"PATCH",
  headers:{"Content-Type":"application/json",...H()},body:JSON.stringify({name:$("pn_"+id).value})}); loadPoints(); };
// --- карточки: правка по имеющимся полям ---
async function loadCards(){
  const el=$("cards");
  try{const cs=await (await fetch(`/field-data/projects/${PID}/records`,{headers:H()})).json();
    $("cardcount").textContent="("+cs.length+")";
    if(!cs.length){el.innerHTML='<div class="muted">карточек нет — импортируйте ZIP с полевыми данными</div>';return;}
    el.innerHTML="<table><tr><th>Точка</th><th>Статус</th><th>Поля</th><th></th></tr>"+
      cs.map(c=>{const v=c.values||{};
        const flds=Object.keys(v).map(k=>`<span class="fcell"><label>${esc(k)}</label>
          <input class="cvf" data-card="${c.id}" data-key="${esc(k)}" data-type="${typeof v[k]}" value="${esc(v[k])}"></span>`).join("")||'<span class="muted">нет полей</span>';
        return `<tr><td>${esc(c.point_name||c.planned_point_id.slice(0,8))}</td><td>${c.status}</td>
          <td>${flds}</td><td><button class="btn ghost" style="padding:6px 12px" onclick="saveCard('${c.id}')">✓</button></td></tr>`;
      }).join("")+"</table>";
  }catch(e){el.innerHTML='<div class="muted">ошибка</div>';}
}
window.saveCard=async(id)=>{
  const vals={};
  document.querySelectorAll('.cvf[data-card="'+id+'"]').forEach(el=>{
    vals[el.dataset.key]= el.dataset.type==="number"?Number(el.value):el.value; });
  const r=await fetch("/field-data/records/"+id,{method:"PATCH",headers:{"Content-Type":"application/json",...H()},body:JSON.stringify({values:vals})});
  if(!r.ok){ alert("ошибка "+r.status+": "+await r.text()); } loadCards();
};
login().then(()=>{ loadHeader(); initMap(); loadPoints(); loadCards(); });
