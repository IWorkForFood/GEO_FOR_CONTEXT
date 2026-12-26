const $=(id)=>document.getElementById(id);
const esc=s=>GEO.esc(s), H=()=>GEO.H();
let ALL=[];

const PILL={confirmed:'<span class="pill ok">Активен</span>',
            pending:'<span class="pill wait">Ожидает</span>'};

function render(){
  const q=$("q").value.trim().toLowerCase();
  const rows=ALL.filter(e=>!q||(e.full_name+" "+(e.position||"")).toLowerCase().includes(q));
  const pending=ALL.filter(e=>e.status==="pending");

  // панель разбора (C4) — только если есть ожидающие
  const pc=$("pendingCard");
  if(pending.length){
    pc.style.display="";
    $("pendingList").innerHTML=pending.map(e=>`<div class="row" style="justify-content:space-between;border-bottom:1px solid var(--tint-2);padding:12px 2px">
        <div><b>${esc(e.full_name)}</b><div class="hint">С телефона · ожидает подтверждения</div></div>
        ${PILL.pending}</div>`).join("");
  }else pc.style.display="none";

  // основной реестр
  if(!rows.length){$("list").innerHTML='<div class="muted" style="padding:14px">'+(q?"ничего не найдено":"реестр пуст — добавьте первого исполнителя")+'</div>';return;}
  $("list").innerHTML="<table><thead><tr><th>ФИО</th><th>Должность</th><th>Статус</th></tr></thead><tbody>"+
    rows.map(e=>`<tr><td><b style="font-weight:500">${esc(e.full_name)}</b></td>
      <td>${esc(e.position||"—")}</td><td>${PILL[e.status]||esc(e.status)}</td></tr>`).join("")+"</tbody></table>";
}

async function loadList(){
  try{ALL=await (await fetch("/employees",{headers:H()})).json();
    if(!Array.isArray(ALL)){ALL=[];}
    render();
  }catch(e){$("list").innerHTML='<div class="muted" style="padding:14px">ошибка загрузки</div>';}
}

$("q").oninput=render;
$("btnAddOpen").onclick=()=>{$("addModal").hidden=false;$("f_name").focus();};
$("btnAddCancel").onclick=()=>{$("addModal").hidden=true;};
$("addModal").onclick=(e)=>{if(e.target.id==="addModal")$("addModal").hidden=true;};
$("btnAdd").onclick=async()=>{
  const name=$("f_name").value.trim(); if(!name){ $("msg").textContent="введите ФИО"; return; }
  const pos=$("f_pos").value.trim();
  const r=await fetch("/employees",{method:"POST",headers:{"Content-Type":"application/json",...H()},
    body:JSON.stringify({full_name:name,position:pos||null})});
  if(r.ok){ $("f_name").value=""; $("f_pos").value=""; $("addModal").hidden=true;
    $("msg").textContent="исполнитель создан"; loadList(); }
  else{ $("msg").textContent="ошибка "+r.status+": "+(await r.text()).slice(0,160); }
};
GEO.mountShell("employees").then(loadList);
