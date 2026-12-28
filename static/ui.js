const $=id=>document.getElementById(id),esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),paths={home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',star:'M10 4Q10 12 2 13Q10 14 10 22Q11 14 19 13Q11 12 10 4Z M19 2v6M16 5h6',req:'M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-12 5h3m2 0h3',book:'M12 6Q7 3 2 5v14q5-2 10 1q5-3 10-1V5q-5-2-10 1v14',chart:'M3 20V4m0 16h18M8 16v-5m5 5V5m5 11V8',people:'M12 8a4 4 0 1 1-8 0a4 4 0 0 1 8 0M1 21v-2a7 6 0 0 1 14 0v2M16 5q6 3 0 7m2 3q5 1 5 6',plus:'M12 4v16M4 12h16',clock:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M12 6v6l4 2',yes:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M7 12l3 3 7-7',no:'M22 12a10 10 0 1 1-20 0a10 10 0 1 1 20 0M9 9l6 6m0-6-6 6',plane:'M3 11l18-8-7 18-3-7-8-3M11 14L21 3',work:'M3 4h18v13H3zM1 20h22',sun:'M6 12a6 6 0 1 0 12 0a6 6 0 1 0-12 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2'}
const icon=(k,n=19)=>'<svg width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[k]+'"/></svg>'
const menus={home:'Tableau de bord',star:'Assistant RH',req:'Mes demandes',book:'Politique RH',chart:'Évaluation',people:'Administration'},colors=['#574bd1','#b06d0b','#0a8463','#c64562'],bg=['#eeeaff','#fff1d9','#dcf7ed','#ffeaed'],statuses=['Annulée','En attente','Acceptée','Refusée'],tone=['','orange','green','red'],kinds=['','Congés payés','Télétravail']
const badge=s=>'<span class="badge '+tone[statuses.indexOf(s)]+'">'+esc(s)+'</span>',ico=(k,i=0)=>'<span class="ico" style="--fg:'+colors[i]+';--bg:'+bg[i]+'">'+icon(k)+'</span>',fr=(d,opt={day:'numeric',month:'short',year:'numeric'})=>new Date(d+'T12:00').toLocaleDateString('fr-FR',opt),iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-'),today=iso(new Date()),dateText=(r)=>r.start===r.end?fr(r.start):fr(r.start,{day:'numeric',month:'short'})+' – '+fr(r.end),btn=(text,fn,cls='btn')=>'<button class="'+cls+'" onclick="'+fn+'">'+text+'</button>'
let S,A,page='home',month=new Date(),timer,useLlm=false,version=2,thread='',metric=5,filter='',busy=false
month.setDate(1)
function notify(msg){msg=String(msg??'Une erreur est survenue.');clearTimeout(timer);if($('modal').open){$('err').textContent=msg;return}$('toast').textContent=msg;timer=setTimeout(()=>$('toast').textContent='',4500)}
async function api(path,data={}){
 const r=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Lumen':'demo'},body:JSON.stringify(data)})
 const x=await r.json();if(r.status===401&&path!=='login'){showLogin();throw Error('Veuillez vous connecter.')}if(!r.ok)throw Error(String(x?.error??x?.reponse??'Service indisponible'));return x
}
window.onunhandledrejection=e=>notify(e.reason?.message??e.reason??'Erreur inattendue')
function popup(title,content){$('modal').innerHTML='<div class="spread"><h2>'+title+'</h2>'+btn('Fermer','modal.close()','link')+'</div>'+content+'<p class="error" id="err"></p>';$('modal').showModal()}
function intro(title,subtitle,actions=''){return '<div class="spread intro"><div><h1>'+title+'</h1><p>'+subtitle+'</p></div>'+actions+'</div>'}
function stats(list,admin=false){
 return '<div class="stats">'+[admin?'Salariés actifs':'Solde de congés',...statuses.slice(1)].map((t,i)=>'<div class="stat"><div class="row">'+ico([admin?'people':'sun','clock','yes','no'][i],i)+(i===1?t:i>1?t+'s':t)+'</div><div class="number"><strong>'+(i?list.filter(r=>r.status===t).length:admin?A.employees.filter(e=>e.active).length:S.user.balance)+'</strong><small>'+(i?'demande(s)':admin?'profils':'jours ouvrés')+'</small></div></div>').join('')+'</div>'
}
function items(list,mode=''){
 return list.map(r=>'<div class="line">'+ico(r.kind===1?'sun':'work',r.kind===1?0:2)+'<div class="grow titlecell"><b>'+kinds[r.kind]+(mode==='rh'?' · '+esc(r.name):'')+'</b><div class="sub">'+dateText(r)+' · '+r.days+' j · RH-'+String(r.id).padStart(3,'0')+'</div></div>'+badge(r.status)+(mode&&r.status==='En attente'?(mode==='rh'?btn('Accepter','decide('+r.id+',2)','ghost compact')+btn('Refuser','decide('+r.id+',3)','danger compact'):btn('Annuler','cancelReq('+r.id+')','compact')):'')+'</div>').join('')||'<p class="empty">Aucune demande pour ce filtre.</p>'
}
function calendar(){
 let y=month.getFullYear(),m=month.getMonth(),days=new Date(y,m+1,0).getDate(),html='<div class="card"><div class="spread"><h2>Mon calendrier</h2>'+icon('req')+'</div><div class="spread" style="margin-top:16px">'+btn('‹','shift(-1)','switch')+'<b style="text-transform:capitalize">'+month.toLocaleDateString('fr-FR',{month:'long',year:'numeric'})+'</b>'+btn('›','shift(1)','switch')+'</div><div class="calendar">'+[...'LMMJVSD'].map(x=>'<b>'+x+'</b>').join('')+'<span></span>'.repeat((month.getDay()+6)%7)
 for(let i=1;i<=days;i++){let d=new Date(y,m,i),s=iso(d),r=S.requests.find(x=>x.start<=s&&x.end>=s&&[1,2].includes(statuses.indexOf(x.status)));html+='<span title="'+(r?kinds[r.kind]+' • '+r.status:fr(s))+'" class="'+(s===today?'today ':'')+([0,6].includes(d.getDay())?'off':r?tone[statuses.indexOf(r.status)]:'')+'">'+i+'</span>'}
 return html+'</div><div class="legend">'+badge('Acceptée')+badge('En attente')+'</div></div>'
}
function shift(i){month.setMonth(month.getMonth()+i);render()}
function distribution(list){let n=list.length,a=list.filter(x=>x.kind===1).length;return '<div class="card"><h2>Répartition des demandes</h2><div class="row" style="margin-top:17px;gap:22px"><div class="ring" style="background:conic-gradient(#6155da '+100*a/(n||1)+'%,#4bc4ac 0)"><b>'+n+'</b></div><div><div><b style="color:#6155da">●</b> Congés · '+a+'</div><p><b style="color:#20a48a">●</b> Télétravail · '+(n-a)+'</p></div></div></div>'}
const createBtn=()=>btn(icon('plus')+' Nouvelle demande','newReq()')
function home(){return intro('Bonjour, '+String(S.user?.name??'').split(' ')[0]+' !','Voici votre espace personnel pour suivre vos congés et vos demandes.',createBtn())+stats(S.requests)+'<div class="grid"><div class="stack"><div class="hero"><svg viewBox="0 0 240 190" preserveAspectRatio="xMaxYMax slice"><circle cx="171" cy="72" r="40" fill="#ffcf92"/><path d="M0 170Q95 55 169 104T260 85V220H0" fill="#9180f2"/><path d="M-10 188Q85 150 116 121T260 107V220H0" fill="#b5a9ff"/><path d="M0 190Q108 182 159 139T250 137V220H0" fill="#7162e0"/><path d="M33 190Q165 178 255 127V213H30" fill="#38309c"/><path d="M91 55q7-5 13 0q4-8 13-7M127 22q5-3 9 0q4-6 10-5" fill="none" stroke="white" stroke-width="2"/></svg><div class="eyebrow">LUMEN • ASSISTANT RH</div><h2>Une question sur vos droits ?</h2><p>Consultez les règles de télétravail, les congés et les frais professionnels.</p>'+btn(icon('star')+' Ouvrir l’assistant',"location.hash='star'",'chip')+'</div><div class="card"><div class="spread"><h2>Dernières demandes</h2><a class="link" href="#req">Voir tout →</a></div>'+items(S.requests.slice(0,4))+'</div></div><div class="stack">'+calendar()+distribution(S.requests)+'</div></div>'}
function newReq(){popup('Nouvelle demande','<form onsubmit="preview(event)"><label>Type de demande<select name="kind"><option value="1">Congés payés</option><option value="2">Télétravail</option></select></label><div class="duo"><label>Début<input name="a" type="date" min="'+today+'" required></label><label>Fin incluse<input name="b" type="date" min="'+today+'" required></label></div><p>Les jours ouvrés sont calculés du lundi au vendredi, hors jours fériés du calendrier interne.</p><div class="actions"><button class="btn">Vérifier les dates →</button></div></form>')}
async function preview(e){e.preventDefault();let {kind,a,b}=Object.fromEntries(new FormData(e.target));if(b<a)return notify('La fin doit suivre le début.');let x=await api('question',{question:'Je demande '+(kind==1?'un congé':'un télétravail')+' du '+a+' au '+b});let token=x.token||x.draft?.token||x.pending_draft?.token;if(!token)return notify(x.reponse);confirmDraft({...x,token})}
function confirmDraft(x){popup('Vérifier ma demande','<div class="notice">'+esc(String(x.reponse??''))+'</div><p>La demande sera transmise au service RH pour validation.</p><div class="actions">'+btn('Annuler',"resolveDraft('"+x.token+"',false)",'chip')+btn('Confirmer',"resolveDraft('"+x.token+"',true)")+'</div>')}
async function resolveDraft(token,confirmer,chat=false){let buttons=[...document.querySelectorAll('#msgs .actions button,#modal .actions button')];buttons.forEach(b=>{b.disabled=true;b.textContent='En cours…'});try{let x=await api('question',{token,confirmer,thread:chat?thread:''});activeDraft=null;if($('modal').open)$('modal').close();await refresh();notify(String(x.reponse??''))}catch(err){buttons.forEach((b,i)=>{b.disabled=false;b.textContent=i===0?'Annuler':'Confirmer'});notify(err?.message??err??'Impossible de traiter la demande.')}}
function cancelReq(id){popup('Annuler la demande ?','<p>Cette action retirera la demande de la file de validation.</p><div class="actions">'+btn('Oui, annuler','cancelNow('+id+')')+'</div>')}
async function cancelNow(id){await api('cancel',{id});$('modal').close();await refresh()}
function requestsPage(){return intro('Mes demandes','Consultez vos références et suivez les décisions RH.',createBtn())+'<div class="grid"><div class="card"><div class="spread"><h2>Historique</h2><select onchange="filter=this.value;render()"><option value="">Tous les statuts</option>'+statuses.map(s=>'<option '+(s===filter?'selected':'')+'>'+s+'</option>').join('')+'</select></div>'+items(S.requests.filter(r=>!filter||r.status===filter),'user')+'</div>'+calendar()+'</div>'}
let useRag=false,archive=false;let activeDraft=null
function pickThread(id=''){thread=id||crypto.randomUUID();activeDraft=null;render()}
function chatPage(){
 let threads=[...new Map(S.history.map(h=>[h.thread,S.history.find(x=>x.thread===h.thread).question])).entries()].reverse()
 if(!thread)thread=threads[0]?.[0]||crypto.randomUUID()
 let msgs=S.history.filter(h=>h.thread===thread)
 if(!activeDraft&&msgs.length){try{let latest=JSON.parse(String(msgs[msgs.length-1].reply??'{}'));if(latest.draft?.token||latest.pending_draft?.token||latest.token)activeDraft=latest.draft?.token||latest.pending_draft?.token||latest.token}catch{}}
 return intro('Assistant RH','Les réponses s’appuient sur la politique interne et votre dossier.')+'<div class="layout"><div class="card">'+btn('+ Nouvelle discussion','pickThread()','ghost')+'<p class="fine">HISTORIQUE</p><div class="threadList">'+threads.map(([id,q])=>btn(esc(q),"pickThread('"+encodeURIComponent(id).replaceAll("'","%27")+"')",'thread '+(thread===id?'selected':''))).join('')+'</div></div><div class="card chat"><div class="spread wrap"><div class="row"><span class="bot">'+icon('star')+'</span><b>Lumen</b></div></div><div id="msgs" class="messages">'+(msgs.length?msgs.map(h=>{let r={};try{r=JSON.parse(String(h.reply??'{}'))}catch{};let sec=Number.isInteger(r.section_citee)?r.section_citee:0;let policy=Array.isArray(S.policy)?S.policy[sec-1]:'';let title=String(policy??'').split('\n')[0];return '<div class="row" style="justify-content:end"><div class="bubble mine">'+esc(h.question)+'</div><img class="avatar" src="/lina.png" alt="Moi"></div><div class="row"><span class="bot">'+icon('star')+'</span><div class="bubble">'+esc(r.reponse??r.reply??'')+(r.brut?'<details><summary>'+(r.rag?'RAG · BM25':'Direct')+(r.correction?' · corrigé':' · conservé')+'</summary>Choix initial · '+esc(r.brut)+'<br>'+esc((Array.isArray(r.passages)?r.passages:[]).join(' / '))+'</details>':'')+'<div class="sub">'+esc(String(r.mode??'Outil RH'))+(sec>0?' · <a class="link" href="#book/'+sec+'">§ '+esc(title)+'</a>':'')+'</div></div></div>'}).join(''):'<div class="empty"><span class="bot">'+icon('star')+'</span><h2>Comment puis-je vous aider ?</h2><p>Posez une question ou choisissez un exemple.</p></div>')+(activeDraft?'<div class="actions">'+btn('Annuler',"resolveDraft('"+activeDraft+"',false,true)",'chip')+btn('Confirmer',"resolveDraft('"+activeDraft+"',true,true)")+'</div>':'')+'</div><div class="suggest">'+['Mon solde ?','Quel plafond repas ?','Combien de jours de télétravail ?'].map(q=>btn(q,"ask('"+q+"')",'chip')).join('')+'</div><form class="row" id="ask" onsubmit="event.preventDefault();ask(this.elements.question.value)"><input required name="question" maxlength="600" placeholder="Écrivez votre question…"><button class="btn">'+icon('plane')+' Envoyer</button></form></div></div>'
}
async function ask(question){
 if(busy)return
 busy=true;let b=$('ask').querySelector('button');b.disabled=true;b.textContent='Recherche…'
 try{let r=await api('question',{thread,question,use_llm:!!S.groq_configured});activeDraft=r.token||r.draft?.token||r.pending_draft?.token||null;await refresh()}finally{busy=false;b.disabled=false;b.textContent='Envoyer'}
}
function policyPage(){return intro('Politique RH','Atelier Lumen • Version 1.0 • Personnel à temps plein')+'<input style="width:100%;padding:15px" placeholder="Rechercher une règle, un délai, un montant…" oninput="searchPolicy(this.value)">'+(Array.isArray(S.policy)?S.policy:[]).map((s,i)=>{let [title,...body]=String(s??'').trim().split('\n');return '<details class="card" '+((String(location.hash??'').split('/')[1]||1)==i+1?'open':'')+'><summary>'+esc(title)+'</summary>'+body.map(t=>'<p>'+esc(t)+'</p>').join('')+'</details>'}).join('')+'<p id="none"></p>'}
function searchPolicy(v){let norm=t=>t.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();let n=0;document.querySelectorAll('details').forEach(el=>{el.hidden=!norm(el.textContent).includes(norm(v));el.open=!!v&&!el.hidden;if(!el.hidden)n++});$('none').textContent=n?'':'Aucune section correspondante.'}
function render(){
 const rh=S.role==='admin',allowed=rh?['people','chart']:['home','star','req','book']
 page=String(location.hash??'').slice(1).split('/')[0]
 if(!allowed.includes(page)){page=allowed[0];history.replaceState(null,'','#'+page)}
 let profile='<div><b>'+esc(S.user.name)+'</b><br><span>'+esc(S.user.role)+'</span></div>'
 $('nav').innerHTML='<div class="brand"><i>'+icon('star',27)+'</i>Lumen</div><small>'+(rh?'ESPACE RH':'MON ESPACE')+'</small>'+allowed.map(k=>'<a class="'+(page===k?'on':'')+'" href="#'+k+'">'+icon(k)+menus[k]+'</a>').join('')+'<div class="sidefoot">'+profile+'</div>'
 $('topbar').innerHTML='<b>Atelier Lumen</b><div class="row"><span class="pill hide">'+(rh?'Responsable RH':'Salarié · E01')+'</span>'+btn('Se déconnecter','logout()','chip')+'</div>'
 $('view').innerHTML=(rh?{chart:scorePage,people:adminPage}:{home,star:chatPage,req:requestsPage,book:policyPage})[page]()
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
 if(S.role==='employee'&&!useLlm&&S.groq_configured)useLlm=true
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
