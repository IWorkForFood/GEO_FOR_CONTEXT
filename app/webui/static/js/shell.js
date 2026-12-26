/* Общий шелл витрины: левый сайдбар (264px) + вход.
   Каждая страница кладёт <aside class="sidebar" id="sidebar"></aside> и зовёт
   GEO.mountShell('<key>'). Пункт «Настройки проекта» намеренно отсутствует.
   Выгрузки / Журнал — заглушки (страницы есть, но без функционала). */
(function(){
  const esc = s => String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));

  // line-иконки (20x20, stroke=currentColor задаётся в CSS)
  const ICON = {
    folder:'<path d="M3 6a2 2 0 0 1 2-2h4l2 2h6a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    people:'<circle cx="8" cy="8" r="3"/><path d="M2 18a6 6 0 0 1 12 0"/><path d="M15 6a3 3 0 0 1 0 6"/><path d="M14 18a6 6 0 0 1 4-5.7"/>',
    shield:'<path d="M10 2l6 3v5c0 4-2.7 6.7-6 8-3.3-1.3-6-4-6-8V5z"/><path d="M7.5 10l1.8 1.8L13 8"/>',
    list:'<path d="M7 5h11M7 10h11M7 15h11"/><circle cx="3.5" cy="5" r="1"/><circle cx="3.5" cy="10" r="1"/><circle cx="3.5" cy="15" r="1"/>',
    inbox:'<path d="M3 13l2.5-8h9L17 13"/><path d="M3 13v3a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-3"/><path d="M3 13h4l1.5 2h3L13 13h4"/>',
    upload:'<path d="M10 14V4"/><path d="M6 8l4-4 4 4"/><path d="M4 16h12"/>',
    clipboard:'<rect x="5" y="4" width="10" height="14" rx="2"/><path d="M8 4V3h4v1"/><path d="M8 9h4M8 12h4"/>',
  };

  const NAV = [
    {key:'projects', label:'Проекты',               href:'/ui',          icon:'folder'},
    {key:'employees',label:'Исполнители',            href:'/ui/employees',icon:'people'},
    {key:'users',    label:'Пользователи',           href:'/ui/users',    icon:'shield'},
    {key:'card',     label:'Карточка и справочники', href:'/ui/card',     icon:'list'},
    {key:'intake',   label:'Приём данных',           href:'/ui/intake',   icon:'inbox'},
    {key:'exports',  label:'Выгрузки',               href:'/ui/exports',  icon:'upload'},
    {key:'journal',  label:'Журнал и обслуживание',  href:'/ui/journal',  icon:'clipboard'},
  ];

  function sidebarHTML(active){
    const items = NAV.map(n=>`<a class="nav-item${n.key===active?' on':''}" href="${n.href}">
        <svg viewBox="0 0 20 20">${ICON[n.icon]}</svg><span>${esc(n.label)}</span></a>`).join('');
    return `<div class="sb-brand">
        <div class="sb-logo">G</div>
        <div><b>GEO · Сервер</b><small>Полевой лагерь</small></div>
      </div>
      <nav class="sb-nav">${items}</nav>
      <div class="sb-foot">
        <div class="sb-ava" id="sbAva">—</div>
        <div><b id="sbName">вход…</b><small id="sbRole">Старший геолог</small></div>
      </div>`;
  }

  // ---- Общий вход (единый токен в памяти страницы) ----
  let TOKEN=null;
  function H(){return TOKEN?{"Authorization":"Bearer "+TOKEN}:{};}
  const ROLE_RU={senior_geologist:"Старший геолог",geologist:"Геолог"};

  async function login(){
    try{
      const r=await fetch("/auth/login",{method:"POST",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({login:"glavgeolog",password:"ChangeMe123!"})});
      if(r.ok){TOKEN=(await r.json()).access_token;
        try{const me=await (await fetch("/auth/me",{headers:H()})).json();
          const name=me.login||"Пользователь";
          const nm=document.getElementById("sbName"); if(nm)nm.textContent=name;
          const rl=document.getElementById("sbRole"); if(rl&&me.role_code)rl.textContent=ROLE_RU[me.role_code]||me.role_code;
          const av=document.getElementById("sbAva"); if(av)av.textContent=(name[0]||"—").toUpperCase();
        }catch(e){}
        const chip=document.getElementById("auth"); if(chip)chip.textContent="вход выполнен";
      }else{const nm=document.getElementById("sbName"); if(nm)nm.textContent="нет входа";}
    }catch(e){const nm=document.getElementById("sbName"); if(nm)nm.textContent="нет входа";}
  }

  // mountShell: рисует сайдбар, логинится, возвращает промис входа
  function mountShell(active){
    const el=document.getElementById("sidebar");
    if(el)el.innerHTML=sidebarHTML(active);
    return login();
  }

  window.GEO={mountShell,H,esc,get token(){return TOKEN;}};
})();
