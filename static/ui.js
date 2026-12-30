const $=id=>document.getElementById(id),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),paths={home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',star:'M10 4Q10 12 2 13Q10 14 10 22Q11 14 19 13Q11 12 10 4Z M19 2v6M16 5h6',req:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-12 5h3m2 0h3',book:'M12 6Q7 3 2 5v14q5-2 10 1q5-3 10-1V5q-5-2-10 1v14',chart:'M3 20V4m0 16h18M8 16v-5m5 5V5m5 11V8',people:'M12 8a4 4 0 1 1-8 0a4 4 0 0 1 8 0M1 21v-2a7 6 0 0 1 14 0v2M16 5q6 3 0 7m2 3q5 1 5 6',plus:'M12 4v16M4 12h16',clock:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M12 6v6l4 2',yes:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M7 12l3 3 7-7',no:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M9 9l6 6m0-6-6 6',plane:'M3 11l18-8-7 18-3-7-8-3M11 14L21 3',work:'M3 4h18v13H3zM1 20h22',sun:'M6 12a6 6 0 1 0 12 0a6 6 0 1 0-12 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2'}
const icon=(k,n=19)=>'<svg width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[k]+'"/></svg>'
const menus={home:'Tableau de bord',star:'Assistant RH',req:'Mes demandes',book:'Politique RH',chart:'Évaluation',people:'Administration'},colors=['#574bd1','#b06d0b','#0a8463','#c64562'],bg=['#eeeaff','#fff1d9','#dcf7ed','#ffeaed'],statuses=['Annulée','En attente','Acceptée','Refusée'],tone=['','orange','green','red'],kinds=['','Congés payés','Télétravail']
const badge=s=>'<span class="badge '+tone[statuses.indexOf(s)]+'">'+esc(s)+'</span>',ico=(k,i=0)=>'<span class="ico" style="--fg:'+colors[i]+';--bg:'+bg[i]+'">'+icon(k)+'</span>',fr=(d,opt={day:'numeric',month:'short',year:'numeric'})=>new Date(d+'T12:00').toLocaleDateString('fr-FR',opt),iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-'),today=iso(new Date()),dateText=(r)=>r.start===r.end?fr(r.start):fr(r.start,{day:'numeric',month:'short'})+' – '+fr(r.end),btn=(text,fn,cls='btn')=>'<button class="'+cls+'" onclick="'+fn+'">'+text+'</button>'
let S,A,page='home',month=new Date(),timer,thread='',busy=false
month.setDate(1)
function notify(msg){clearTimeout(timer);if($('modal').open){$('err').textContent=msg;return}$('toast').textContent=msg;timer=setTimeout(()=>$('toast').textContent='',4500)}
async function api(path,data={}){
 const r=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Lumen':'demo'},body:JSON.stringify(data)})
 const x=await r.json();if(r.status===401&&path!=='login'){showLogin();throw Error('Veuillez vous connecter.')}if(!r.ok)throw Error(x.error||'Service indisponible');return x
}
window.onunhandledrejection=e=>notify(e.reason?.message||'Impossible de terminer cette opération.')
function popup(title,content){if($('modal').open)$('modal').close();$('modal').innerHTML='<div class="spread"><h2>'+title+'</h2>'+btn('Fermer','modal.close()','link')+'</div>'+content+'<p class="error" id="err"></p>';$('modal').showModal()}
function intro(title,subtitle,actions=''){return '<div class="spread intro"><div><h1>'+title+'</h1><p>'+subtitle+'</p></div>'+actions+'</div>'}
function stats(list,admin=false){
 return '<div class="stats">'+[admin?'Salariés actifs':'Solde de congés',...statuses.slice(1)].map((t,i)=>'<div class="stat"><div class="row">'+ico([admin?'people':'sun','clock','yes','no'][i],i)+(i===1?t:i>1?t+'s':t)+'</div><div class="number"><strong>'+(i?list.filter(r=>r.status===t).length:admin?A.employees.filter(e=>e.active).length:S.user.balance)+'</strong><small>'+(i?'demande(s)':admin?'profils':'jours ouvrés')+'</small></div></div>').join('')+'</div>'
}
const reference=id=>'RH-'+String(id).padStart(3,'0')
const searchKey=value=>String(value??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()
const requestFilters={}
function filterRequests(root){
 const {status,kind,search}=Object.fromEntries(new FormData(root.querySelector('form')))
 requestFilters[root.id]={status,kind,search}
 const query=searchKey(search.trim())
 let visible=0
 for(const entry of root.querySelectorAll('[data-request]')){
  entry.hidden=Boolean((status&&entry.dataset.status!==status)||(kind&&entry.dataset.kind!==kind)||!searchKey(entry.dataset.search).includes(query))
  if(!entry.hidden)visible++
 }
 root.querySelector('[data-count]').textContent=visible+' sur '+root.querySelectorAll('[data-request]').length
 root.querySelector('[data-empty]').hidden=Boolean(visible)
}
function requestPanel(id,title,list,mode,defaultStatus=''){
 const f=requestFilters[id]||{status:defaultStatus,kind:'',search:''}
 const option=(value,label,current)=>'<option value="'+esc(value)+'" '+(value===current?'selected':'')+'>'+esc(label)+'</option>'
 const controls='<form class="filters" onsubmit="event.preventDefault()" oninput="filterRequests(this.parentElement)"><label>Rechercher<input type="search" name="search" value="'+esc(f.search)+'" placeholder="Référence, date ou nom"></label><label>Statut<select name="status">'+option('','Tous',f.status)+statuses.map(x=>option(x,x,f.status)).join('')+'</select></label><label>Type<select name="kind">'+option('','Tous',f.kind)+[1,2].map(x=>option(String(x),kinds[x],f.kind)).join('')+'</select></label></form>'
 return '<section class="card" id="'+id+'"><div class="spread"><h2>'+title+'</h2><span class="pill" data-count aria-live="polite"></span></div>'+controls+(list.length?items(list,mode):'')+'<p class="empty" data-empty hidden>Aucune demande pour ces filtres.</p></section>'
}
function items(list,mode=''){
 return list.map(r=>'<div class="line" data-request data-status="'+esc(r.status)+'" data-kind="'+esc(r.kind)+'" data-search="'+esc([reference(r.id),r.name,kinds[r.kind],r.start,r.end].join(' '))+'">'+ico(r.kind===1?'sun':'work',r.kind===1?0:2)+'<div class="grow titlecell"><b>'+kinds[r.kind]+(mode==='rh'?' · '+esc(r.name):'')+'</b><div class="sub">'+dateText(r)+' · '+r.days+' j · '+reference(r.id)+'</div></div>'+badge(r.status)+(mode&&r.status==='En attente'?(mode==='rh'?btn('Accepter','decide('+r.id+',2)','ghost compact')+btn('Refuser','decide('+r.id+',3)','danger compact'):btn('Annuler','cancelReq('+r.id+')','compact')):'')+'</div>').join('')||'<p class="empty">Aucune demande pour ce filtre.</p>'
}
function calendar(){
 let y=month.getFullYear(),m=month.getMonth(),days=new Date(y,m+1,0).getDate(),html='<div class="card"><div class="spread"><h2>Mon calendrier</h2>'+icon('req')+'</div><div class="spread" style="margin-top:16px">'+btn('‹','shift(-1)','switch')+'<b style="text-transform:capitalize">'+month.toLocaleDateString('fr-FR',{month:'long',year:'numeric'})+'</b>'+btn('›','shift(1)','switch')+'</div><div class="calendar">'+[...'LMMJVSD'].map(x=>'<b>'+x+'</b>').join('')+'<span></span>'.repeat((month.getDay()+6)%7)
 for(let i=1;i<=days;i++){let d=new Date(y,m,i),s=iso(d),r=S.requests.find(x=>x.start<=s&&x.end>=s&&[1,2].includes(statuses.indexOf(x.status)));html+='<span title="'+(r?kinds[r.kind]+' • '+r.status:fr(s))+'" class="'+(s===today?'today ':'')+([0,6].includes(d.getDay())?'off':r?tone[statuses.indexOf(r.status)]:'')+'">'+i+'</span>'}
 return html+'</div><div class="legend">'+badge('Acceptée')+badge('En attente')+'</div></div>'
}
function shift(i){month.setMonth(month.getMonth()+i);render()}
function distribution(list){let n=list.length,a=list.filter(x=>x.kind===1).length;return '<div class="card"><h2>Répartition des demandes</h2><div class="row" style="margin-top:17px;gap:22px"><div class="ring" style="background:conic-gradient(#6155da '+100*a/(n||1)+'%,#4bc4ac 0)"><b>'+n+'</b></div><div><div><b style="color:#6155da">●</b> Congés · '+a+'</div><p><b style="color:#20a48a">●</b> Télétravail · '+(n-a)+'</p></div></div></div>'}
const createBtn=()=>btn(icon('plus')+' Nouvelle demande','newReq()')
function balanceOverview(){
 if(!S.leave)return ''
 const {available_days,pending_days}=S.leave
 return '<div class="balance-summary"><strong>'+esc(available_days)+' jours ouvrés disponibles</strong><span>'+esc(pending_days)+' jours réservés par des demandes en attente</span></div>'
}
function home(){return intro('Bonjour, '+esc(S.user.name.split(' ')[0])+' !','Voici votre espace personnel pour suivre vos congés et vos demandes.',createBtn())+stats(S.requests)+balanceOverview()+'<div class="grid"><div class="stack"><div class="hero"><svg viewBox="0 0 240 190" preserveAspectRatio="xMaxYMax slice"><circle cx="171" cy="72" r="40" fill="#ffcf92"/><path d="M0 170Q95 55 169 104T260 85V220H0" fill="#9180f2"/><path d="M-10 188Q85 150 116 121T260 107V220H0" fill="#b5a9ff"/><path d="M0 190Q108 182 159 139T250 137V220H0" fill="#7162e0"/><path d="M33 190Q165 178 255 127V213H30" fill="#38309c"/><path d="M91 55q7-5 13 0q4-8 13-7M127 22q5-3 9 0q4-6 10-5" fill="none" stroke="white" stroke-width="2"/></svg><div class="eyebrow">LUMEN • ASSISTANT RH</div><h2>Une question sur vos droits ?</h2><p>Consultez les règles de télétravail, les congés et les frais professionnels.</p>'+btn(icon('star')+' Ouvrir l’assistant',"location.hash='star'",'chip')+'</div><div class="card"><div class="spread"><h2>Dernières demandes</h2><a class="link" href="#req">Voir tout →</a></div>'+items(S.requests.slice(0,4))+'</div></div><div class="stack">'+calendar()+distribution(S.requests)+'</div></div>'}
function newReq(){popup('Nouvelle demande','<form onsubmit="preview(event)"><label>Type de demande<select name="kind"><option value="1">Congés payés</option><option value="2">Télétravail</option></select></label><div class="duo"><label>Début<input name="a" type="date" min="'+today+'" required></label><label>Fin incluse<input name="b" type="date" min="'+today+'" required></label></div><p>Les jours ouvrés sont calculés du lundi au vendredi, hors jours fériés du calendrier interne.</p><div class="actions"><button class="btn">Vérifier les dates →</button></div></form>')}
async function preview(e){e.preventDefault();let {kind,a,b}=Object.fromEntries(new FormData(e.target));if(b<a)return notify('La fin doit suivre le début.');let x=await api('question',{question:'Je demande '+(kind==1?'un congé':'un télétravail')+' du '+a+' au '+b});if(!x.draft)return notify(x.reponse);confirmDraft(x)}
function resolutionBadge(result){
 if(!result?.reference||!result?.status)return ''
 return '<div class="resolution"><strong>'+esc(result.reference)+'</strong>'+badge(result.status)+'</div>'
}
function draftDetails(d){return '<p class="fine">'+esc(d.label)+' · '+esc(dateText({start:d.start_date,end:d.end_date}))+(Number.isInteger(d.working_days)?' · '+d.working_days+' j ouvrés':'')+'</p>'}
function confirmDraft(x){
 popup('Vérifier ma demande','<div class="notice">'+esc(x.reponse)+'</div>'+draftDetails(x.draft)+
 '<p>La demande sera transmise au service RH pour validation.</p>'+draftControls(x.draft))
}
async function resolveDraft(token,confirmer,chat=false){
 if(busy)return
 busy=true
 const current=chat?thread:''
 const controls=[...document.querySelectorAll('.draft-card button,#modal .actions button')]
 controls.forEach(button=>button.disabled=true)
 try{
  const result=await api('question',{token,confirmer,thread:current})
  if(draftsByThread.get(current)?.token===token)draftsByThread.delete(current)
  $('modal').close();await refresh()
  const detail=result.resolved
  notify(detail?.reference&&detail?.status?detail.reference+' · '+detail.status+' — '+result.reponse:result.reponse)
 }finally{busy=false;controls.forEach(button=>button.disabled=false)}
}
function cancelReq(id){popup('Annuler la demande ?','<p>Cette action retirera la demande de la file de validation.</p><div class="actions">'+btn('Oui, annuler','cancelNow('+id+')')+'</div>')}
async function cancelNow(id){const result=await api('cancel',{id});$('modal').close();await refresh();notify(result.reponse)}
function requestsPage(){
 return intro('Mes demandes','Suivez les demandes et les décisions du service RH.',createBtn())+
 '<div class="grid">'+requestPanel('personalRequests','Historique',S.requests,'user')+calendar()+'</div>'
}
const draftsByThread=new Map()
function currentDraft(id){
 const candidates=[draftsByThread.get(id),...(S.drafts||[]).filter(d=>d.thread===id).reverse()]
 return candidates.find(d=>d&&Date.parse(d.expires_at)>Date.now())
}
function draftControls(draft,chat=false){
 if(!/^[A-Za-z0-9_-]+$/.test(draft.token))return ''
 const action=confirm=>"resolveDraft('"+draft.token+"',"+confirm+","+chat+")"
 return '<div class="actions">'+btn('Annuler',action(false),'chip')+btn('Confirmer',action(true))+'</div>'
}
function pickThread(id=''){thread=id?decodeURIComponent(id):crypto.randomUUID();render()}
function chatPage(){
 let threads=[...new Map(S.history.map(h=>[h.thread,S.history.find(x=>x.thread===h.thread).question])).entries()].reverse()
 if(!thread)thread=threads[0]?.[0]||crypto.randomUUID()
 const activeDraft=currentDraft(thread)
 let msgs=S.history.filter(h=>h.thread===thread)
 return intro('Assistant RH','Les réponses s’appuient sur la politique interne et votre dossier.')+'<div class="layout"><div class="card">'+btn('+ Nouvelle discussion','pickThread()','ghost')+'<p class="fine">HISTORIQUE</p><div class="threadList">'+threads.map(([id,q])=>btn(esc(q),"pickThread('"+encodeURIComponent(id).replaceAll("'","%27")+"')",'thread '+(thread===id?'selected':''))).join('')+'</div></div><div class="card chat"><div class="spread wrap"><div class="row"><span class="bot">'+icon('star')+'</span><b>Lumen</b></div></div><div id="msgs" class="messages">'+(msgs.length?msgs.map(h=>{let r;try{r=JSON.parse(h.reply)}catch{r={reponse:h.reply}};return '<div class="row" style="justify-content:end"><div class="bubble mine">'+esc(h.question)+'</div><img class="avatar" src="/lina.png" alt="Moi"></div><div class="row"><span class="bot">'+icon('star')+'</span><div class="bubble">'+esc(r.reponse)+resolutionBadge(r.resolution)+'<div class="sub">'+esc(r.mode||'Outil RH')+(r.section_citee?' · <a class="link" href="#book/'+r.section_citee+'">§ '+esc(String(S.policy[r.section_citee-1]||r.section_citee).split('\n')[0])+'</a>':'')+'</div></div></div>'}).join(''):'<div class="empty"><span class="bot">'+icon('star')+'</span><h2>Comment puis-je vous aider ?</h2><p>Posez une question ou choisissez un exemple.</p></div>')+(activeDraft?'<div class="draft-card"><strong>Brouillon à confirmer</strong>'+draftDetails(activeDraft)+draftControls(activeDraft,true)+'</div>':'')+'</div><div class="suggest">'+['Mon solde ?','Quel plafond repas ?','Combien de jours de télétravail ?'].map(q=>btn(q,"ask('"+q+"')",'chip')).join('')+'</div><form class="row" id="ask" onsubmit="event.preventDefault();ask(this.elements.question.value)"><input required name="question" aria-label="Votre question" maxlength="600" placeholder="Écrivez votre question…"><button class="btn">'+icon('plane')+' Envoyer</button></form></div></div>'
}
async function ask(question){
 if(busy)return
 busy=true;let b=$('ask').querySelector('button');b.disabled=true;b.textContent='Recherche…'
 const current=thread
 try{const r=await api('question',{thread:current,question});if(r.draft)draftsByThread.set(current,r.draft);await refresh()}finally{busy=false;b.disabled=false;b.textContent='Envoyer'}
}
function policyPage(){return intro('Politique RH','Atelier Lumen • Version 1.0 • Personnel à temps plein')+'<input style="width:100%;padding:15px" placeholder="Rechercher une règle, un délai, un montant…" oninput="searchPolicy(this.value)">'+S.policy.map((s,i)=>{let [title,...body]=s.trim().split('\n');return '<details class="card" '+((location.hash.split('/')[1]||1)==i+1?'open':'')+'><summary>'+esc(title)+'</summary>'+body.map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>'}).join('')+'<p id="none"></p>'}
function searchPolicy(v){let norm=t=>t.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();let n=0;document.querySelectorAll('details').forEach(el=>{el.hidden=!norm(el.textContent).includes(norm(v));el.open=!!v&&!el.hidden;if(!el.hidden)n++});$('none').textContent=n?'':'Aucune section correspondante.'}
function render(){
 const rh=S.role==='admin',allowed=rh?['people','chart']:['home','star','req','book']
 page=location.hash.slice(1).split('/')[0]
 if(!allowed.includes(page)){page=allowed[0];history.replaceState(null,'','#'+page)}
 let profile='<div><b>'+esc(S.user.name)+'</b><br><span>'+esc(S.user.role)+'</span></div>'
 $('nav').innerHTML='<div class="brand"><i>'+icon('star',27)+'</i>Lumen</div><small>'+(rh?'ESPACE RH':'MON ESPACE')+'</small>'+allowed.map(k=>'<a class="'+(page===k?'on':'')+'" '+(page===k?'aria-current="page" ':'')+'href="#'+k+'">'+icon(k)+menus[k]+'</a>').join('')+'<div class="sidefoot">'+profile+'</div>'
 $('topbar').innerHTML='<b>Atelier Lumen</b><div class="row"><span class="pill hide">'+(rh?'Responsable RH':'Salarié · E01')+'</span>'+btn('Se déconnecter','logout()','chip')+'</div>'
 document.body.dataset.role=S.role
 $('view').innerHTML=(rh?{chart:scorePage,people:adminPage}:{home,star:chatPage,req:requestsPage,book:policyPage})[page]()
 for(const panel of document.querySelectorAll('section:has([data-count])'))filterRequests(panel)
 if($('msgs'))$('msgs').scrollTop=$('msgs').scrollHeight
}
function showLogin(){
 S=A=null
 $('modal').close()
 $('modal').innerHTML=$('nav').innerHTML=$('topbar').innerHTML=$('view').innerHTML=''
 document.body.classList.add('signedOut')
 $('login').hidden=false
}
async function signIn(e){
 e.preventDefault()
 const f=e.target
 $('errorLogin').textContent=''
 try{
  const x=await api('login',Object.fromEntries(new FormData(f)))
  history.replaceState(null,'',x.role==='admin'?'#people':'#home');channel?.postMessage('refresh')
  location.reload()
 }catch(err){$('errorLogin').textContent=err.message;f.elements.password.value=''}
}
async function logout(){await api('logout');showLogin();channel?.postMessage('refresh');history.replaceState(null,'','/');location.reload()}
async function refresh(){
 S=await api('state')
 if(S.role==='admin'){
  if(typeof adminPage==='undefined')await new Promise((ok,fail)=>{let s=document.createElement('script');s.src='/admin.js';s.onload=ok;s.onerror=()=>fail(Error('Session RH expirée'));document.head.appendChild(s)})
  A=await api('admin')
 }
 $('login').hidden=true
 document.body.classList.remove('signedOut')
 render()
}
window.onhashchange=()=>{window.scrollTo(0,0);if(S)refresh()}
const channel=window.BroadcastChannel?new BroadcastChannel('lumen-session'):null
if(channel)channel.onmessage=()=>location.reload()
window.onpageshow=e=>{if(e.persisted)location.reload()}
refresh().catch(e=>{showLogin();if(e.message!=='Veuillez vous connecter.')notify(e.message)})
