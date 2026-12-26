const $=(id)=>document.getElementById(id);
const esc=s=>GEO.esc(s), H=()=>GEO.H();

function statusPill(u){
  if(!u.is_active) return '<span class="pill off">Отключён</span>';
  if(u.must_change_pw) return '<span class="pill wait">Сменить пароль</span>';
  return '<span class="pill ok">Активен</span>';
}

async function loadList(){
  try{const us=await (await fetch("/auth/users",{headers:H()})).json();
    if(!Array.isArray(us)){
      $("seniorList").innerHTML='<div class="muted" style="padding:14px">нет доступа к списку</div>';
      $("geoList").innerHTML="";return;}
    const senior=us.filter(u=>u.role_code==="senior_geologist");
    const geo=us.filter(u=>u.role_code!=="senior_geologist");
    $("seniorCount").textContent=senior.length+" учёт.";
    $("geoCount").textContent=geo.length+" учёт.";

    $("seniorList").innerHTML = senior.length ?
      "<table><thead><tr><th>Учётка</th><th>Статус</th><th>Последний вход</th></tr></thead><tbody>"+
      senior.map(u=>`<tr><td><b style="font-weight:500">@${esc(u.login)}</b></td>
        <td>${statusPill(u)}</td><td class="muted">—</td></tr>`).join("")+"</tbody></table>"
      : '<div class="muted" style="padding:14px">нет старших геологов</div>';

    $("geoList").innerHTML = geo.length ?
      "<table><thead><tr><th>Исполнитель</th><th>Статус учётки</th><th>Последний вход</th></tr></thead><tbody>"+
      geo.map(u=>`<tr><td><b style="font-weight:500">@${esc(u.login)}</b></td>
        <td>${statusPill(u)}</td><td class="muted">—</td></tr>`).join("")+"</tbody></table>"
      : '<div class="muted" style="padding:14px">учётки геологов создаются автоматически при первом входе по QR</div>';
  }catch(e){$("seniorList").innerHTML='<div class="muted" style="padding:14px">ошибка загрузки</div>';}
}

// ---- добавить учётку ----
$("btnAddOpen").onclick=()=>{$("addModal").hidden=false;$("f_login").focus();};
$("btnAddCancel").onclick=()=>{$("addModal").hidden=true;};
$("addModal").onclick=(e)=>{if(e.target.id==="addModal")$("addModal").hidden=true;};
$("btnAdd").onclick=async()=>{
  const login=$("f_login").value.trim(), pw=$("f_pw").value, role=$("f_role").value;
  if(!login){ $("msg").textContent="введите логин"; return; }
  if(pw.length<8){ $("msg").textContent="пароль не короче 8 символов"; return; }
  const r=await fetch("/auth/users",{method:"POST",headers:{"Content-Type":"application/json",...H()},
    body:JSON.stringify({login,password:pw,role_code:role})});
  if(r.ok){ $("f_login").value=""; $("f_pw").value=""; $("addModal").hidden=true;
    $("msg").textContent="учётка создана: @"+login; loadList(); }
  else{ let d; try{d=(await r.json()).detail;}catch(e){d=await r.text();}
    $("msg").textContent="ошибка "+r.status+": "+String(d).slice(0,160); }
};

// ---- смена своего пароля ----
$("btnChangePw").onclick=async()=>{
  const o=$("p_old").value, n=$("p_new").value, n2=$("p_new2").value;
  if(n.length<8){ $("pwMsg").textContent="новый пароль не короче 8 символов"; return; }
  if(n!==n2){ $("pwMsg").textContent="пароли не совпадают"; return; }
  const r=await fetch("/auth/change-password",{method:"POST",
    headers:{"Content-Type":"application/json",...H()},
    body:JSON.stringify({old_password:o,new_password:n})});
  if(r.status===204){ $("p_old").value=$("p_new").value=$("p_new2").value="";
    $("pwMsg").textContent="пароль изменён"; }
  else{ let d; try{d=(await r.json()).detail;}catch(e){d=await r.text();}
    $("pwMsg").textContent="ошибка "+r.status+": "+String(d).slice(0,120); }
};

// ---- сброс пароля (A3) — endpoint не реализован на сервере ----
$("btnReset").onclick=()=>{ $("msg").textContent="Сброс пароля (A3) выдаёт новый временный пароль — действие доступно в полной версии."; };

GEO.mountShell("users").then(loadList);
