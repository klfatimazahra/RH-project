let E=null,LS=null,evalPoll=null,calBusy=false,evalBusy=false,langBusy=false,calFilter='all',intentFilter='all',evalStatus='all',matrixConfig='all';

function _evalUI(){
 if(typeof window!=='undefined'){
  if(!window.__evalUI){
   window.__evalUI={
    calPoll:null,
    statePoll:null,
    evalConfig:'',
    evalLoading:false,
    evalLoadError:null,
    openMatrixQuestions:new Set(),
    visibleMatrixKeys:[]
   };
  }
  return window.__evalUI;
 }
 if(!_evalUI._fallback){
  _evalUI._fallback={
   calPoll:null,
   statePoll:null,
   evalConfig:'',
   evalLoading:false,
   evalLoadError:null,
   openMatrixQuestions:new Set(),
   visibleMatrixKeys:[]
  };
 }
 return _evalUI._fallback;
}

async function loadEval(){
 const res=await api('eval/state');
 if(!res||typeof res!=='object')throw new Error('Réponse invalide de eval/state.');
 E=res;
 _evalUI().evalLoadError=null;
 return E;
}

async function loadLangsmith(){
 try{
  const r=await fetch('/langsmith/status',{method:'GET',credentials:'same-origin'});
  if(!r.ok)throw new Error('HTTP '+r.status);
  LS=await r.json();
 }catch(err){
  LS={status:'error',project:E?.langsmith_project||'',project_url:'',tracing:false,datasets:{},error:err?.message||'Impossible de joindre LangSmith.'};
 }
 return LS;
}

async function syncLangsmith(kind){
 if(langBusy)return;
 langBusy=true;render();
 try{
  await api(kind==='datasets'?'langsmith/sync-datasets':'langsmith/sync-results',{});
  await loadLangsmith();
  notify('Synchronisation LangSmith terminée.');
 }catch(err){
  notify(err?.message||'Erreur lors de la synchronisation LangSmith.');
 }finally{
  langBusy=false;render();
 }
}

function normalizeVersion(v){
 const s=String(v??'').trim().toLowerCase();
 return /^\d+$/.test(s)?'v'+s:s;
}

function getRunningKind(state){
 if(!state)return '';
 if(state.cal_running&&state.matrix_running)return 'both';
 if(state.cal_running)return 'calibration';
 if(state.matrix_running)return 'eval';
 const kind=String(state.running_kind||state.eval_kind||state.active_job||state.job_kind||'').toLowerCase();
 if(kind.includes('cal'))return 'calibration';
 if(kind.includes('eval')||kind.includes('matrix')||kind.includes('run'))return 'eval';
 return '';
}

function isJobStillRunning(state,target){
 if(!state)return false;
 if(target==='calibration'&&typeof state.cal_running==='boolean')return state.cal_running;
 if(target==='eval'&&typeof state.matrix_running==='boolean')return state.matrix_running;
 const kind=getRunningKind(state);
 if(kind)return kind===target||kind==='both';
 return Boolean(state.eval_running);
}

function isCalRunning(){
 if(calBusy)return true;
 if(typeof E?.cal_running==='boolean')return E.cal_running;
 const kind=getRunningKind(E);
 return kind==='calibration'||kind==='both';
}

function isEvalRunning(){
 if(evalBusy)return true;
 if(typeof E?.matrix_running==='boolean')return E.matrix_running;
 const kind=getRunningKind(E);
 return kind==='eval'||kind==='both';
}

function stopStatePolling(){
 const ui=_evalUI();
 if(ui.statePoll){clearInterval(ui.statePoll);ui.statePoll=null;}
}

function stopCalPolling(){
 const ui=_evalUI();
 if(ui.calPoll){clearInterval(ui.calPoll);ui.calPoll=null;}
 calBusy=false;
}

function stopEvalPolling(){
 if(evalPoll){clearInterval(evalPoll);evalPoll=null;}
 evalBusy=false;
}

function startStatePolling(){
 const ui=_evalUI();
 if(ui.calPoll||evalPoll)return;
 stopStatePolling();
 ui.statePoll=setInterval(async()=>{
  try{
   await loadEval();
   if(!(E?.eval_running||E?.cal_running||E?.matrix_running)){
    stopStatePolling();
    if(page==='chart')render();
    return;
   }
   if(page==='chart')render();
  }catch(err){
   stopStatePolling();
   if(page==='chart')render();
  }
 },2500);
}

function startCalPolling(){
 const ui=_evalUI();
 stopStatePolling();
 if(ui.calPoll){clearInterval(ui.calPoll);ui.calPoll=null;}
 calBusy=true;
 ui.calPoll=setInterval(async()=>{
  try{
   await loadEval();
   if(!isJobStillRunning(E,'calibration')){
    stopCalPolling();
    if(page==='chart')render();
    return;
   }
   if(page==='chart')render();
  }catch(err){
   stopCalPolling();
   if(page==='chart')render();
  }
 },2500);
}

function startEvalPolling(){
 stopStatePolling();
 if(evalPoll){clearInterval(evalPoll);evalPoll=null;}
 evalBusy=true;
 evalPoll=setInterval(async()=>{
  try{
   await loadEval();
   if(!isJobStillRunning(E,'eval')){
    stopEvalPolling();
    if(page==='chart')render();
    return;
   }
   if(page==='chart')render();
  }catch(err){
   stopEvalPolling();
   if(page==='chart')render();
  }
 },2500);
}

async function runCal(){
 if(isCalRunning())return;
 calBusy=true;render();
 try{
  await api('eval/calibrate',{});
  await loadEval();
  if(isJobStillRunning(E,'calibration'))startCalPolling();
  else stopCalPolling();
  render();
 }catch(err){
  stopCalPolling();
  render();
  notify(err?.message||'Erreur lors de la calibration.');
 }
}

async function runEvalMatrix(){
 if(isEvalRunning())return;
 const ui=_evalUI();
 const configId=$('evalConfig')?$('evalConfig').value:ui.evalConfig;
 ui.evalConfig=configId;
 evalBusy=true;render();
 try{
  await api('eval/run',{limit:25,config_id:configId});
  await loadEval();
  if(isJobStillRunning(E,'eval'))startEvalPolling();
  else stopEvalPolling();
  render();
 }catch(err){
  stopEvalPolling();
  render();
  notify(err?.message||'Erreur lors du lancement de l’évaluation.');
 }
}

function retryLoadEval(){
 const ui=_evalUI();
 ui.evalLoadError=null;
 E=null;
 ui.evalLoading=false;
 render();
}

function metricBar(label,value,unit='%'){
 const numeric=Number(value)||0;
 return '<div class="fine"><div class="spread"><span>'+esc(label)+'</span><b>'+numeric.toFixed(1)+' '+unit+'</b></div><div style="height:8px;background:var(--border);border-radius:5px;overflow:hidden"><div style="height:100%;width:'+Math.min(100,Math.max(0,numeric))+'%;background:var(--primary)"></div></div></div>';
}

function isBoolOk(v){
 return v===true||v===1||v==='1'||v==='true';
}

function scoreBadge(ok){
 return isBoolOk(ok)?'<span class="badge green">✓</span>':'<span class="badge red">✗</span>';
}

function isSectionApplicable(d){
 return d!==null&&d!==undefined&&d.section_ok!==null&&d.section_ok!==undefined;
}

function isEvalPass(d){
 if(!d)return false;
 const sectionOk=!isSectionApplicable(d)||isBoolOk(d.section_ok);
 return isBoolOk(d.intent_ok)&&isBoolOk(d.refusal_ok)&&isBoolOk(d.faithfulness_ok)&&sectionOk;
}

function formatConfigLabel(r){
 const ver=String(r?.version||'').toUpperCase();
 const model=String(r?.model||r?.config_id||'Modèle');
 return ver?ver+' · '+model:model;
}

function questionKey(d){
 const raw=String(d?.question||'').trim().replace(/\s+/g,' ').toLowerCase();
 return raw||String(d?.id??d?.question_id??'');
}

function matchesIntentFilter(q){
 if(intentFilter==='all')return true;
 const exp=String(q.expected_intent||'').trim().toLowerCase();
 if(intentFilter==='hors')return exp==='hors'||exp==='hors-sujet'||exp==='hors_sujet'||exp.startsWith('hors');
 return exp===intentFilter;
}

function normalizeEvalConfigs(state){
 const rawEntries=Object.entries(state?.experiments?.runs||{});
 const configs=rawEntries.map(([key,r])=>{
  const item=r||{};
  const config_id=String(item.config_id||key);
  const parts=config_id.includes('__')?config_id.split('__'):[];
  const rawVersion=item.version!==undefined&&item.version!==null?item.version:(parts.length>1?parts[0]:'');
  const version=normalizeVersion(rawVersion);
  const model=item.model!==undefined&&item.model!==null?String(item.model):(parts.length>1?parts.slice(1).join('__'):config_id);
  return {
   ...item,
   config_id,
   version,
   model,
   details:Array.isArray(item.details)?item.details:[],
   missing:false
  };
 });

 const evalModels=Array.isArray(state?.eval_models)?state.eval_models:[];
 const usesVersionPrefix=configs.some(c=>/^v\d+__/i.test(c.config_id));
 for(const rawModel of evalModels){
  const model=String(rawModel);
  if(configs.length>0&&!usesVersionPrefix){
   if(!configs.some(c=>c.model===model)){
    configs.push({config_id:model,version:'',model,details:[],missing:true});
   }
   continue;
  }
  for(const version of [1,2]){
   const ver='v'+version;
   const cid=ver+'__'+model;
   if(!configs.some(c=>c.config_id===cid||(c.version===ver&&c.model===model))){
    configs.push({config_id:cid,version:ver,model,details:[],missing:true});
   }
  }
 }

 const modelOrder=new Map(evalModels.map((m,i)=>[String(m),i]));
 configs.sort((a,b)=>{
  const ma=modelOrder.has(a.model)?modelOrder.get(a.model):999;
  const mb=modelOrder.has(b.model)?modelOrder.get(b.model):999;
  if(ma!==mb)return ma-mb;
  const mCmp=String(a.model).localeCompare(String(b.model));
  if(mCmp!==0)return mCmp;
  return String(a.version).localeCompare(String(b.version));
 });
 return configs;
}

function buildMatrixQuestions(configs,state){
 const map=new Map();
 const upsert=(d,configId)=>{
  const key=questionKey(d);
  if(!key)return;
  if(!map.has(key)){
   map.set(key,{
    key,
    id:d?.id??d?.question_id??null,
    number:map.size+1,
    question:String(d?.question||key),
    expected_intent:d?.expected_intent||'',
    expected_section:d?.expected_section||'',
    byConfig:{}
   });
  }
  const entry=map.get(key);
  if(!entry.expected_intent&&d?.expected_intent)entry.expected_intent=d.expected_intent;
  if(!entry.expected_section&&d?.expected_section)entry.expected_section=d.expected_section;
  if(configId)entry.byConfig[configId]=d;
 };

 if(Array.isArray(state?.dataset_25)){
  for(const item of state.dataset_25){
   if(item&&item.question)upsert(item,null);
  }
 }
 for(const cfg of configs){
  for(const d of cfg.details){
   upsert(d,cfg.config_id);
  }
 }
 return [...map.values()];
}

function toggleMatrixQuestion(index){
 const ui=_evalUI();
 const key=ui.visibleMatrixKeys[index];
 if(!key)return;
 if(ui.openMatrixQuestions.has(key))ui.openMatrixQuestions.delete(key);
 else ui.openMatrixQuestions.add(key);
 render();
}

function toggleAllMatrixQuestions(open){
 const ui=_evalUI();
 if(open){
  for(const key of ui.visibleMatrixKeys)ui.openMatrixQuestions.add(key);
 }else{
  ui.openMatrixQuestions.clear();
 }
 render();
}

function miniMetric(code,val){
 if(val===null||val===undefined)return '<span style="opacity:.6">'+esc(code)+'—</span>';
 return isBoolOk(val)?'<span class="badge green">'+esc(code)+'✓</span>':'<span class="badge red">'+esc(code)+'✗</span>';
}

function renderModelDetailCard(config,d){
 const label=formatConfigLabel(config);
 const header='<div class="spread wrap" style="margin-bottom:6px"><b>'+esc(label)+'</b>'+(d?scoreBadge(isEvalPass(d)):'<span class="fine">Non exécutée</span>')+'</div>';
 if(!d){
  return '<div style="border:1px solid var(--border);border-radius:8px;padding:10px;white-space:normal">'+header+'<p class="fine" style="margin:0">Aucune donnée enregistrée pour cette question.</p></div>';
 }
 const ms=d.latency_ms??d.elapsed_ms??d.ms;
 const secHtml=isSectionApplicable(d)?scoreBadge(d.section_ok):'—';
 return '<div style="border:1px solid var(--border);border-radius:8px;padding:10px;white-space:normal">'+
  header+
  (ms!=null?'<p class="fine" style="margin:0 0 6px">Latence : <b>'+esc(ms)+' ms</b></p>':'')+
  '<p class="fine" style="margin:0 0 6px"><b>Réponse :</b> '+esc(d.answer||'—')+'</p>'+
  '<p class="fine" style="margin:0 0 6px">Intent '+scoreBadge(d.intent_ok)+' · Section '+secHtml+' · Refus '+scoreBadge(d.refusal_ok)+' · Fidélité '+scoreBadge(d.faithfulness_ok)+'</p>'+
  '<p class="fine" style="margin:0"><b>Juge :</b> '+esc(d.judge_reason||'—')+'</p>'+
 '</div>';
}

function scorePage(){
 const ui=_evalUI();
 if(ui.evalLoadError&&!E){
  return '<div class="card"><p class="error">'+esc(ui.evalLoadError)+'</p>'+btn('Réessayer','retryLoadEval()','ghost')+'</div>';
 }
 if(!E){
  if(!ui.evalLoading){
   ui.evalLoading=true;
   Promise.allSettled([loadEval(),loadLangsmith()]).then(results=>{
    ui.evalLoading=false;
    if(results[0].status==='rejected'){
     ui.evalLoadError=results[0].reason?.message||'Erreur lors du chargement des évaluations.';
    }else if(E?.eval_running||E?.cal_running||E?.matrix_running){
     if(isCalRunning()&&!ui.calPoll)startCalPolling();
     if(isEvalRunning()&&!evalPoll)startEvalPolling();
     if(!ui.calPoll&&!evalPoll&&!ui.statePoll)startStatePolling();
    }
    render();
   });
  }
  return '<div class="card"><p>Chargement de l’espace d’évaluation…</p></div>';
 }

 const configs=normalizeEvalConfigs(E),cal=E.calibration;
 if(matrixConfig!=='all'&&!configs.some(c=>c.config_id===matrixConfig))matrixConfig='all';
 const visibleConfigs=matrixConfig==='all'?configs:configs.filter(c=>c.config_id===matrixConfig);

 const ls=LS||{status:E.langsmith_configured?'configured':'disabled',project:E.langsmith_project,project_url:'',tracing:false,datasets:{},error:null};
 const lsStatus=ls.status==='connected'?'Connecté':ls.status==='disabled'?'Désactivé':'Erreur';
 const ds25=ls.datasets?.dataset_25||{},ds5=ls.datasets?.calibration_5||{};
 const langsmithCard='<div class="card"><div class="spread wrap"><div><h2>LangSmith</h2><p class="fine">Statut : <b>'+esc(lsStatus)+'</b> · Projet : '+esc(ls.project||E.langsmith_project||'—')+' · Tracing : '+(ls.tracing?'Actif':'Inactif')+'</p><p class="fine">Datasets : '+(ds25.count||0)+' questions · '+(ds5.count||0)+' calibration'+(ls.last_sync?' · Dernière synchronisation : '+esc(ls.last_sync):'')+'</p>'+(ls.error?'<p class="error">'+esc(ls.error)+'</p>':'')+'</div><div class="row wrap">'+(ls.project_url?'<a class="btn ghost" href="'+esc(ls.project_url)+'" target="_blank" rel="noopener">Ouvrir LangSmith</a>':'')+btn(langBusy?'Synchronisation…':'Synchroniser les datasets',"syncLangsmith('datasets')",'ghost')+btn(langBusy?'Synchronisation…':'Envoyer les résultats',"syncLangsmith('results')",'ghost')+'</div></div></div>';

 const overviewBody=configs.map(r=>{
  const label=formatConfigLabel(r);
  if(r.missing){
   return '<div><div class="spread"><b>'+esc(label)+'</b><span class="fine">Non exécutée</span></div><p class="fine">Lancez le test (25 questions) pour remplir cette configuration.</p></div>';
  }
  const passed=r.details.filter(isEvalPass).length;
  const msText=r.avg_ms!=null?esc(r.avg_ms)+' ms':'—';
  const countText=r.details.length?passed+'/'+r.details.length+' réussites · ':'';
  return '<div><div class="spread"><b>'+esc(label)+'</b><span class="fine">'+countText+msText+'</span></div><div class="viz-grid">'+metricBar('Intent',r.intent_pct)+metricBar('Section',r.section_pct)+metricBar('Refus',r.refusal_pct)+metricBar('Fidélité',r.faithfulness_pct)+'</div></div>';
 }).join('');
 const overview='<div class="card"><h2>Vue d’ensemble des configurations ('+configs.length+')</h2><div class="stack">'+(overviewBody||'<p class="empty">Aucune configuration disponible.</p>')+'</div></div>';

 const calRunning=isCalRunning();
 const evalRunning=isEvalRunning();

 const calExamples=(cal?.examples||E.calibration_cases||[]).filter(x=>{
  if(calFilter==='all')return true;
  if(calFilter==='match')return isBoolOk(x.match);
  return typeof x.judge_score!=='undefined'&&x.judge_score!==null&&!isBoolOk(x.match);
 });
 const calFilters='<div class="row wrap">'+btn('Tous',"calFilter='all';render()",calFilter==='all'?'primary':'ghost')+btn('Accords',"calFilter='match';render()",calFilter==='match'?'primary':'ghost')+btn('Désaccords',"calFilter='mismatch';render()",calFilter==='mismatch'?'primary':'ghost')+'</div>';
 const calRows=calExamples.map(x=>{
  const judged=typeof x.judge_score!=='undefined'&&x.judge_score!==null;
  const badge=judged?(isBoolOk(x.match)?'<span class="badge green">Accord</span>':'<span class="badge red">Désaccord</span>'):'Non lancée';
  return '<details class="card"><summary><b>'+esc(x.case_type||x.id)+'</b> · '+esc(x.question)+' · '+badge+'</summary><div class="stack"><p><b>Contexte :</b> '+esc(x.policy_context||'—')+'</p><p><b>Réponse :</b> '+esc(x.answer||'—')+'</p><p><b>Humain :</b> '+esc(x.human_label??'—')+' · <b>Juge :</b> '+esc(x.judge_score??'—')+'</p><p><b>Justification humaine :</b> '+esc(x.human_reason||'—')+'</p><p><b>Justification juge :</b> '+esc(x.judge_reason||'—')+'</p></div></details>';
 }).join('');
 const calCard='<div class="card"><div class="spread wrap"><div><h2>Calibration — 5 exemples fixes</h2><p class="fine">Accord : '+(cal?cal.matches+'/'+cal.total+' ('+cal.agreement_pct+' %)':'Non lancée')+' · Juge : '+esc(cal?.judge_model||E.judge_model||'—')+'</p></div>'+btn(calRunning?'Calibration…':'Lancer la calibration','runCal()')+'</div>'+calFilters+'<div class="stack">'+(calRows||'<p class="empty">Aucun exemple pour ce filtre.</p>')+'</div></div>';

 const questions=buildMatrixQuestions(configs,E);
 const visible=questions
  .filter(matchesIntentFilter)
  .filter(q=>{
   if(evalStatus==='all')return true;
   const results=visibleConfigs.map(c=>q.byConfig[c.config_id]).filter(Boolean);
   if(!results.length)return false;
   return evalStatus==='fail'?results.some(d=>!isEvalPass(d)):results.every(isEvalPass);
  });
 ui.visibleMatrixKeys=visible.map(q=>q.key);

 const configOptions='<option value="all"'+(matrixConfig==='all'?' selected':'')+'>Toutes les configurations ('+configs.length+')</option>'+configs.map(r=>'<option value="'+esc(r.config_id)+'"'+(matrixConfig===r.config_id?' selected':'')+'>'+esc(formatConfigLabel(r))+(r.missing?' (non exécutée)':'')+'</option>').join('');
 const colCount=visibleConfigs.length+1;
 const thModels=visibleConfigs.map(r=>{
  const passed=r.details.filter(isEvalPass).length;
  const meta=r.missing?'Non exécutée':(r.details.length?passed+'/'+r.details.length+(r.avg_ms!=null?' · '+esc(r.avg_ms)+' ms':''):'—');
  return '<th style="min-width:136px"><div>'+esc(formatConfigLabel(r))+'</div><div class="fine" style="font-weight:400">'+meta+'</div></th>';
 }).join('');

 const matrixRows=visible.length?visible.map((q,qIdx)=>{
  const isOpen=ui.openMatrixQuestions.has(q.key);
  const cells=visibleConfigs.map(r=>{
   const d=q.byConfig[r.config_id];
   if(!d)return '<td style="text-align:center;vertical-align:top"><span class="fine">'+(r.missing?'Non lancée':'—')+'</span></td>';
   const ok=isEvalPass(d);
   const ms=d.latency_ms??d.elapsed_ms??d.ms;
   return '<td style="vertical-align:top;min-width:136px">'+
    '<button type="button" class="btn link" style="padding:2px 0;text-align:left;width:100%" onclick="toggleMatrixQuestion('+qIdx+')" aria-expanded="'+(isOpen?'true':'false')+'">'+
     '<span style="display:block">'+scoreBadge(ok)+(ms!=null?' <span class="fine">'+esc(ms)+' ms</span>':'')+'</span>'+
     '<span class="fine" style="display:flex;flex-wrap:wrap;gap:4px;margin-top:4px">'+
      miniMetric('I',d.intent_ok)+
      miniMetric('S',isSectionApplicable(d)?d.section_ok:null)+
      miniMetric('R',d.refusal_ok)+
      miniMetric('F',d.faithfulness_ok)+
     '</span>'+
    '</button></td>';
  }).join('');

  const summaryRow='<tr><td style="vertical-align:top;min-width:260px">'+
   '<button type="button" class="btn link" style="padding:2px 0;text-align:left;white-space:normal" onclick="toggleMatrixQuestion('+qIdx+')" aria-expanded="'+(isOpen?'true':'false')+'">'+
    '<b>'+(isOpen?'▾ ':'▸ ')+'Q'+q.number+'</b> · '+esc(q.question)+
   '</button>'+
   '<div class="fine" style="margin-top:4px">Attendu : <b>'+esc(q.expected_intent||'—')+'</b>'+(q.expected_section?' · section '+esc(q.expected_section):'')+'</div>'+
  '</td>'+cells+'</tr>';

  if(!isOpen)return summaryRow;
  const detailCards=visibleConfigs.map(r=>renderModelDetailCard(r,q.byConfig[r.config_id])).join('');
  const detailRow='<tr><td colspan="'+colCount+'" style="padding:12px;border-bottom:1px solid var(--border)">'+
   '<div class="fine" style="margin-bottom:8px"><b>Q'+q.number+' · Comparaison des '+visibleConfigs.length+' modèle'+(visibleConfigs.length>1?'s':'')+'</b> — Attendu : <b>'+esc(q.expected_intent||'—')+'</b> · section <b>'+esc(q.expected_section||'—')+'</b></div>'+
   '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px">'+detailCards+'</div>'+
  '</td></tr>';
  return summaryRow+detailRow;
 }).join(''):'<tr><td colspan="'+colCount+'" class="empty">Aucune question ne correspond aux filtres sélectionnés.</td></tr>';

 const launchConfigList=configs.map(c=>({id:c.config_id,label:formatConfigLabel(c)}));
 if(ui.evalConfig&&!launchConfigList.some(c=>c.id===ui.evalConfig))ui.evalConfig='';
 const launchOptions=launchConfigList.map(c=>'<option value="'+esc(c.id)+'"'+(ui.evalConfig===c.id?' selected':'')+'>'+esc(c.label)+'</option>').join('');
 const launch='<div class="row wrap"><label for="evalConfig" class="sr-only">Configuration à lancer</label><select id="evalConfig" onchange="_evalUI().evalConfig=this.value"><option value=""'+(ui.evalConfig===''?' selected':'')+'>Toutes les configurations</option>'+launchOptions+'</select>'+btn(evalRunning?'Évaluation…':'Lancer le test (25 questions)','runEvalMatrix()')+'</div>';

 const matrixCard='<div class="card"><div class="spread wrap"><div><h2>Matrice dataset_25 — '+questions.length+' question'+(questions.length>1?'s':'')+'</h2><p class="fine">'+visible.length+' / '+questions.length+' affichées · '+visibleConfigs.length+' configuration'+(visibleConfigs.length>1?'s':'')+'. Cliquez sur une question ou une cellule pour comparer tous les modèles (I=Intent, S=Section, R=Refus, F=Fidélité).</p></div>'+launch+'</div><div class="spread wrap"><div class="row wrap"><label>Intent <select onchange="intentFilter=this.value;render()"><option value="all"'+(intentFilter==='all'?' selected':'')+'>Toutes</option><option value="question"'+(intentFilter==='question'?' selected':'')+'>question</option><option value="action"'+(intentFilter==='action'?' selected':'')+'>action</option><option value="hors"'+(intentFilter==='hors'?' selected':'')+'>hors-sujet</option></select></label><label>Statut <select onchange="evalStatus=this.value;render()"><option value="all"'+(evalStatus==='all'?' selected':'')+'>Toutes</option><option value="fail"'+(evalStatus==='fail'?' selected':'')+'>Échecs (au moins 1 modèle)</option><option value="ok"'+(evalStatus==='ok'?' selected':'')+'>Réussites (tous les modèles)</option></select></label><label>Configuration <select onchange="matrixConfig=this.value;render()">'+configOptions+'</select></label></div><div class="row wrap">'+btn('Tout déplier','toggleAllMatrixQuestions(true)','ghost')+btn('Tout replier','toggleAllMatrixQuestions(false)','ghost')+'</div></div>'+(visibleConfigs.length?'<div style="overflow:auto"><table><thead><tr><th>Question</th>'+thModels+'</tr></thead><tbody>'+matrixRows+'</tbody></table></div>':'<p class="empty">Aucune configuration d’évaluation disponible.</p>')+'</div>';

 const historyRows=(E.history||[]).map(run=>{
  const dt=run.timestamp?new Date(run.timestamp):null;
  const ts=dt&&!isNaN(dt.getTime())?dt.toLocaleString('fr-FR'):(run.timestamp||'—');
  const label=run.kind==='calibration'?'Calibration':'Évaluation';
  const cfg=run.config_id?' · '+esc(run.config_id):'';
  return '<li>'+esc(ts)+' · '+label+cfg+'</li>';
 }).join('');
 const historyCard='<div class="card"><h2>Historique des exécutions</h2>'+(historyRows?'<ul>'+historyRows+'</ul>':'<p class="empty">Aucune exécution enregistrée.</p>')+'</div>';
 const status=E.eval_error?'<p class="error">'+esc(E.eval_error)+'</p>':
  (calRunning&&evalRunning?'<p class="fine" role="status">Calibration et évaluation en cours…</p>':
   calRunning?'<p class="fine" role="status">Calibration en cours…</p>':
   evalRunning?'<p class="fine" role="status">Évaluation (25 questions) en cours…</p>':
   E.eval_running?'<p class="fine" role="status">Tâche en cours…</p>':'');
 return intro('Évaluation LangSmith & Groq','Calibration, comparaison des configurations et inspection détaillée.')+'<div class="stack">'+langsmithCard+status+overview+calCard+matrixCard+historyCard+'</div>';
}

async function adminCall(data={}){A=await api('admin',data);$('modal').close();await refresh();}
function adminPage(){
 const employees=A.employees;
 const directory='<section class="card"><div class="spread wrap"><h2>Collaborateurs</h2>'+btn('+ Ajouter','employee()','ghost')+'</div><label>Rechercher un profil<input type="search" oninput="filterEmployees(this.value)" placeholder="Nom, matricule ou poste"></label><div class="table"><table><tr><th>Matricule</th><th>Nom</th><th>Poste</th><th>Solde</th><th></th></tr>'+
 employees.map((e,i)=>'<tr data-profile="'+esc([e.id,e.name,e.role].join(' '))+'"><td>'+esc(e.id)+'</td><td>'+esc(e.name)+(e.active?'':' · Inactif')+'</td><td>'+esc(e.role)+'</td><td>'+esc(e.balance)+' j</td><td>'+btn('Modifier','employee('+i+')','link')+'</td></tr>').join('')+'</table></div><p id="emptyProfiles" class="empty" hidden>Aucun profil trouvé.</p></section>';
 return intro('Administration RH','Suivez les demandes et gérez les profils.')+stats(A.requests,true)+
 '<div class="stack">'+requestPanel('adminRequests','Demandes',A.requests,'rh','En attente')+directory+'</div>';
}
function filterEmployees(value){
 const query=searchKey(value.trim());
 let found=false;
 for(const row of document.querySelectorAll('[data-profile]')){
  row.hidden=!searchKey(row.dataset.profile).includes(query);
  if(!row.hidden)found=true;
 }
 $('emptyProfiles').hidden=found;
}
function employee(i){
 let e=A.employees[i]||{id:'',name:'',role:'',active:1,balance:25};
 popup(e.id?'Modifier le profil':'Nouveau profil','<form onsubmit="event.preventDefault();adminCall({employee:{...Object.fromEntries(new FormData(this)),active:this.act.checked}})"><input type="hidden" name="id" value="'+esc(e.id||'')+'"><label>Nom complet<input required name="name" maxlength="50" value="'+esc(e.name||'')+'"></label><label>Poste<input required name="role" maxlength="45" value="'+esc(e.role||'')+'"></label><label>Solde disponible<input type="number" name="balance" min="0" max="365" required value="'+esc(e.balance??25)+'"></label><label class="row"><input type="checkbox" name="act" '+(e.active?'checked ':'')+(e.id==='E01'?'disabled':'')+'> Profil actif</label><button class="btn">Enregistrer</button></form>');
}
function decide(id,i){
 const request=A.requests.find(row=>row.id===id);
 if(!request)return;
 const accept=i===2;
 const summary=reference(id)+' · '+esc(request.name)+' · '+esc(kinds[request.kind]);
 const impact=accept&&request.kind===1?'Le solde de congés sera débité de '+esc(request.days)+' jours.':'';
 popup(accept?'Accepter la demande':'Refuser la demande','<div class="notice"><strong>'+summary+'</strong><p>'+esc(dateText(request))+' · '+esc(request.days)+' j</p></div>'+
 (impact?'<p>'+impact+'</p>':'')+'<div class="actions">'+btn(accept?'Accepter':'Refuser','adminCall({id:'+id+',decision:statuses['+i+']})',accept?'btn':'danger')+'</div>');
}

if(typeof window!=='undefined'){
 window._evalUI=_evalUI;
 window.loadEval=loadEval;
 window.loadLangsmith=loadLangsmith;
 window.syncLangsmith=syncLangsmith;
 window.runCal=runCal;
 window.runEvalMatrix=runEvalMatrix;
 window.retryLoadEval=retryLoadEval;
 window.toggleMatrixQuestion=toggleMatrixQuestion;
 window.toggleAllMatrixQuestions=toggleAllMatrixQuestions;
 window.scorePage=scorePage;
 window.adminCall=adminCall;
 window.adminPage=adminPage;
 window.filterEmployees=filterEmployees;
 window.employee=employee;
 window.decide=decide;
}
