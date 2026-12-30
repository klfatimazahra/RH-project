let E=null,LS=null,evalPoll=null,selectedConfig='',evalLimit=3,failuresOnly=false,calBusy=false,evalBusy=false,langBusy=false,calFilter='all',intentFilter='all',evalStatus='all',matrixConfig='all'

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
 if(calBusy)return
 calBusy=true;render()
 try{await api('eval/calibrate',{});await loadEval();startEvalPolling();render()}
 catch(err){stopEvalPolling();render()}
}

async function runEvalMatrix(){
 if(evalBusy)return
 evalBusy=true;render()
 const cfg=$('evalCfg')?.value||''
 const lim=+($('evalLim')?.value||25)
 try{await api('eval/run',{config_id:cfg,limit:lim});await loadEval();startEvalPolling();render()}
 catch(err){stopEvalPolling();render()}
}

function scorePageLegacy(){
 if(!E){Promise.all([loadEval(),loadLangsmith()]).then(()=>render());return '<div class="card"><p>Chargement de l’espace d’évaluation…</p></div>'}
 const cal=E.calibration,runs=Object.values(E.experiments?.runs||{})
 const ls=LS||{status:E.langsmith_configured?'configured':'disabled',project:E.langsmith_project,project_url:'',tracing:false,datasets:{},error:null}
 const lsStatus=ls.status==='connected'?'Connecté':ls.status==='disabled'?'Désactivé':'Erreur'
 const ds25=ls.datasets?.dataset_25||{},ds5=ls.datasets?.calibration_5||{}
 const langsmithCard='<div class="card"><div class="spread wrap"><div><h2>LangSmith</h2><p class="fine">Statut : <b>'+esc(lsStatus)+'</b> · Projet : '+esc(ls.project||E.langsmith_project)+' · Tracing : '+(ls.tracing?'Actif':'Inactif')+'</p><p class="fine">Datasets : '+(ds25.count||0)+' questions · '+(ds5.count||0)+' calibration'+(ls.last_sync?' · Dernière synchronisation : '+esc(ls.last_sync):'')+'</p><p class="fine">'+(ds5.url?'<a href="'+esc(ds5.url)+'" target="_blank" rel="noopener">Dataset calibration_5</a>':'Dataset calibration_5 non synchronisé')+' · '+(ds25.url?'<a href="'+esc(ds25.url)+'" target="_blank" rel="noopener">Dataset dataset_25</a>':'Dataset dataset_25 non synchronisé')+'</p>'+(ls.error?'<p class="error">'+esc(ls.error)+'</p>':'')+'</div><div class="row wrap">'+(ls.project_url?'<a class="btn ghost" href="'+esc(ls.project_url)+'" target="_blank" rel="noopener">Ouvrir LangSmith</a>':'')+btn(langBusy?'Synchronisation…':'Synchroniser les datasets',"syncLangsmith('datasets')",'ghost')+btn(langBusy?'Synchronisation…':'Envoyer les résultats',"syncLangsmith('results')",'ghost')+'</div></div></div>'
 const statusBar='<div class="card"><div class="spread wrap"><div class="row wrap"><span class="pill">Juge : '+esc(E.judge_model)+'</span><span class="pill">Modèles : '+E.eval_models.map(esc).join(' · ')+'</span></div></div></div>'

 const calRows=(cal?cal.examples:E.calibration_cases).map(x=>{
  const hasRes=typeof x.judge_score!=='undefined'
  return '<tr><td>'+esc(x.case_type)+'</td><td>'+esc(x.question)+'</td><td>'+x.human_label+'</td><td>'+(hasRes?x.judge_score:'–')+'</td><td>'+(hasRes?(x.match?'<span class="badge green">Match</span>':'<span class="badge red">Mismatch</span>'):'–')+'</td><td class="fine" style="white-space:normal;word-break:break-word;min-width:220px">'+esc(hasRes?x.judge_reason:x.human_reason)+'</td></tr>'
 }).join('')
 const calRunning=calBusy||(E.eval_running&&E.eval_kind==='calibration')
 const calCard='<div class="card"><div class="spread wrap"><div><h2>Calibration du juge (5 exemples fixes)</h2><p class="fine">Accord humain / juge : '+(cal?'<b>'+cal.matches+' / '+cal.total+' ('+cal.agreement_pct+' %)</b>':'Non lancée')+'</p></div>'+btn(calRunning?'Calibration…':'Lancer la calibration','runCal()')+'</div><div style="overflow:auto"><table><tr><th>Type</th><th>Question</th><th>Humain</th><th>Juge</th><th>Accord</th><th>Justification</th></tr>'+calRows+'</table></div></div>'

 const cfgOpts='<option value="">Toutes les 4 configurations (2×2)</option>'+['v1','v2'].flatMap(v=>E.eval_models.map(m=>'<option value="'+v+'__'+m+'">'+v.toUpperCase()+' · '+esc(m)+'</option>')).join('')
 const expControls='<div class="row wrap"><select id="evalCfg">'+cfgOpts+'</select><select id="evalLim"><option value="3">3 questions (test rapide)</option><option value="25" selected>25 questions (complet)</option></select>'+btn((evalBusy||E.eval_running)?'Évaluation en cours…':'Lancer l’évaluation','runEvalMatrix()')+'</div>'
 const expRows=runs.map(r=>'<tr><td><b>'+esc(r.version.toUpperCase()+' · '+r.model)+'</b></td><td>'+r.intent_pct+' %</td><td>'+r.section_pct+' %</td><td>'+r.refusal_pct+' %</td><td>'+r.faithfulness_pct+' %</td><td>'+r.avg_ms+' ms</td><td>'+(r.langsmith_experiment?'<a href="'+esc(r.langsmith_experiment)+'" target="_blank" rel="noopener">Synchronisé</a>':'En local uniquement')+'</td><td>'+btn('Détails',"selectedConfig='"+esc(r.config_id)+"';render()",'link')+'</td></tr>').join('')
 const expCard='<div class="card"><div class="spread wrap"><div><h2>Expériences (2 prompts × 2 modèles)</h2>'+(E.eval_error?'<p class="error">'+esc(E.eval_error)+'</p>':'')+'</div>'+expControls+'</div>'+(runs.length?'<div style="overflow:auto"><table><tr><th>Configuration</th><th>Intention</th><th>Section</th><th>Refus</th><th>Fidélité</th><th>Latence moy.</th><th>LangSmith</th><th></th></tr>'+expRows+'</table></div>':'<p class="empty">Aucune expérience enregistrée pour le moment.</p>')+'</div>'

 let drillCard=''
 const activeRun=runs.find(r=>r.config_id===selectedConfig)
 if(activeRun){
  const items=(activeRun.details||[]).filter(d=>!failuresOnly||!(d.intent_ok&&d.refusal_ok&&d.faithfulness_ok&&(d.section_ok===null||d.section_ok===1)))
  drillCard='<div class="card"><div class="spread wrap"><h3>Détails : '+esc(activeRun.version.toUpperCase()+' · '+activeRun.model)+'</h3><label class="row"><input type="checkbox" '+(failuresOnly?'checked ':'')+'onchange="failuresOnly=this.checked;render()"> Échecs uniquement</label></div><div style="overflow:auto"><table><tr><th>Question</th><th>Intention</th><th>Section</th><th>Fidélité</th><th>Réponse</th><th>Raison juge</th></tr>'+items.map(d=>'<tr><td>'+esc(d.question)+'</td><td>'+(d.intent_ok?'✓':'✗')+' ('+esc(d.predicted_intent)+')</td><td>'+(d.section_ok===null?'–':d.section_ok?'✓':'✗')+'</td><td>'+(d.faithfulness_ok?'✓':'✗')+'</td><td class="fine">'+esc(d.answer)+'</td><td class="fine">'+esc(d.judge_reason)+'</td></tr>').join('')+'</table></div></div>'
 }

 return intro('Évaluation LangSmith & Groq','Calibration du juge et comparaison 2 prompts × 2 modèles.')+'<div class="stack">'+langsmithCard+statusBar+calCard+expCard+drillCard+'</div>'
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
 const calRows=calExamples.map(x=>'<details class="card"><summary><b>'+esc(x.case_type||x.id)+'</b> · '+esc(x.question)+' · '+(typeof x.judge_score!=='undefined'?(x.match?'<span class="badge green">Accord</span>':'<span class="badge red">Désaccord</span>'):'Non lancée')+'</summary><div class="stack"><p><b>Contexte :</b> '+esc(x.policy_context||'—')+'</p><p><b>Réponse :</b> '+esc(x.answer||'—')+'</p><p><b>Humain :</b> '+esc(x.human_label)+' · <b>Juge :</b> '+esc(x.judge_score??'—')+'</p><p><b>Justification humaine :</b> '+esc(x.human_reason||'—')+'</p><p><b>Justification juge :</b> '+esc(x.judge_reason||'—')+'</p>'+(x.langsmith_run_url?'<a href="'+esc(x.langsmith_run_url)+'" target="_blank" rel="noopener">Ouvrir le run LangSmith</a>':'')+'</div></details>').join('')
 const calLink=cal?.langsmith_experiment_url?'<a class="btn ghost" href="'+esc(cal.langsmith_experiment_url)+'" target="_blank" rel="noopener">Calibration LangSmith</a>':''
 const calCard='<div class="card"><div class="spread wrap"><div><h2>Calibration — 5 exemples fixes</h2><p class="fine">Accord : '+(cal?cal.matches+'/'+cal.total+' ('+cal.agreement_pct+' %)':'Non lancée')+' · Juge : '+esc(cal?.judge_model||E.judge_model)+'</p></div><div class="row wrap">'+btn(calBusy||E.eval_running?'Calibration en cours…':'Lancer la calibration','runCal()',calBusy||E.eval_running?'ghost':'btn')+'</div></div>'+calFilters+'<div class="stack">'+(calRows||'<p class="empty">Aucun exemple pour ce filtre.</p>')+'</div></div>'
 const allDetails=runs.flatMap(r=>(r.details||[]).map((d,i)=>({...d,config_id:r.config_id,config_label:r.version.toUpperCase()+' · '+r.model,number:i+1})))
 const questions=[...new Map(allDetails.map(d=>[d.question,d])).values()]
 const visible=questions.filter(q=>intentFilter==='all'||q.expected_intent===intentFilter).filter(q=>evalStatus==='all'||(evalStatus==='fail'?!((q.intent_ok&&q.refusal_ok&&q.faithfulness_ok&&(q.section_ok===null||q.section_ok===1))):((q.intent_ok&&q.refusal_ok&&q.faithfulness_ok&&(q.section_ok===null||q.section_ok===1)))))
 const configOptions='<option value="all">Toutes les configurations</option>'+runs.map(r=>'<option value="'+esc(r.config_id)+'" '+(matrixConfig===r.config_id?'selected':'')+'>'+esc(r.version.toUpperCase()+' · '+r.model)+'</option>').join('')
 const matrixRows=visible.map(q=>{const cells=runs.filter(r=>matrixConfig==='all'||r.config_id===matrixConfig).map(r=>{const d=(r.details||[]).find(x=>x.question===q.question);return d?'<td>'+scoreBadge(d.intent_ok&&d.refusal_ok&&d.faithfulness_ok&&(d.section_ok===null||d.section_ok===1))+' '+esc(r.version)+'</td>':'<td>—</td>'}).join('');return '<tr><td><details><summary>Q'+q.number+' · '+esc(q.question)+'</summary><div class="fine" style="white-space:normal;min-width:260px"><p><b>Attendu :</b> '+esc(q.expected_intent)+' · section '+esc(q.expected_section||'—')+'</p><p><b>Réponse :</b> '+esc(q.answer)+'</p><p>Intent '+scoreBadge(q.intent_ok)+' · Section '+(q.section_ok===null?'—':scoreBadge(q.section_ok))+' · Refus '+scoreBadge(q.refusal_ok)+' · Fidélité '+scoreBadge(q.faithfulness_ok)+'</p><p><b>Juge :</b> '+esc(q.judge_reason||'—')+'</p>'+(q.langsmith_run_url?'<a href="'+esc(q.langsmith_run_url)+'" target="_blank" rel="noopener">Ouvrir le run LangSmith</a>':'')+'</div></details></td>'+cells+'</tr>'}).join('')
 const matrixCard='<div class="card"><div class="spread wrap"><div><h2>Matrice dataset_25 — 25 questions</h2><p class="fine">Cliquez sur une question pour voir la réponse, les scores et la justification.</p></div><div class="row wrap">'+btn(evalBusy||E.eval_running?'Test en cours…':'Lancer le test des 25 questions','runEvalMatrix()',evalBusy||E.eval_running?'ghost':'btn')+'</div></div><div class="row wrap"><label>Intent <select onchange="intentFilter=this.value;render()"><option value="all">Toutes</option><option value="question">question</option><option value="action">action</option><option value="hors">hors-sujet</option></select></label><label>Statut <select onchange="evalStatus=this.value;render()"><option value="all">Toutes</option><option value="fail">Échecs uniquement</option><option value="ok">Réussites</option></select></label><label>Configuration <select onchange="matrixConfig=this.value;render()">'+configOptions+'</select></label></div><div style="overflow:auto"><table><tr><th>Question</th>'+runs.filter(r=>matrixConfig==='all'||r.config_id===matrixConfig).map(r=>'<th>'+esc(r.version+' · '+r.model)+'</th>').join('')+'</tr>'+matrixRows+'</table></div></div>'
 return intro('Évaluation LangSmith & Groq','Calibration, comparaison des configurations et inspection détaillée.')+'<div class="stack">'+langsmithCard+overview+calCard+matrixCard+'</div>'
}

async function adminCall(data={}){A=await api('admin',data);$('modal').close();await refresh()}
function adminPage(){
 return intro('Administration RH','Validation et gestion des collaborateurs')+stats(A.requests,true)+'<div class="stack"><div class="card"><h2>Demandes à traiter</h2>'+items(A.requests.filter(r=>r.status==='En attente'),'rh')+'</div><div class="card table"><div class="spread"><h2>Collaborateurs</h2>'+btn('+ Ajouter','employee()','ghost')+'</div><table><tr><th>Matricule</th><th>Nom</th><th>Poste</th><th>Solde</th><th></th></tr>'+A.employees.map((e,i)=>'<tr><td>'+e.id+'</td><td>'+esc(e.name)+(e.active?'':' · Inactif')+'</td><td>'+esc(e.role)+'</td><td>'+e.balance+' j</td><td>'+btn('Modifier','employee('+i+')','link')+'</td></tr>').join('')+'</table></div>'+distribution(A.requests)+'</div>'
}
function employee(i){let e=A.employees[i]||{id:'',active:1,balance:25};popup(e.id?'Modifier le profil':'Nouveau profil','<form onsubmit="event.preventDefault();adminCall({employee:{...Object.fromEntries(new FormData(this)),active:this.act.checked}})"><input type="hidden" name="id" value="'+e.id+'"><label>Nom complet<input required name="name" maxlength="50" value="'+esc(e.name)+'"></label><label>Poste<input required name="role" maxlength="45" value="'+esc(e.role)+'"></label><label>Solde disponible<input type="number" name="balance" min="0" max="365" required value="'+e.balance+'"></label><label class="row"><input type="checkbox" name="act" '+(e.active?'checked ':'')+(e.id==='E01'?'disabled':'')+'> Profil actif</label><button class="btn">Enregistrer</button></form>')}
function decide(id,i){popup('Confirmer la décision','<div class="notice">RH-'+String(id).padStart(3,'0')+' · '+statuses[i]+'</div><p>Les congés acceptés sont déduits du solde disponible.</p><div class="actions">'+btn('Valider','adminCall({id:'+id+',decision:statuses['+i+']})')+'</div>')}
