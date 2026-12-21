let E=null,evalPoll=null,selectedConfig='',evalLimit=3,failuresOnly=false,calBusy=false,evalBusy=false

async function loadEval(){
 E=await api('eval/state')
 return E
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

function scorePage(){
 if(!E){loadEval().then(()=>render());return '<div class="card"><p>Chargement de l’espace d’évaluation…</p></div>'}
 const cal=E.calibration,runs=Object.values(E.experiments?.runs||{})
 const statusBar='<div class="card"><div class="spread wrap"><div class="row wrap"><span class="pill">LangSmith : '+(E.langsmith_configured?'Actif ('+esc(E.langsmith_project)+')':'Mode local')+'</span><span class="pill">Juge : '+esc(E.judge_model)+'</span><span class="pill">Modèles : '+E.eval_models.map(esc).join(' · ')+'</span></div></div></div>'

 const calRows=(cal?cal.examples:E.calibration_cases).map(x=>{
  const hasRes=typeof x.judge_score!=='undefined'
  return '<tr><td>'+esc(x.case_type)+'</td><td>'+esc(x.question)+'</td><td>'+x.human_label+'</td><td>'+(hasRes?x.judge_score:'–')+'</td><td>'+(hasRes?(x.match?'<span class="badge green">Match</span>':'<span class="badge red">Mismatch</span>'):'–')+'</td><td class="fine" style="white-space:normal;word-break:break-word;min-width:220px">'+esc(hasRes?x.judge_reason:x.human_reason)+'</td></tr>'
 }).join('')
 const calRunning=calBusy||(E.eval_running&&E.eval_kind==='calibration')
 const calCard='<div class="card"><div class="spread wrap"><div><h2>Calibration du juge (5 exemples fixes)</h2><p class="fine">Accord humain / juge : '+(cal?'<b>'+cal.matches+' / '+cal.total+' ('+cal.agreement_pct+' %)</b>':'Non lancée')+'</p></div>'+btn(calRunning?'Calibration…':'Lancer la calibration','runCal()')+'</div><div style="overflow:auto"><table><tr><th>Type</th><th>Question</th><th>Humain</th><th>Juge</th><th>Accord</th><th>Justification</th></tr>'+calRows+'</table></div></div>'

 const cfgOpts='<option value="">Toutes les 4 configurations (2×2)</option>'+['v1','v2'].flatMap(v=>E.eval_models.map(m=>'<option value="'+v+'__'+m+'">'+v.toUpperCase()+' · '+esc(m)+'</option>')).join('')
 const expControls='<div class="row wrap"><select id="evalCfg">'+cfgOpts+'</select><select id="evalLim"><option value="3">3 questions (test rapide)</option><option value="25" selected>25 questions (complet)</option></select>'+btn((evalBusy||E.eval_running)?'Évaluation en cours…':'Lancer l’évaluation','runEvalMatrix()')+'</div>'
 const expRows=runs.map(r=>'<tr><td><b>'+esc(r.version.toUpperCase()+' · '+r.model)+'</b></td><td>'+r.intent_pct+' %</td><td>'+r.section_pct+' %</td><td>'+r.refusal_pct+' %</td><td>'+r.faithfulness_pct+' %</td><td>'+r.avg_ms+' ms</td><td>'+(r.langsmith_experiment?esc(r.langsmith_experiment):'Local')+'</td><td>'+btn('Détails',"selectedConfig='"+esc(r.config_id)+"';render()",'link')+'</td></tr>').join('')
 const expCard='<div class="card"><div class="spread wrap"><div><h2>Expériences (2 prompts × 2 modèles)</h2>'+(E.eval_error?'<p class="error">'+esc(E.eval_error)+'</p>':'')+'</div>'+expControls+'</div>'+(runs.length?'<div style="overflow:auto"><table><tr><th>Configuration</th><th>Intention</th><th>Section</th><th>Refus</th><th>Fidélité</th><th>Latence moy.</th><th>LangSmith</th><th></th></tr>'+expRows+'</table></div>':'<p class="empty">Aucune expérience enregistrée pour le moment.</p>')+'</div>'

 let drillCard=''
 const activeRun=runs.find(r=>r.config_id===selectedConfig)
 if(activeRun){
  const items=(activeRun.details||[]).filter(d=>!failuresOnly||!(d.intent_ok&&d.refusal_ok&&d.faithfulness_ok&&(d.section_ok===null||d.section_ok===1)))
  drillCard='<div class="card"><div class="spread wrap"><h3>Détails : '+esc(activeRun.version.toUpperCase()+' · '+activeRun.model)+'</h3><label class="row"><input type="checkbox" '+(failuresOnly?'checked ':'')+'onchange="failuresOnly=this.checked;render()"> Échecs uniquement</label></div><div style="overflow:auto"><table><tr><th>Question</th><th>Intention</th><th>Section</th><th>Fidélité</th><th>Réponse</th><th>Raison juge</th></tr>'+items.map(d=>'<tr><td>'+esc(d.question)+'</td><td>'+(d.intent_ok?'✓':'✗')+' ('+esc(d.predicted_intent)+')</td><td>'+(d.section_ok===null?'–':d.section_ok?'✓':'✗')+'</td><td>'+(d.faithfulness_ok?'✓':'✗')+'</td><td class="fine">'+esc(d.answer)+'</td><td class="fine">'+esc(d.judge_reason)+'</td></tr>').join('')+'</table></div></div>'
 }

 return intro('Évaluation LangSmith & Groq','Calibration du juge et comparaison 2 prompts × 2 modèles.')+'<div class="stack">'+statusBar+calCard+expCard+drillCard+'</div>'
}

async function adminCall(data={}){A=await api('admin',data);$('modal').close();await refresh()}
function adminPage(){
 return intro('Administration RH','Validation et gestion des collaborateurs')+stats(A.requests,true)+'<div class="stack"><div class="card"><h2>Demandes à traiter</h2>'+items(A.requests.filter(r=>r.status==='En attente'),'rh')+'</div><div class="card table"><div class="spread"><h2>Collaborateurs</h2>'+btn('+ Ajouter','employee()','ghost')+'</div><table><tr><th>Matricule</th><th>Nom</th><th>Poste</th><th>Solde</th><th></th></tr>'+A.employees.map((e,i)=>'<tr><td>'+e.id+'</td><td>'+esc(e.name)+(e.active?'':' · Inactif')+'</td><td>'+esc(e.role)+'</td><td>'+e.balance+' j</td><td>'+btn('Modifier','employee('+i+')','link')+'</td></tr>').join('')+'</table></div>'+distribution(A.requests)+'</div>'
}
function employee(i){let e=A.employees[i]||{id:'',active:1,balance:25};popup(e.id?'Modifier le profil':'Nouveau profil','<form onsubmit="event.preventDefault();adminCall({employee:{...Object.fromEntries(new FormData(this)),active:this.act.checked}})"><input type="hidden" name="id" value="'+e.id+'"><label>Nom complet<input required name="name" maxlength="50" value="'+esc(e.name)+'"></label><label>Poste<input required name="role" maxlength="45" value="'+esc(e.role)+'"></label><label>Solde disponible<input type="number" name="balance" min="0" max="365" required value="'+e.balance+'"></label><label class="row"><input type="checkbox" name="act" '+(e.active?'checked ':'')+(e.id==='E01'?'disabled':'')+'> Profil actif</label><button class="btn">Enregistrer</button></form>')}
function decide(id,i){popup('Confirmer la décision','<div class="notice">RH-'+String(id).padStart(3,'0')+' · '+statuses[i]+'</div><p>Les congés acceptés sont déduits du solde disponible.</p><div class="actions">'+btn('Valider','adminCall({id:'+id+',decision:statuses['+i+']})')+'</div>')}
