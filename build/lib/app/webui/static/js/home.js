let TOKEN=null, TYPE="geochemical";
const $=(id)=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function login(){try{const r=await fetch("/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},
  body:JSON.stringify({login:"glavgeolog",password:"ChangeMe123!"})});
  if(r.ok){TOKEN=(await r.json()).access_token;$("auth").textContent="вход выполнен";}else $("auth").textContent="нет входа";
}catch(e){$("auth").textContent="нет входа";}}
function H(){return TOKEN?{"Authorization":"Bearer "+TOKEN}:{};}
const MODES={geochemical:"геохим.",geological:"геол."};
async function loadProjects(){
  const el=$("projects");
  try{const rows=await (await fetch("/projects",{headers:H()})).json();
    if(!rows.length){el.innerHTML='<div class="muted">проектов нет — создайте новый</div>';return;}
    el.innerHTML=rows.map(p=>{
      const cnt={}; (p.entities||[]).forEach(e=>cnt[e.type]=(cnt[e.type]||0)+1);
      const chips=Object.entries(cnt).map(([k,v])=>`<span class="chip">${k}: ${v}</span>`).join("");
      return `<div class="card pcard" onclick="location.href='/ui/project?id=${p.id}'">
        <div class="row" style="justify-content:space-between"><b style="font-size:15px">${esc(p.name)}</b>
          <span class="badge">${MODES[p.mode]||p.mode}</span></div>
        <div class="muted" style="margin:3px 0 8px">${esc(p.site_name)} · ${p.id.slice(0,8)}…</div>
        <div>${chips||'<span class="muted">нет сущностей</span>'}</div></div>`;
    }).join("");
  }catch(e){el.innerHTML='<div class="muted">ошибка загрузки</div>';}
}
$("typeSeg").querySelectorAll("[data-t]").forEach(b=>b.onclick=()=>{
  TYPE=b.dataset.t; $("typeSeg").querySelectorAll("button").forEach(x=>x.classList.toggle("on",x===b));});
$("btnCreate").onclick=()=>location.href="/ui/wizard?type="+TYPE;
$("btnRefresh").onclick=loadProjects;
$("btnDemo").onclick=async()=>{
  try{const b=await (await fetch("/ui/sample-project.json")).json();
    const r=await fetch("/projects",{method:"POST",headers:{"Content-Type":"application/json",...H()},body:JSON.stringify(b)});
    $("msg").textContent = r.ok?"Демо-проект создан — откройте его и загрузите пример ZIP":"Демо-проект уже есть ("+r.status+")"; loadProjects();
  }catch(e){ $("msg").textContent=e.message; }
};
login().then(loadProjects);
