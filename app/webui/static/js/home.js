let TYPE="geochemical";
// Экспорт требует X-Device-Id (manifest.device_id). Десктоп-браузер устройством не
// сопряжён — синтезируем валидный UUID на сессию: build_export_package лишь кладёт его
// в manifest, в device_project ничего не пишет.
const DEVICE_ID=(crypto.randomUUID?crypto.randomUUID():"aaaa1111-0000-4000-8000-0000000000d0");
const $=(id)=>document.getElementById(id);
const esc=s=>GEO.esc(s), H=()=>GEO.H();

const MODE_LABEL={geochemical:"Геохимический маршрут",geological:"Геологический маршрут"};
const MODE_SHORT={geochemical:"геохим.",geological:"геол."};
const CRS_LABEL={WGS84_DEG:"WGS 84",WGS84_UTM:"WGS 84 · UTM",GSK2011:"ГСК-2011"};
const fmtDate=s=>{try{const d=new Date(s);return d.toLocaleDateString("ru-RU",{day:"2-digit",month:"2-digit",year:"numeric"});}catch(e){return"";}};

async function loadProjects(){
  const el=$("projects");
  try{const rows=await (await fetch("/projects",{headers:H()})).json();
    if(!Array.isArray(rows)||!rows.length){
      el.innerHTML='<div class="muted">проектов нет — создайте новый</div>';return;}
    el.innerHTML=rows.map(p=>{
      const ents=p.entities||[];
      const pts=ents.filter(e=>e.type==="planned_point").length;
      const trk=ents.filter(e=>e.type==="track").length;
      const sub=`${MODE_LABEL[p.mode]||p.mode} · ${CRS_LABEL[p.crs]||p.crs}`;
      return `<div class="card pcard" data-id="${p.id}">
        <div class="row" style="justify-content:space-between;flex-wrap:nowrap">
          <b style="font-size:16px">${esc(p.name)}</b>
          <span class="row" style="gap:6px;flex-wrap:nowrap">
            <span class="badge">${MODE_SHORT[p.mode]||esc(p.mode)}</span>
            <button class="kebab" data-act="menu" title="Действия" aria-label="Действия">⋮</button></span>
        </div>
        <div class="muted">${esc(sub)}</div>
        <div class="counts"><span><span class="dot proj"></span>${pts}</span>
          ${trk?`<span class="muted" style="font-weight:500">· ${trk} трек${trk%10===1&&trk%100!==11?"":"ов"}</span>`:""}</div>
        <div class="muted" style="font-size:12px;margin-top:2px">
          Обновлён ${fmtDate(p.created_at)} · ${p.created_on==="phone"?"с телефона":"десктоп"}</div>
        <div class="menu" hidden><button class="menu-item" data-act="zip">Скачать ZIP-архив</button></div>
      </div>`;}).join("");
    wireCards();
  }catch(e){el.innerHTML='<div class="muted">ошибка загрузки</div>';}
}
function closeMenus(){document.querySelectorAll("#projects .menu").forEach(m=>m.hidden=true);}
function wireCards(){
  document.querySelectorAll("#projects .pcard").forEach(card=>{
    const id=card.dataset.id, menu=card.querySelector(".menu");
    card.addEventListener("click",(e)=>{
      const act=e.target.closest("[data-act]")?.dataset.act;
      if(act==="menu"){ const open=menu.hidden; closeMenus(); menu.hidden=!open; return; }
      if(act==="zip"){ closeMenus(); downloadZip(id); return; }
      location.href="/ui/project?id="+id;  // клик по плашке вне меню — открыть проект
    });
  });
}
document.addEventListener("click",(e)=>{ if(!e.target.closest(".pcard")) closeMenus(); });
async function downloadZip(id){
  try{
    const r=await fetch("/api/v1/sync/package.zip?project_id="+encodeURIComponent(id),
      {headers:{...H(),"X-Device-Id":DEVICE_ID}});
    if(!r.ok){ $("msg").textContent="не удалось скачать ZIP ("+r.status+")"; return; }
    const url=URL.createObjectURL(await r.blob());
    const a=document.createElement("a");
    a.href=url; a.download="project-"+id.slice(0,8)+".zip";
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    $("msg").textContent="ZIP-архив проекта скачан";
  }catch(e){ $("msg").textContent="ошибка скачивания: "+e.message; }
}
$("typeSeg").querySelectorAll("[data-t]").forEach(b=>b.onclick=()=>{
  TYPE=b.dataset.t; $("typeSeg").querySelectorAll("button").forEach(x=>x.classList.toggle("on",x===b));});
$("btnCreate").onclick=()=>location.href="/ui/wizard?type="+TYPE;
$("btnRefresh").onclick=loadProjects;
$("btnEmployees").onclick=()=>location.href="/ui/employees";
$("btnUsers").onclick=()=>location.href="/ui/users";
$("btnDemo").onclick=async()=>{
  try{const b=await (await fetch("/ui/sample-project.json")).json();
    const r=await fetch("/projects",{method:"POST",headers:{"Content-Type":"application/json",...H()},body:JSON.stringify(b)});
    $("msg").textContent = r.ok?"Демо-проект создан — откройте его и загрузите пример ZIP":"Демо-проект уже есть ("+r.status+")"; loadProjects();
  }catch(e){ $("msg").textContent=e.message; }
};
GEO.mountShell("projects").then(loadProjects);
