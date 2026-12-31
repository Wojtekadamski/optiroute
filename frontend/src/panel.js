const $ = id => document.getElementById(id);
const labels={owner:'Właściciel',coordinator:'Koordynator',driver:'Kurier / serwisant',user:'Klient'};
const statuses={'to do':'Nowe',assigned:'Przypisane',in_progress:'W realizacji',completed:'Zakończone',cancelled:'Anulowane'};
const actionsLabels={created:'Utworzono zgłoszenie',assigned:'Przydzielono pracownika',unassigned:'Cofnięto przydział',rescheduled:'Zmieniono termin lub parametry'};
const priorityLabels={1:'Niski',2:'Normalny',3:'Wysoki'};
const token=sessionStorage.getItem('optiroute_token');
let actor,team=[],page=0,lastSize=0,rows=[],loadSeq=0,editing=null;
let filters={search:'',status:'',range:'all',date:'',driver:'',sort:'newest'};
const selection=new Set();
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
  if(res.status===429)throw Error('Zbyt wiele zapytań. Odczekaj chwilę i odśwież listę.');
  if(!res.ok){const data=await res.json().catch(()=>({}));throw Error(typeof data.detail==='string'?data.detail:'Nieprawidłowe dane lub brak dostępu');}
  return res;
}
async function json(path,options){const res=await request('/api/auth'+path,options);return res.status===204?null:res.json();}
function node(tag,text,cls){const e=document.createElement(tag);if(text!=null)e.textContent=String(text);if(cls)e.className=cls;return e;}
function button(text,action,cls){const b=node('button',text,cls);b.type='button';b.addEventListener('click',async()=>{b.disabled=true;try{await action();}catch(e){notice(e.message,true);}finally{b.disabled=false;}});return b;}
function manager(){return actor&&['owner','coordinator'].includes(actor.role);}
function driverOptions(select,placeholder,extra=[]){
  const previous=select.value;
  select.replaceChildren(new Option(placeholder,''),...extra);
  for(const u of team.filter(u=>u.role==='driver'))select.add(new Option(u.name+' '+u.surname,String(u.id)));
  if([...select.options].some(o=>o.value===previous))select.value=previous;
}
async function loadTeam(){
  if(!manager())return;
  // Pagination means larger teams do not silently disappear from the selector.
  const all=[];
  for(let offset=0;;offset+=500){
    const part=await json('/admin/users?limit=500&offset='+offset);
    all.push(...part);if(part.length<500)break;
  }
  team=all;$('team').replaceChildren();
  for(const u of team){$('team').append(node('p',u.name+' '+u.surname+' · '+labels[u.role],'muted'));}
  const select=$('requestForm').elements.customer_id;
  const previous=select.value;
  select.replaceChildren(new Option('Punkt bez klienta',''));
  for(const u of team.filter(u=>u.role==='user'))select.add(new Option(u.name+' '+u.surname,String(u.id)));
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  driverOptions($('filters').elements.driver,'Wszyscy',[new Option('Bez pracownika','none')]);
  driverOptions($('batchDriver'),'Wybierz pracownika');
}
function date(value){return value?new Date(value).toLocaleString('pl-PL'):'—';}
function inputDate(value){if(!value)return '';const d=new Date(value);const pad=n=>String(n).padStart(2,'0');return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())+'T'+pad(d.getHours())+':'+pad(d.getMinutes());}
function today(){return inputDate(new Date()).slice(0,10);}
function orderPath(){return manager()?'/admin/requests':actor.role==='driver'?'/requests/assigned':'/requests/mine';}
function rangeParams(){
  const p=new URLSearchParams();
  if(filters.range==='unscheduled')p.set('unscheduled','true');
  if(filters.range==='day'){
    if(!/^\d{4}-\d{2}-\d{2}$/.test(filters.date))throw Error('Wybierz dzień');
    const start=new Date(filters.date+'T00:00:00'),end=new Date(start);end.setDate(end.getDate()+1);
    p.set('start',start.toISOString());p.set('end',end.toISOString());
  }
  return p;
}
function queryParams(){
  const p=rangeParams();p.set('limit',String(pageSize));p.set('offset',String(page*pageSize));p.set('sort',filters.sort);
  if(filters.status)p.set('status',filters.status);if(filters.search)p.set('search',filters.search);
  if(manager()&&filters.driver){if(filters.driver==='none')p.set('unassigned','true');else p.set('driver_id',filters.driver);}
  return p.toString();
}
function rangeLabel(){return filters.range==='day'?filters.date:filters.range==='unscheduled'?'Bez terminu':'Wszystkie terminy';}
function updateSelection(){
  const canSelect=rows.filter(r=>['to do','assigned'].includes(r.status));
  $('selectAll').checked=canSelect.length>0&&canSelect.every(r=>selection.has(r.id));
  $('selectAll').indeterminate=selection.size>0&&!$('selectAll').checked;
  $('selectAll').disabled=canSelect.length===0;
  $('selectedCount').textContent=selection.size+' zaznaczonych';
  $('batchActions').hidden=selection.size===0;
}
async function bulkAssign(driver_id,ids=[...selection]){
  if(!ids.length)return;
  const result=await json('/admin/requests/bulk-assign',{method:'POST',body:JSON.stringify({request_ids:ids,driver_id})});
  await loadOrders();notice('Zaktualizowano zlecenia: '+result.updated);
}
$('selectAll').onchange=()=>{
  for(const row of rows.filter(r=>['to do','assigned'].includes(r.status))){
    if($('selectAll').checked)selection.add(row.id);else selection.delete(row.id);
    const input=$('orders').querySelector('[data-request-id="'+row.id+'"] input[type=checkbox]');
    if(input)input.checked=$('selectAll').checked;
  }updateSelection();
};
$('batchAssign').onclick=async()=>{if(!$('batchDriver').value){notice('Wybierz pracownika',true);return;}await runAction($('batchAssign'),()=>bulkAssign(Number($('batchDriver').value)));};
$('batchRelease').onclick=async()=>{if(confirm('Cofnąć przydział zaznaczonych zleceń?'))await runAction($('batchRelease'),()=>bulkAssign(null));};
async function runAction(element,action){element.disabled=true;try{await action();}catch(e){notice(e.message,true);}finally{element.disabled=false;}}
function renderDispatch(data){
  $('summaryRange').textContent=rangeLabel();
  $('kpis').replaceChildren();
  const values=[['Bez pracownika',data.unassigned.visits],['Nowe',data.counts['to do']||0],['Przypisane',data.counts.assigned||0],['W realizacji',data.counts.in_progress||0],['Zakończone',data.counts.completed||0],['Anulowane',data.counts.cancelled||0]];
  for(const [name,count] of values){const el=node('div',null,'kpi');el.append(node('strong',count),node('span',name));$('kpis').append(el);}
  $('workload').replaceChildren();
  for(const d of data.drivers){const p=node('p',d.name+' • '+d.visits+' wizyt • '+d.service_minutes+' min obsługi');p.append(' ',button('Pokaż',async()=>{$('filters').elements.driver.value=String(d.id);await applyFilters();},'linklike'));$('workload').append(p);}
  if(!data.drivers.length)$('workload').append(node('p','Dodaj pracownika w sekcji Zespół firmy.','muted'));
}
function openSchedule(row){
  editing=row.id;$('scheduleTitle').textContent=row.title;
  const f=$('scheduleForm');f.elements.scheduled_start.value=inputDate(row.scheduled_start);f.elements.scheduled_end.value=inputDate(row.scheduled_end);
  f.elements.service_minutes.value=row.service_minutes;f.elements.priority.value=row.priority;
  $('scheduleError').textContent='';$('scheduleDialog').showModal();
}
function schedulePayload(d){return {service_minutes:Number(d.service_minutes),priority:Number(d.priority),
    scheduled_start:d.scheduled_start?new Date(d.scheduled_start).toISOString():null,scheduled_end:d.scheduled_end?new Date(d.scheduled_end).toISOString():null};}
$('cancelSchedule').onclick=()=>$('scheduleDialog').close();
$('scheduleForm').onsubmit=async e=>{
  e.preventDefault();const btn=e.target.querySelector('button');btn.disabled=true;
  try{await json('/admin/requests/'+editing+'/schedule',{method:'PATCH',body:JSON.stringify(schedulePayload(formData(e.target)))});
    $('scheduleDialog').close();await loadOrders();notice('Zmieniono termin wizyty');
  }catch(err){$('scheduleError').textContent=err.message;if(!$('scheduleDialog').open)notice(err.message,true);}
  finally{btn.disabled=false;}
};
async function change(row,status){await json('/requests/'+row.id+'/status',{method:'PATCH',body:JSON.stringify({status})});await loadOrders();}
async function loadOrders(){
  const seq=++loadSeq;
  const [nextRows,dispatch]=await Promise.all([json(orderPath()+'?'+queryParams()),manager()?json('/admin/dispatch?'+rangeParams()):null]);
  if(seq!==loadSeq)return;
  rows=nextRows;lastSize=rows.length;selection.clear();$('orders').replaceChildren();$('page').textContent='Strona '+(page+1);
  $('previous').disabled=page===0;$('next').disabled=lastSize<pageSize;
  if(dispatch)renderDispatch(dispatch);
  if(!rows.length)$('orders').append(node('p','Brak zleceń pasujących do filtrów','muted'));
  for(const r of rows){
    const card=node('article',null,'work');card.dataset.requestId=r.id;
    const title=node('h3',r.title);const status=node('span',statuses[r.status]||r.status,'tag');status.dataset.status=r.status;
    card.append(title,status,node('p',r.location));
    if(r.description)card.append(node('p',r.description,'muted'));
    card.append(node('p','Obsługa: '+r.service_minutes+' min • Priorytet: '+(priorityLabels[r.priority]||r.priority)+' • '+(r.scheduled_start?date(r.scheduled_start)+' – '+date(r.scheduled_end):'Bez terminu'),'muted'));
    if(r.assigned_driver_id){const driver=team.find(u=>u.id===r.assigned_driver_id);card.append(node('p','Pracownik: '+(driver?driver.name+' '+driver.surname:r.courier_number||'przypisany'),'muted'));}
    if(r.scheduled_end&&new Date(r.scheduled_end)<new Date()&&['to do','assigned','in_progress'].includes(r.status))card.append(node('p','Minął termin wizyty','alert'));
    const actions=node('div',null,'row');
    if(manager()&&['to do','assigned'].includes(r.status)){
      const picker=node('label',null,'picker');const check=document.createElement('input');check.type='checkbox';check.setAttribute('aria-label','Zaznacz '+r.title);
      check.onchange=()=>{if(check.checked)selection.add(r.id);else selection.delete(r.id);updateSelection();};picker.append(check,'Zaznacz');card.append(picker);
      const select=document.createElement('select');select.setAttribute('aria-label','Przypisz pracownika');driverOptions(select,'Wybierz pracownika');
      select.value=r.assigned_driver_id||'';
      actions.append(select,button('Przypisz',async()=>{
        if(!select.value)throw Error('Wybierz pracownika');
        await json('/admin/requests/'+r.id+'/assign',{method:'PATCH',body:JSON.stringify({driver_id:Number(select.value)})});await loadOrders();
      }),button('Zmień termin',()=>openSchedule(r),'secondary'));
      if(r.assigned_driver_id)actions.append(button('Cofnij przydział',async()=>{if(confirm('Cofnąć przydział tej wizyty?'))await bulkAssign(null,[r.id]);},'secondary'));
      actions.append(button('Anuluj',async()=>{if(confirm('Anulować zlecenie?'))await change(r,'cancelled');},'danger'));
    }
    if(actor.role==='driver'&&r.status==='assigned')actions.append(button('Rozpocznij',()=>change(r,'in_progress')));
    if(actor.role==='driver'&&r.status==='in_progress')actions.append(button('Zakończ',()=>change(r,'completed')));
    if(actor.role==='user'&&r.status==='to do')actions.append(button('Anuluj',async()=>{if(confirm('Anulować zlecenie?'))await change(r,'cancelled');},'danger'));
    actions.append(button('Historia',async()=>{const existing=card.querySelector('.history');if(existing){existing.remove();return;}
      const events=await json('/requests/'+r.id+'/history');const list=node('ol',null,'history');
      for(const e of events){const p=node('li',(actionsLabels[e.action]||statuses[e.status]||e.status)+' · '+date(e.created_at),'muted');
        if(manager()&&e.details?.before&&e.details?.after){const a=e.details.after;p.append(node('div','Nowy termin: '+date(a.scheduled_start)+' – '+date(a.scheduled_end)+' • '+a.service_minutes+' min • '+priorityLabels[a.priority]));}
        if(manager()&&e.details&&'to_driver_id' in e.details){const person=team.find(x=>x.id===e.details.to_driver_id);p.append(node('div',person?person.name+' '+person.surname:'Bez pracownika'));}
        list.append(p);
      }card.append(list);
    },'secondary'));
    card.append(actions);$('orders').append(card);
  }
  updateSelection();
}
function formData(form){return Object.fromEntries(new FormData(form));}
async function applyFilters(){
  const next=formData($('filters'));
  if(next.range==='day'&&!next.date){notice('Wybierz dzień',true);return;}
  filters=next;page=0;try{await loadOrders();notice('');}catch(e){notice(e.message,true);}
}
$('filters').onsubmit=e=>{e.preventDefault();applyFilters();};
$('filters').elements.range.onchange=e=>{$('filterDateField').hidden=e.target.value!=='day';if(e.target.value==='day'&&!$('filters').elements.date.value)$('filters').elements.date.value=today();};
$('today').onclick=()=>{$('filters').elements.range.value='day';$('filterDateField').hidden=false;$('filters').elements.date.value=today();$('filters').elements.sort.value='schedule';applyFilters();};
$('resetFilters').onclick=()=>{$('filters').reset();$('filterDateField').hidden=true;if(actor.role==='driver')$('filters').elements.sort.value='schedule';applyFilters();};
async function handle(form,action){const btn=form.querySelector('button');btn.disabled=true;try{await action(formData(form));form.reset();notice('Zapisano');}catch(e){notice(e.message,true);}finally{btn.disabled=false;}}
$('requestForm').addEventListener('submit',e=>{e.preventDefault();handle(e.target,async d=>{
  const body={title:d.title,location:d.location,description:d.description||null,customer_id:d.customer_id?Number(d.customer_id):null,...schedulePayload(d)};
  await json('/requests',{method:'POST',body:JSON.stringify(body)});page=0;await loadOrders();
});});
$('teamForm').addEventListener('submit',e=>{e.preventDefault();handle(e.target,async d=>{await json('/admin/users',{method:'POST',body:JSON.stringify(d)});await loadTeam();await loadOrders();});});
$('passwordForm').addEventListener('submit',e=>{e.preventDefault();handle(e.target,async d=>{await json('/me/password',{method:'POST',body:JSON.stringify(d)});logout();});});
$('refresh').onclick=async()=>{try{await loadTeam();await loadOrders();notice('Odświeżono');}catch(e){notice(e.message,true);}};
$('previous').onclick=async()=>{if(page>0)page--;try{await loadOrders();}catch(e){notice(e.message,true);}};
$('next').onclick=async()=>{if(lastSize===pageSize)page++;try{await loadOrders();}catch(e){notice(e.message,true);}};
$('export').onclick=async()=>{try{const res=await request('/api/auth/admin/requests/export');const url=URL.createObjectURL(await res.blob());const a=document.createElement('a');a.href=url;a.download='requests.csv';a.click();URL.revokeObjectURL(url);}catch(e){notice(e.message,true);}};
$('route').onclick=async()=>{try{const res=await request('/api/auth/requests/assigned/export?'+rangeParams());const form=new FormData();form.append('file',new File([await res.blob()],'route.csv',{type:'text/csv'}));
  const result=await request('/api/v1/upload',{method:'POST',body:form});sessionStorage.setItem('optiroute_job_id',(await result.json()).job_id);location.href='/dashboard.html';
}catch(e){notice(e.message,true);}};
async function init(){try{
  actor=await json('/me');$('profile').textContent=actor.organization_name+' · '+actor.name+' · '+labels[actor.role];
  $('listTitle').textContent=manager()?'Zlecenia firmy':actor.role==='driver'?'Moje przydzielone wizyty':'Moje zgłoszenia';
  $('newOrder').hidden=actor.role==='driver';$('teamPanel').hidden=!manager();$('teamForm').hidden=actor.role!=='owner';$('customerField').hidden=!manager();
  for(const id of ['dispatchPanel','batch','driverFilterField'])$(id).hidden=!manager();
  if(actor.role==='driver'){$('filters').elements.sort.value='schedule';filters.sort='schedule';}
  $('route').hidden=actor.role!=='driver';$('routeNote').hidden=actor.role!=='driver';$('export').hidden=!manager();
  await loadTeam();await loadOrders();
}catch(e){notice(e.message,true);}}
init();
