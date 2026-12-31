const $ = id => document.getElementById(id);
const labels={owner:'Właściciel',coordinator:'Koordynator',driver:'Kurier / serwisant',user:'Klient'};
const statuses={'to do':'Nowe',assigned:'Przypisane',in_progress:'W realizacji',completed:'Zakończone',cancelled:'Anulowane'};
const token=sessionStorage.getItem('optiroute_token');
let actor,team=[],page=0,lastSize=0;
const pageSize=50;
function logout(){for(const key of ['optiroute_token','optiroute_role','optiroute_job_id'])sessionStorage.removeItem(key);location.replace('/login.html');}
if(!token)logout();
$('logout').addEventListener('click',logout);
function notice(text,error=false){$('message').textContent=text;$('message').className=error?'msg error':'msg';}
async function request(path,options={}){
  const headers=new Headers(options.headers);headers.set('Authorization','Bearer '+token);
  if(options.body && !(options.body instanceof FormData))headers.set('Content-Type','application/json');
  const res=await fetch(path,{...options,headers,cache:'no-store'});
  if(res.status===401){logout();throw Error('Sesja wygasła');}
  if(!res.ok){const data=await res.json().catch(()=>({}));throw Error(typeof data.detail==='string'?data.detail:'Nieprawidłowe dane lub brak dostępu');}
  return res;
}
async function json(path,options){const res=await request('/api/auth'+path,options);return res.status===204?null:res.json();}
function node(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=String(text);if(cls)e.className=cls;return e;}
function button(text,action,cls){const b=node('button',text,cls);b.type='button';b.addEventListener('click',async()=>{b.disabled=true;try{await action();}catch(e){notice(e.message,true);}finally{b.disabled=false;}});return b;}
function manager(){return actor&&['owner','coordinator'].includes(actor.role);}
async function loadTeam(){
  if(!manager())return;
  team=await json('/admin/users?limit=500');$('team').replaceChildren();
  for(const u of team){$('team').append(node('p',u.name+' '+u.surname+' · '+labels[u.role],'muted'));}
  const select=$('requestForm').elements.customer_id;
  select.replaceChildren(new Option('Punkt bez klienta',''));
  for(const u of team.filter(u=>u.role==='user'))select.add(new Option(u.name+' '+u.surname,u.id));
}
function date(value){return value?new Date(value).toLocaleString('pl-PL'):'—';}
function orderPath(){return manager()?'/admin/requests':actor.role==='driver'?'/requests/assigned':'/requests/mine';}
async function change(row,status){await json('/requests/'+row.id+'/status',{method:'PATCH',body:JSON.stringify({status})});await loadOrders();}
async function loadOrders(){
  const rows=await json(orderPath()+'?limit='+pageSize+'&offset='+page*pageSize);
  lastSize=rows.length;$('orders').replaceChildren();$('page').textContent='Strona '+(page+1);
  $('previous').disabled=page===0;$('next').disabled=lastSize<pageSize;
  if(!rows.length)$('orders').append(node('p','Brak zleceń','muted'));
  for(const r of rows){
    const card=node('article',null,'work');const title=node('h3',r.title);const status=node('span',statuses[r.status]||r.status,'tag');
    card.append(title,status,node('p',r.location));
    if(r.description)card.append(node('p',r.description,'muted'));
    card.append(node('p','Obsługa: '+r.service_minutes+' min • Priorytet: '+r.priority+' • '+date(r.scheduled_start)+' – '+date(r.scheduled_end),'muted'));
    if(r.assigned_driver_id){const driver=team.find(u=>u.id===r.assigned_driver_id);card.append(node('p','Pracownik: '+(driver?driver.name+' '+driver.surname:r.courier_number||'przypisany'),'muted'));}
    const actions=node('div',null,'row');
    if(manager()&&['to do','assigned'].includes(r.status)){
      const select=document.createElement('select');select.setAttribute('aria-label','Przypisz pracownika');select.add(new Option('Wybierz pracownika',''));
      for(const u of team.filter(u=>u.role==='driver'))select.add(new Option(u.name+' '+u.surname,u.id));
      select.value=r.assigned_driver_id||'';
      actions.append(select,button('Przypisz',async()=>{
        if(!select.value)throw Error('Wybierz pracownika');
        await json('/admin/requests/'+r.id+'/assign',{method:'PATCH',body:JSON.stringify({driver_id:Number(select.value)})});await loadOrders();
      }),button('Anuluj',async()=>{if(confirm('Anulować zlecenie?'))await change(r,'cancelled');},'danger'));
    }
    if(actor.role==='driver'&&r.status==='assigned')actions.append(button('Rozpocznij',()=>change(r,'in_progress')));
    if(actor.role==='driver'&&r.status==='in_progress')actions.append(button('Zakończ',()=>change(r,'completed')));
    if(actor.role==='user'&&r.status==='to do')actions.append(button('Anuluj',async()=>{if(confirm('Anulować zlecenie?'))await change(r,'cancelled');},'danger'));
    actions.append(button('Historia',async()=>{const events=await json('/requests/'+r.id+'/history');const list=node('p',events.map(e=>(statuses[e.status]||e.status)+' · '+date(e.created_at)).join(' | '),'muted');card.append(list);},'secondary'));
    card.append(actions);$('orders').append(card);
  }
}
function formData(form){return Object.fromEntries(new FormData(form));}
async function handle(form,action){try{await action(formData(form));form.reset();notice('Zapisano');}catch(e){notice(e.message,true);}}
$('requestForm').addEventListener('submit',e=>{e.preventDefault();handle(e.target,async d=>{
  const body={title:d.title,location:d.location,description:d.description||null,customer_id:d.customer_id?Number(d.customer_id):null,service_minutes:Number(d.service_minutes),priority:Number(d.priority),
    scheduled_start:d.scheduled_start?new Date(d.scheduled_start).toISOString():null,scheduled_end:d.scheduled_end?new Date(d.scheduled_end).toISOString():null};
  await json('/requests',{method:'POST',body:JSON.stringify(body)});page=0;await loadOrders();
});});
$('teamForm').addEventListener('submit',e=>{e.preventDefault();handle(e.target,async d=>{await json('/admin/users',{method:'POST',body:JSON.stringify(d)});await loadTeam();await loadOrders();});});
$('passwordForm').addEventListener('submit',e=>{e.preventDefault();handle(e.target,async d=>{await json('/me/password',{method:'POST',body:JSON.stringify(d)});logout();});});
$('refresh').onclick=async()=>{try{await loadTeam();await loadOrders();notice('Odświeżono');}catch(e){notice(e.message,true);}};
$('previous').onclick=async()=>{if(page>0)page--;try{await loadOrders();}catch(e){notice(e.message,true);}};
$('next').onclick=async()=>{if(lastSize===pageSize)page++;try{await loadOrders();}catch(e){notice(e.message,true);}};
$('export').onclick=async()=>{try{const res=await request('/api/auth/admin/requests/export');const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download='requests.csv';a.click();URL.revokeObjectURL(url);}catch(e){notice(e.message,true);}};
$('route').onclick=async()=>{try{const res=await request('/api/auth/requests/assigned/export');const form=new FormData();form.append('file',new File([await res.blob()],'route.csv',{type:'text/csv'}));
  const result=await request('/api/v1/upload',{method:'POST',body:form});sessionStorage.setItem('optiroute_job_id',(await result.json()).job_id);location.href='/dashboard.html';
}catch(e){notice(e.message,true);}};
async function init(){try{
  actor=await json('/me');$('profile').textContent=actor.organization_name+' · '+actor.name+' · '+labels[actor.role];
  $('listTitle').textContent=manager()?'Zlecenia firmy':actor.role==='driver'?'Moje przydzielone wizyty':'Moje zgłoszenia';
  $('newOrder').hidden=actor.role==='driver';$('teamPanel').hidden=!manager();$('teamForm').hidden=actor.role!=='owner';$('customerField').hidden=!manager();
  $('route').hidden=actor.role!=='driver';$('routeNote').hidden=actor.role!=='driver';$('export').hidden=!manager();
  await loadTeam();await loadOrders();
}catch(e){notice(e.message,true);}}
init();
