let E=null,LS=null,evalPoll=null,calBusy=false,evalBusy=false,langBusy=false,calFilter='all',intentFilter='all',evalStatus='all',matrixConfig='all'

async function loadEval(){
 E=await api('eval/state')
 return E
}

async function loadLangsmith(){
 const r=await fetch('/langsmith/status',{method:'GET',credentials:'same-origin'})
 LS=await r.json()
 return LS
}

async function syncLangsmith(kind){
 if(langBusy)return
 langBusy=true;render()
 try{await api(kind==='datasets'?'langsmith/sync-datasets':'langsmith/sync-results',{});await loadLangsmith();notify('Synchronisation LangSmith terminée.')}finally{langBusy=false;render()}
}

function stopEvalPolling(){
 if(evalPoll){clearInterval(evalPoll);evalPoll=null}
 calBusy=false;evalBusy=false
}

function startEvalPolling(){
 stopEvalPolling()
 const tick=async()=>{
  try{
   await loadEval()
   if(!E?.eval_running){stopEvalPolling();if(page==='chart')render();return}
   if(page==='chart')render()
  }catch(err){stopEvalPolling();if(page==='chart')render()}
 }
 tick()
 evalPoll=setInterval(tick,2500)
}

async function runCal(){
 if(calBusy||E?.eval_running)return
 calBusy=true;render()
 try{await api('eval/calibrate',{});await loadEval();startEvalPolling();render()}
 catch(err){stopEvalPolling();render();notify(err.message)}
}

async function runEvalMatrix(){
 if(evalBusy||E?.eval_running)return
 const configId=$('evalConfig')?.value||''
 evalBusy=true;render()
 try{await api('eval/run',{limit:25,config_id:configId});await loadEval();startEvalPolling();render()}
 catch(err){stopEvalPolling();render();notify(err.message)}
}


function metricBar(label,value,unit='%'){
 const numeric=Number(value)||0
 return '<div class="fine"><div class="spread"><span>'+esc(label)+'</span><b>'+numeric.toFixed(1)+' '+unit+'</b></div><div style="height:8px;background:var(--border);border-radius:5px;overflow:hidden"><div style="height:100%;width:'+Math.min(100,Math.max(0,numeric))+'%;background:var(--primary)"></div></div></div>'
}

function scoreBadge(ok){return ok?'<span class="badge green">✓</span>':'<span class="badge red">✗</span>'}

function scorePage(){
 if(!E){Promise.all([loadEval(),loadLangsmith()]).then(()=>render());return '<div class="card"><p>Chargement de l’espace d’évaluation…</p></div>'}
 const runs=Object.values(E.experiments?.runs||{}),cal=E.calibration
 const ls=LS||{status:E.langsmith_configured?'configured':'disabled',project:E.langsmith_project,project_url:'',tracing:false,datasets:{},error:null}
 const lsStatus=ls.status==='connected'?'Connecté':ls.status==='disabled'?'Désactivé':'Erreur'
 const ds25=ls.datasets?.dataset_25||{},ds5=ls.datasets?.calibration_5||{}
 const langsmithCard='<div class="card"><div class="spread wrap"><div><h2>LangSmith</h2><p class="fine">Statut : <b>'+esc(lsStatus)+'</b> · Projet : '+esc(ls.project||E.langsmith_project)+' · Tracing : '+(ls.tracing?'Actif':'Inactif')+'</p><p class="fine">Datasets : '+(ds25.count||0)+' questions · '+(ds5.count||0)+' calibration'+(ls.last_sync?' · Dernière synchronisation : '+esc(ls.last_sync):'')+'</p>'+(ls.error?'<p class="error">'+esc(ls.error)+'</p>':'')+'</div><div class="row wrap">'+(ls.project_url?'<a class="btn ghost" href="'+esc(ls.project_url)+'" target="_blank" rel="noopener">Ouvrir LangSmith</a>':'')+btn(langBusy?'Synchronisation…':'Synchroniser les datasets',"syncLangsmith('datasets')",'ghost')+btn(langBusy?'Synchronisation…':'Envoyer les résultats',"syncLangsmith('results')",'ghost')+'</div></div></div>'
 const overview='<div class="card"><h2>Vue d’ensemble des configurations</h2><div class="stack">'+runs.map(r=>'<div><div class="spread"><b>'+esc(r.version.toUpperCase()+' · '+r.model)+'</b><span class="fine">'+r.avg_ms+' ms</span></div><div class="viz-grid">'+metricBar('Intent',r.intent_pct)+metricBar('Section',r.section_pct)+metricBar('Refus',r.refusal_pct)+metricBar('Fidélité',r.faithfulness_pct)+'</div></div>').join('')+'</div></div>'
 const calExamples=(cal?.examples||E.calibration_cases||[]).filter(x=>calFilter==='all'||(calFilter==='match'?x.match:!x.match))
 const calFilters='<div class="row wrap">'+btn('Tous',"calFilter='all';render()",calFilter==='all'?'primary':'ghost')+btn('Accords',"calFilter='match';render()",calFilter==='match'?'primary':'ghost')+btn('Désaccords',"calFilter='mismatch';render()",calFilter==='mismatch'?'primary':'ghost')+'</div>'
 const calRows=calExamples.map(x=>'<details class="card"><summary><b>'+esc(x.case_type||x.id)+'</b> · '+esc(x.question)+' · '+(typeof x.judge_score!=='undefined'?(x.match?'<span class="badge green">Accord</span>':'<span class="badge red">Désaccord</span>'):'Non lancée')+'</summary><div class="stack"><p><b>Contexte :</b> '+esc(x.policy_context||'—')+'</p><p><b>Réponse :</b> '+esc(x.answer||'—')+'</p><p><b>Humain :</b> '+esc(x.human_label)+' · <b>Juge :</b> '+esc(x.judge_score??'—')+'</p><p><b>Justification humaine :</b> '+esc(x.human_reason||'—')+'</p><p><b>Justification juge :</b> '+esc(x.judge_reason||'—')+'</p>'+'</div></details>').join('')
 const calCard='<div class="card"><div class="spread wrap"><div><h2>Calibration — 5 exemples fixes</h2><p class="fine">Accord : '+(cal?cal.matches+'/'+cal.total+' ('+cal.agreement_pct+' %)':'Non lancée')+' · Juge : '+esc(cal?.judge_model||E.judge_model)+'</p></div>'+btn(calBusy?'Calibration…':'Lancer la calibration','runCal()')+'</div>'+calFilters+'<div class="stack">'+(calRows||'<p class="empty">Aucun exemple pour ce filtre.</p>')+'</div></div>'
 const allDetails=runs.flatMap(r=>(r.details||[]).map((d,i)=>({...d,config_id:r.config_id,config_label:r.version.toUpperCase()+' · '+r.model,number:i+1})))
 const questions=[...new Map(allDetails.map(d=>[d.question,d])).values()]
 const visible=questions.filter(q=>intentFilter==='all'||q.expected_intent===intentFilter).filter(q=>evalStatus==='all'||(evalStatus==='fail'?!((q.intent_ok&&q.refusal_ok&&q.faithfulness_ok&&(q.section_ok===null||q.section_ok===1))):((q.intent_ok&&q.refusal_ok&&q.faithfulness_ok&&(q.section_ok===null||q.section_ok===1)))))
 const configOptions='<option value="all">Toutes les configurations</option>'+runs.map(r=>'<option value="'+esc(r.config_id)+'" '+(matrixConfig===r.config_id?'selected':'')+'>'+esc(r.version.toUpperCase()+' · '+r.model)+'</option>').join('')
 const matrixRows=visible.map(q=>{const cells=runs.filter(r=>matrixConfig==='all'||r.config_id===matrixConfig).map(r=>{const d=(r.details||[]).find(x=>x.question===q.question);return d?'<td>'+scoreBadge(d.intent_ok&&d.refusal_ok&&d.faithfulness_ok&&(d.section_ok===null||d.section_ok===1))+' '+esc(r.version)+'</td>':'<td>—</td>'}).join('');return '<tr><td><details><summary>Q'+q.number+' · '+esc(q.question)+'</summary><div class="fine" style="white-space:normal;min-width:260px"><p><b>Attendu :</b> '+esc(q.expected_intent)+' · section '+esc(q.expected_section||'—')+'</p><p><b>Réponse :</b> '+esc(q.answer)+'</p><p>Intent '+scoreBadge(q.intent_ok)+' · Section '+(q.section_ok===null?'—':scoreBadge(q.section_ok))+' · Refus '+scoreBadge(q.refusal_ok)+' · Fidélité '+scoreBadge(q.faithfulness_ok)+'</p><p><b>Juge :</b> '+esc(q.judge_reason||'—')+'</p>'+'</div></details></td>'+cells+'</tr>'}).join('')
 const launchOptions=(E.eval_models||[]).flatMap(model=>[1,2].map(version=>
  '<option value="v'+version+'__'+esc(model)+'">V'+version+' · '+esc(model)+'</option>')).join('')
 const launch='<div class="row wrap"><label for="evalConfig" class="sr-only">Configuration à lancer</label><select id="evalConfig"><option value="">Toutes les configurations</option>'+launchOptions+'</select>'+btn(evalBusy?'Évaluation…':'Lancer le test (25 questions)','runEvalMatrix()')+'</div>'
 const matrixCard='<div class="card"><div class="spread wrap"><div><h2>Matrice dataset_25 — 25 questions</h2><p class="fine">Cliquez sur une question pour voir la réponse, les scores et la justification.</p></div>'+launch+'</div><div class="row wrap"><label>Intent <select onchange="intentFilter=this.value;render()"><option value="all">Toutes</option><option value="question">question</option><option value="action">action</option><option value="hors">hors-sujet</option></select></label><label>Statut <select onchange="evalStatus=this.value;render()"><option value="all">Toutes</option><option value="fail">Échecs uniquement</option><option value="ok">Réussites</option></select></label><label>Configuration <select onchange="matrixConfig=this.value;render()">'+configOptions+'</select></label></div><div style="overflow:auto"><table><tr><th>Question</th>'+runs.filter(r=>matrixConfig==='all'||r.config_id===matrixConfig).map(r=>'<th>'+esc(r.version+' · '+r.model)+'</th>').join('')+'</tr>'+matrixRows+'</table></div></div>'
 const historyRows=(E.history||[]).map(run=>'<li>'+esc(new Date(run.timestamp).toLocaleString('fr-FR'))+' · '+(run.kind==='calibration'?'Calibration':'Évaluation')+'</li>').join('')
 const historyCard='<div class="card"><h2>Historique des exécutions</h2>'+(historyRows?'<ul>'+historyRows+'</ul>':'<p class="empty">Aucune exécution enregistrée.</p>')+'</div>'
 const status=E.eval_error?'<p class="error">'+esc(E.eval_error)+'</p>':E.eval_running?'<p class="fine" role="status">Évaluation en cours…</p>':''
 return intro('Évaluation LangSmith & Groq','Calibration, comparaison des configurations et inspection détaillée.')+'<div class="stack">'+langsmithCard+status+overview+calCard+matrixCard+historyCard+'</div>'
}

async function adminCall(data={}){A=await api('admin',data);$('modal').close();await refresh()}
function adminPage(){
 const employees=A.employees
 const directory='<section class="card"><div class="spread wrap"><h2>Collaborateurs</h2>'+btn('+ Ajouter','employee()','ghost')+'</div><label>Rechercher un profil<input type="search" oninput="filterEmployees(this.value)" placeholder="Nom, matricule ou poste"></label><div class="table"><table><tr><th>Matricule</th><th>Nom</th><th>Poste</th><th>Solde</th><th></th></tr>'+
 employees.map((e,i)=>'<tr data-profile="'+esc([e.id,e.name,e.role].join(' '))+'"><td>'+esc(e.id)+'</td><td>'+esc(e.name)+(e.active?'':' · Inactif')+'</td><td>'+esc(e.role)+'</td><td>'+esc(e.balance)+' j</td><td>'+btn('Modifier','employee('+i+')','link')+'</td></tr>').join('')+'</table></div><p id="emptyProfiles" class="empty" hidden>Aucun profil trouvé.</p></section>'
 return intro('Administration RH','Suivez les demandes et gérez les profils.')+stats(A.requests,true)+
 '<div class="stack">'+requestPanel('adminRequests','Demandes',A.requests,'rh','En attente')+directory+'</div>'
}
function filterEmployees(value){
 const query=searchKey(value.trim())
 let found=false
 for(const row of document.querySelectorAll('[data-profile]')){
  row.hidden=!searchKey(row.dataset.profile).includes(query)
  if(!row.hidden)found=true
 }
 $('emptyProfiles').hidden=found
}
function employee(i){let e=A.employees[i]||{id:'',active:1,balance:25};popup(e.id?'Modifier le profil':'Nouveau profil','<form onsubmit="event.preventDefault();adminCall({employee:{...Object.fromEntries(new FormData(this)),active:this.act.checked}})"><input type="hidden" name="id" value="'+e.id+'"><label>Nom complet<input required name="name" maxlength="50" value="'+esc(e.name)+'"></label><label>Poste<input required name="role" maxlength="45" value="'+esc(e.role)+'"></label><label>Solde disponible<input type="number" name="balance" min="0" max="365" required value="'+e.balance+'"></label><label class="row"><input type="checkbox" name="act" '+(e.active?'checked ':'')+(e.id==='E01'?'disabled':'')+'> Profil actif</label><button class="btn">Enregistrer</button></form>')}
function decide(id,i){
 const request=A.requests.find(row=>row.id===id)
 if(!request)return
 const accept=i===2
 const summary=reference(id)+' · '+esc(request.name)+' · '+esc(kinds[request.kind])
 const impact=accept&&request.kind===1?'Le solde de congés sera débité de '+esc(request.days)+' jours.':''
 popup(accept?'Accepter la demande':'Refuser la demande','<div class="notice"><strong>'+summary+'</strong><p>'+esc(dateText(request))+' · '+esc(request.days)+' j</p></div>'+
 (impact?'<p>'+impact+'</p>':'')+'<div class="actions">'+btn(accept?'Accepter':'Refuser','adminCall({id:'+id+',decision:statuses['+i+']})',accept?'btn':'danger')+'</div>')
}
