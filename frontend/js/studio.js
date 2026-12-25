(function (global) {
  'use strict';
  const ROLE = {
    requirement: ['需求分析','PR','blue','PRD 需求文档'],
    architect: ['架构设计','AR','violet','Design Spec'],
    decomposer: ['任务规划','PM','blue','WBS / DAG'],
    'quality-gate': ['质量门禁','QA','orange','质量判定与证据'],
    developer: ['开发节点','DE','teal','源代码 / 补丁'],
    tester: ['测试执行','TS','rose','测试报告'],
    reviewer: ['人工评审','RV','orange','审批意见'],
    observer: ['观测与复盘','OB','violet','运行报告'],
    sandbox: ['执行节点','EX','teal','执行产物'],
    qa: ['质量检查','QA','orange','验收报告']
  };
  const clone = x => JSON.parse(JSON.stringify(x));
  const KEY = 'taskflow.studio.v1', HIST = 'taskflow.studio.history.v1', MODEL = 'taskflow.studio.model.v1', INTAKE = 'taskflow.studio.intake.v1', SPEC = 'taskflow.studio.spec.v1', API = 'taskflow.studio.api.v1';
  const safeRead = (k, fallback) => { try { return JSON.parse(global.localStorage.getItem(k)) || fallback; } catch (_) { return fallback; } };
  const safeWrite = (k,v) => { try {global.localStorage.setItem(k,JSON.stringify(v));return true;}catch(_){return false;} };
  const apiConfig = () => {
    const q = new URLSearchParams(global.location ? global.location.search : '');
    const saved = safeRead(API, {});
    const cfg = typeof saved === 'object' && saved ? saved : {};
    return {
      base: String(q.get('api') || cfg.base || '').trim().replace(/\/+$/, ''),
      token: String(q.get('token') || cfg.token || '').trim(),
    };
  };
  const setApiConfig = cfg => { safeWrite(API, {base:String(cfg.base||'').trim().replace(/\/+$/,''), token:String(cfg.token||'').trim()}); };
  function apiFetch(path, options = {}) {
    const cfg = apiConfig();
    const headers = { ...(options.headers || {}) };
    if (cfg.token) headers.Authorization = 'Bearer ' + cfg.token;
    return global.fetch(cfg.base + path, { ...options, headers });
  }
  const roleInfo = r => ROLE[r] || [r || '自定义节点','ND','blue','产物'];
  function seed() {
    const defs = [
      ['REQ-01','需求分析','requirement',[],35,48],
      ['ARC-01','软件架构设计','architect',['REQ-01'],258,48],
      ['PM-01','WBS 与任务分解','decomposer',['ARC-01'],481,48],
      ['QA-01','执行前质量门禁','quality-gate',['PM-01'],481,222],
      ['DEV-01','代码开发','developer',['QA-01'],258,222],
      ['TEST-01','测试验证','tester',['DEV-01'],35,222],
      ['QA-02','产物验收','quality-gate',['TEST-01'],35,396],
      ['OBS-01','交付与复盘','observer',['QA-02'],258,396]
    ];
    return {graph_id:'WF-DRAFT-01',version:'1.0',name:'标准软件工程流程',source:'本地模板',tasks:defs.map(([task_id,title,role,dependencies,x,y])=>({task_id,title,role,dependencies,x,y,priority:10,deliverable:roleInfo(role)[3],description:'',acceptance_criteria:'',model_profile:'default',status:'PLANNED'}))};
  }
  function validate(graph) {
    const tasks=graph && Array.isArray(graph.tasks)?graph.tasks:[], issues=[];
    if(!tasks.length) issues.push('流程至少需要一个节点');
    const ids=new Set(), map=new Map();
    tasks.forEach(t=>{
      if(!t.task_id || ids.has(t.task_id)) issues.push('空或重复节点 ID：'+(t.task_id || '(空)'));
      ids.add(t.task_id);map.set(t.task_id,t);
      if(!String(t.title||'').trim()) issues.push(t.task_id+' 缺少标题');
      if(!String(t.role||'').trim()) issues.push(t.task_id+' 缺少角色');
      if(!String(t.deliverable||'').trim()) issues.push(t.task_id+' 未设置交付物');
      if(!Number.isInteger(Number(t.priority))||Number(t.priority)<0) issues.push(t.task_id+' 优先级无效');
      if(!Array.isArray(t.dependencies)) issues.push(t.task_id+' 依赖字段不是数组');
    });
    for(const t of tasks) {
      const deps=Array.isArray(t.dependencies)?t.dependencies:[];
      if(new Set(deps).size!==deps.length) issues.push(t.task_id+' 存在重复依赖');
      for(const d of deps) if(d===t.task_id || !ids.has(d)) issues.push(t.task_id+' 无效依赖：'+d);
    }
    const done=new Set(), waves=[];
    while(done.size<ids.size) {
      const ready=tasks.filter(t=>!done.has(t.task_id)&&(Array.isArray(t.dependencies)?t.dependencies:[]).every(d=>done.has(d)))
        .sort((a,b)=>Number(a.priority)-Number(b.priority)||String(a.task_id).localeCompare(String(b.task_id)));
      if(!ready.length) break;
      waves.push(ready.map(t=>t.task_id));ready.forEach(t=>done.add(t.task_id));
    }
    if(done.size<ids.size) issues.push('任务图无法完成拓扑排序：存在环或未满足依赖');
    return {valid:issues.length===0,issues,waves,order:waves.flat()};
  }
  function normalize(raw,source) {
    if(!raw || !Array.isArray(raw.tasks)||raw.tasks.length>150) throw Error('需要包含 tasks 数组的 TaskGraph JSON（最多 150 个节点）');
    const tasks=raw.tasks.map((t,i)=>{
      if(!t||typeof t!=='object') throw Error('节点格式无效');
      const row=Math.floor(i/3), col=i%3, cx=row%2?2-col:col;
      const cleanNumber=(v,d)=>Number.isFinite(v)?Math.max(0,Math.min(10000,v)):d;
      return {task_id:String(t.task_id||t.id||''),title:String(t.title||''),role:String(t.role||''),
        dependencies:Array.isArray(t.dependencies)?t.dependencies.map(String):[],priority:Number(t.priority??10),
        deliverable:String(t.deliverable||''),description:String(t.description||''),acceptance_criteria:Array.isArray(t.acceptance_criteria)?t.acceptance_criteria.join('\n'):String(t.acceptance_criteria||''),
        requirement_ids:Array.isArray(t.requirement_ids)?t.requirement_ids.map(String):[],model_profile:String(t.model_profile||'default'),test_suite:String(t.test_suite||''),status:String(t.status||'PLANNED'),x:cleanNumber(t.x,35+cx*223),y:cleanNumber(t.y,48+row*174)};
    });
    if(tasks.some(t=>!t.task_id)||new Set(tasks.map(t=>t.task_id)).size!==tasks.length) throw Error('节点 ID 必须唯一且非空');
    return {graph_id:String(raw.graph_id||'WF-IMPORT'),version:String(raw.version||'1.0'),name:String(raw.name||'导入工作流'),source:source||'导入文件',brief_id:raw.brief_id||null,template_id:raw.template_id||null,template_version:raw.template_version||null,tasks};
  }
  const api={seed,validate,normalize};
  if(typeof module!=='undefined'&&module.exports) module.exports=api;
  const doc=global.document;if(!doc)return;
  const root=doc.getElementById('studio-root');if(!root)return;
  let graph;try {graph=normalize(safeRead(KEY,seed()),safeRead(KEY,seed()).source);}catch(_){graph=seed();}
  let selected=graph.tasks[0]?.task_id||null,zoom=(global.innerWidth<1450?.85:1),tab='intake',dirty=false,simulation=null,notice='画布可以拖动节点；右侧编辑角色、依赖及交付物。',records=[],history=safeRead(HIST,[]),remoteRuns=[],remoteDetail=null,backendState='尚未检测';
  let runtimeView=null; // 试运行可视化：{trialId,name,tasks,steps,index,timer,live}
  const RT_LABELS={PENDING:'待调度',RUNNING:'执行中',WAITING_HUMAN:'人工门禁',PASSED:'通过',FAILED:'失败',FAILED_TEST:'测试失败',REJECTED:'驳回'};
  let intake=global.TaskflowIntake, intakeDraft=intake?safeRead(INTAKE,intake.initial()):null, intakePreview=null;
  let specDraft=null, specBusy=false, specConfirmed=safeRead(SPEC,null), specMessage='先在「项目输入」生成需求与规划草案，再让 AI 讨论生成规格供你确认。';
  let specDiscuss=null, specDiscussTimer=null, specRounds=[], specFeedback='', specAutoGenerate=false;
  let specClarifications=[]; // 待澄清问题逐项确认：{question,recommendation,status:'recommended'|'custom'|'skipped'|'pending',answer}
  const DEFAULT_RECOMMENDATION='按当前讨论结论处理：采用一期最小范围，未确认的扩展留待下一版；不引入讨论之外的新功能。';
  function ensureClarifications(){
    const consensus=(specDiscuss&&specDiscuss.consensus)||{};
    const qs=consensus.open_questions||[];
    const recs=consensus.recommendations||[];
    specClarifications=qs.map((q,i)=>{
      const rec=String(recs[i]||DEFAULT_RECOMMENDATION).trim();
      if(specClarifications[i]&&specClarifications[i].question===q)return {...specClarifications[i],recommendation:rec};
      return {question:q,recommendation:rec,status:'pending',answer:''};
    });
    return specClarifications;
  }
  function clarificationLines(){
    const answered=specClarifications.filter(c=>c.status==='recommended'||c.status==='custom');
    return answered.map((c,i)=>(i+1)+'. '+c.question+' → '+c.answer);
  }
  function clarificationText(){
    const lines=clarificationLines();
    return lines.length?('\n待澄清问题确认结论：\n'+lines.join('\n')):'';
  }
  function stopSpecDiscussWatch(){if(specDiscussTimer){clearTimeout(specDiscussTimer);specDiscussTimer=null;}}
  function specBriefFromConsensus(base,consensus){
    if(!consensus||!Array.isArray(consensus.requirements)||!consensus.requirements.length)return base;
    const reqs=consensus.requirements.map((r,i)=>({
      requirement_id:r.requirement_id||('REQ-'+String(i+1).padStart(3,'0')),
      acceptance_id:r.acceptance_id||('AC-'+String(i+1).padStart(3,'0')),
      title:r.title||'',acceptance_criteria:r.acceptance||''}));
    return {...base,requirements:reqs};
  }
  async function generateSpecDraft(){
    if(specBusy||!specDiscuss||!specDiscuss.consensus)return;
    const brief=briefForSpec();if(!brief)return;
    specBusy=true;specMessage='';renderBody();
    const effective=specBriefFromConsensus(brief,specDiscuss.consensus);
    // 把逐项澄清结论写入 brief 约束，后端会据此生成 spec_summary 与架构说明，最终进入 Spec
    const clar=clarificationText();
    if(clar){
      effective.constraints=(String(effective.constraints||'').trim()+'\n'+clar).trim();
      effective.clarifications=clarificationLines(); // 结构化写入 spec.context.clarifications
    }
    try{
      const data=await liveRequest('/api/specs/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({brief:effective})});
      specDraft=data.spec;
      const cur=specRounds.find(r=>r.id===specDiscuss.id);if(cur)cur.spec_id=data.spec.spec_id;
      specMessage='已依据第 '+(specDiscuss.revision||1)+' 轮讨论共识生成规格草案（'+(data.mode==='model'?'在线模型':'本地规则')+'），请核对；如有意见可在下方提出并重新生成。';
    }catch(e){specDraft=null;specMessage='生成规格失败：'+e.message;}
    finally{specBusy=false;renderBody();}
  }
  function watchSpecDiscuss(){
    stopSpecDiscussWatch();
    if(!specDiscuss||tab!=='spec')return;
    if(['PROPOSING','CRITIQUING','SYNTHESIZING'].includes(specDiscuss.status)){
      specDiscussTimer=setTimeout(async()=>{
        try{
          const u=await discussApi('/api/final/discussions/'+specDiscuss.id);
          if(specDiscuss&&u.id===specDiscuss.id){
            specDiscuss=u;
            if(u.consensus&&!specRounds.some(r=>r.id===u.id))specRounds.push({id:u.id,revision:u.revision||1,feedback:u.feedback||'',consensus:u.consensus,spec_id:null});
            const ready=u.consensus&&['AWAITING_APPROVAL','DESIGN_REVIEW','APPROVED'].includes(u.status);
            if(specAutoGenerate&&ready){specAutoGenerate=false;if(tab==='spec')generateSpecDraft();return;}
            if(tab==='spec')renderBody();
          }
        }catch(e){specMessage='讨论轮询失败：'+e.message;}
      },700);
    }
  }
  let deliveries=[], selectedDelivery=null;
  let profile=safeRead(MODEL,{provider:'DeepSeek',base:'https://api.deepseek.com/v1',model:'deepseek-chat'});
  if(!Array.isArray(history))history=[];
  const E=(tag,cls,txt)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;};
  const btn=(label,fn,cls='')=>{const e=E('button',cls,label);e.type='button';e.addEventListener('click',fn);return e;};
  const append=(host,...children)=>{children.forEach(c=>host.appendChild(c));return host;};
  const badge=(text,tone='')=>append(E('span','st-badge '+tone),E('i','st-dot'),E('span','',text));
  const clear=e=>{e.replaceChildren();};
  let metrics,body,stage,edges,inspector,status,cards,canvas;
  // 把底层异常文案转成用户能理解的说明
  function friendlyError(text){
    const s=String(text||'');
    if(/Unexpected token|Unexpected end of JSON|Failed to fetch|NetworkError|Load failed|ERR_EMPTY_RESPONSE/i.test(s))
      return '服务器没有正常响应（可能是后端未启动或处理出错）。请检查后端服务与浏览器控制台后重试。';
    if(/HTTP 5\d\d/.test(s))return '服务器处理出错，请稍后重试或查看后端日志。';
    if(/HTTP 4\d\d/.test(s))return '请求被拒绝，请检查内容或配置后再试。';
    return s;
  }
  // 全局醒目提示条，避免错误只写进页面底部的小状态行而被忽略
  function showToast(text,kind){
    let t=doc.getElementById('st-toast');
    if(!t){
      t=E('div','st-toast');t.id='st-toast';
      if(root.firstChild)root.insertBefore(t,root.firstChild);else root.appendChild(t);
    }
    clear(t);t.className='st-toast '+(kind||'error');
    append(t,E('span','st-toast-text',text),btn('关闭',()=>{t.hidden=true;},'st-toast-close'));
    t.hidden=false;
  }
  function mark(text){
    dirty=true;simulation=null;notice=text||'草稿有未保存更改';renderMetrics();renderStatus();
    const s=String(notice);
    if(/失败|错误|异常|不可用|Unexpected|Failed to|NetworkError|HTTP \d|ERR_/i.test(s))showToast(friendlyError(s),'error');
  }
  function renderMetrics(){
    if(!metrics)return;clear(metrics);
    const v=validate(graph);
    [['流程节点',graph.tasks.length,'Task Nodes'],['依赖关系',graph.tasks.reduce((a,t)=>a+t.dependencies.length,0),'Edges'],['可调度波次',v.valid?v.waves.length:'—','DAG'],['草稿版本',graph.version,dirty?'未保存':graph.source]].forEach(([label,value,meta])=>append(metrics,append(E('div','st-metric'),append(E('div'),E('small','',label),E('strong','',String(value))),E('aside','',meta))));
  }
  function renderStatus(){if(status)status.textContent=notice;}
  function save(){
    if(safeWrite(KEY,graph)){dirty=false;notice='本地草稿已保存 · '+new Date().toLocaleTimeString();}else notice='浏览器存储不可用，请使用导出 JSON 保存。';
    renderMetrics();renderStatus();
  }
  function download(name,text,type='application/json'){const url=URL.createObjectURL(new Blob([text],{type})),a=E('a');a.href=url;a.download=name;doc.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),500);}
  function addNode(role,x,y){
    let id;let i=graph.tasks.length+1;do{id='N-'+String(i++).padStart(3,'0');}while(graph.tasks.some(t=>t.task_id===id));
    const n=graph.tasks.length;const row=Math.floor(n/3),col=n%3;
    graph.tasks.push({task_id:id,title:roleInfo(role)[0],role,dependencies:[],deliverable:roleInfo(role)[3],priority:10,description:'',acceptance_criteria:'',model_profile:'default',status:'PLANNED',x:x??(35+col*223),y:y??(48+row*174)});
    selected=id;mark('已添加节点 '+id+'，请设置上游依赖。');renderCanvas();renderInspector();
  }
  function setTab(next){if(tab==='spec'&&next!=='spec')stopSpecDiscussWatch();tab=next;renderBody();}
  const STAGE_STATE_LABELS={done:'已完成',active:'进行中',waiting:'未开始',invalid:'已失效'};
  // 流程阶段的统一定义：阶段 key、显示名、对应页签，顺序即主流程顺序。
  const STAGE_FLOW=[['intake','项目输入','intake'],['spec','规格确认','spec'],['review','真实模型评审','live'],['canvas','流程画布','canvas'],['trials','运行工作台','trials'],['delivery','交付','deliveries']];
  function stageStates(){
    let brief=null;try{brief=briefForSpec();}catch(_){}
    const intakeDone=Boolean(intakeDraft&&intake&&intake.validateBrief(intakeDraft).valid);
    // 规格阶段：兼容两条链路（规格确认页 specConfirmed / Agent 讨论页 discussRecord），任一冻结即视为完成
    const discussFrozen=Boolean(discussRecord&&discussRecord.status==='APPROVED'&&discussRecord.spec);
    let specState='waiting';
    if(specConfirmed){
      const same=brief&&specConfirmed.requirement_baseline&&specConfirmed.requirement_baseline.brief_id===brief.brief_id;
      specState=same?'done':'invalid';
    }else if(discussFrozen)specState='done';
    else if(specDraft||specDiscuss||tab==='spec'||tab==='discuss')specState='active';
    // 真实评审：以真实评审记录为准，而非试运行节点的评审字段
    const reviewDone=Boolean(liveRecords&&liveRecords.some(r=>r.status==='SUCCEEDED'));
    const reviewState=reviewDone?'done':(tab==='live'?'active':'waiting');
    const graphState=(graph.brief_id&&graph.tasks.length)?'done':(tab==='canvas'?'active':'waiting');
    let trialState='waiting';
    if(currentTrial){
      if(currentTrial.status==='COMPLETED')trialState='done';
      else if(['READY','RUNNING','PAUSED','WAITING_HUMAN'].includes(currentTrial.status))trialState='active';
      else trialState='invalid';
    }
    const deliveryState=(currentDeliverable&&currentTrial&&currentDeliverable.trial_id===currentTrial.id)?'done':(currentTrial?.status==='COMPLETED'?'active':'waiting');
    const states={intake:intakeDone?'done':(tab==='intake'?'active':'waiting'),spec:specState,review:reviewState,canvas:graphState,trials:trialState,delivery:deliveryState};
    return STAGE_FLOW.map(([key,label])=>({key,label,state:states[key]}));
  }
  function renderStageProgress(){
    const oldBar=doc.getElementById('st-stage-bar');if(oldBar)oldBar.remove();
    let note=doc.getElementById('st-stage-note');
    if(!note){
      note=E('div','st-stage-note');note.id='st-stage-note';
      if(body)root.insertBefore(note,body);else root.appendChild(note);
    }
    // 每个页签归入一个流程阶段，保证任何页面都能看到一致的阶段进度
    const keyByTab={discuss:'spec',intake:'intake',spec:'spec',live:'review',canvas:'canvas',trials:'trials',deliveries:'delivery',models:'intake',history:'trials'};
    const key=keyByTab[tab]||'intake';
    note.hidden=false;
    const states=stageStates();
    const stateBy={};states.forEach(s=>stateBy[s.key]=s);
    const current=stateBy[key]||states[0];
    clear(note);
    // 阶段序列：显示各阶段状态，点击进入对应页签
    const bar=E('div','st-stage-track');
    states.forEach((s,idx)=>{
      if(idx)bar.appendChild(E('span','st-stage-arrow','›'));
      const tabFor=(STAGE_FLOW.find(f=>f[0]===s.key)||[])[2]||s.key;
      const chip=btn(s.label,()=>setTab(tabFor),'st-stage-chip '+s.state);
      chip.title=s.label+' · '+STAGE_STATE_LABELS[s.state];
      bar.appendChild(chip);
    });
    note.appendChild(bar);
    const nextIdx=states.findIndex(s=>s.key===key);
    const next=states.slice(nextIdx+1).find(s=>s.state!=='done');
    const summary=E('div','st-stage-summary');
    summary.textContent='当前阶段：'+current.label+' · '+STAGE_STATE_LABELS[current.state]+(next?'　→　下一步：'+next.label:'　→　已到最后阶段');
    note.appendChild(summary);
  }
  const AUTO_STAGE_LABELS={done:'完成',active:'进行中',waiting:'等待',failed:'失败',invalid:'已失效'};
  function resetAutoStages(trial){
    autoStages=[
      {key:'trial',label:'创建/读取试运行',state:'done',detail:trial?.id||''},
      {key:'baseline',label:'推进需求基线',state:'waiting',detail:'等待调度'},
      {key:'dev',label:'开发节点',state:'waiting',detail:'等待需求基线'},
      {key:'test',label:'测试节点',state:'waiting',detail:'等待开发节点'},
      {key:'delivery',label:'生成交付物',state:'waiting',detail:'等待试运行完成'},
    ];
  }
  function setAutoStage(key,state,detail){
    const stage=autoStages.find(item=>item.key===key);
    if(stage){stage.state=state;if(detail!==undefined)stage.detail=detail;}
  }
  function failActiveAutoStage(detail){
    const stage=autoStages.find(item=>item.state==='active');
    if(stage){stage.state='failed';stage.detail=detail||stage.detail;}
  }
  function syncAutoStages(trial){
    if(!autoStages.length||!trial)return;
    const tasks=trial.version?.snapshot?.tasks||[];
    const roleOf=id=>tasks.find(t=>t.task_id===id)?.role||'';
    const nodes=Object.entries(trial.nodes||{});
    const passed=nodes.filter(([,n])=>n.status==='PASSED').map(([id])=>id);
    const failed=String(trial.failed_node||'');
    const devPassed=passed.filter(id=>roleOf(id)==='developer'||id.startsWith('DEV-'));
    const testPassed=passed.filter(id=>roleOf(id)==='tester'||id.startsWith('TEST-'));
    const baselineDone=passed.length>0;
    setAutoStage('trial','done',trial.id);
    setAutoStage('baseline',baselineDone?'done':(trial.events?.length>1?'active':'waiting'),baselineDone?'已通过':(trial.events?.length>1?'正在推进':'等待调度'));
    setAutoStage('dev',devPassed.length?'done':(failed.startsWith('DEV-')?'failed':(baselineDone?'active':'waiting')),
      devPassed.length?('通过 '+devPassed.join('、')):(failed.startsWith('DEV-')?failed+' 失败':'等待开发节点'));
    setAutoStage('test',testPassed.length?'done':(failed.startsWith('TEST-')?'failed':(devPassed.length?'active':'waiting')),
      testPassed.length?('通过 '+testPassed.join('、')):(failed.startsWith('TEST-')?failed+' 失败':'等待测试节点'));
    setAutoStage('delivery',currentDeliverable?.trial_id===trial.id?'done':(trial.status==='COMPLETED'?'active':'waiting'),
      currentDeliverable?.trial_id===trial.id?'已生成':(trial.status==='COMPLETED'?'正在生成前后端':'等待试运行完成'));
    if(trial.status==='WAITING_HUMAN'){
      const waiting=String(trial.waiting_node||'');
      if(waiting.startsWith('DEV-')){
        setAutoStage('dev','active','等待人工确认 '+waiting);
        setAutoStage('test','waiting','等待开发节点');
      }else if(waiting.startsWith('TEST-')){
        setAutoStage('test','active','等待人工确认 '+waiting);
      }else{
        setAutoStage('baseline','active','等待人工确认 '+(waiting||'人工门禁'));
        setAutoStage('dev','waiting','等待人工门禁');
        setAutoStage('test','waiting','等待开发节点');
      }
      setAutoStage('delivery','waiting','等待试运行完成');
    }
  }
  function header(){
    clear(root);const head=E('div','studio-head'), text=E('div');
    append(text,E('div','studio-eyebrow','TASKFLOW / WORKFLOW DESIGN STUDIO'),E('div','studio-title','流程设计工作台'),E('div','studio-subtitle','设计、校验、观测 · 软件工程全生命周期'));
    const action=E('div','studio-head-actions');
    append(action,btn('新建项目',()=>{
      intakeDraft=intake?intake.initial():null;
      safeWrite(INTAKE,intakeDraft);
      intakePreview=null;activeReviewBrief=null;
      notice='已新建空白项目，请填写需求。';
      setTab('intake');
    }),btn('保存草稿',save),btn('导出 JSON',()=>download('taskflow-workflow.json',JSON.stringify(graph,null,2)),'st-primary'));
    append(root,append(head,text,action));metrics=E('div','studio-overview');root.appendChild(metrics);
    renderMetrics();
    const tabDefs=[['discuss','Agent 讨论生成规格'],['intake','项目输入'],['spec','规格确认'],['live','真实模型评审'],['canvas','流程画布'],['trials','运行工作台'],['deliveries','历史任务'],['models','模型与 API'],['history','执行与历史']];
    const navTabs=doc.getElementById('studio-nav-tabs');
    if(navTabs){
      navTabs.replaceChildren();
      tabDefs.forEach(([id,label])=>{const b=btn(label,id==='trials'?openTrials:()=>setTab(id),'st-tab'+(tab===id?' active':''));b.dataset.stTab=id;navTabs.appendChild(b);});
    }else{
      const tabs=E('div','studio-tabs');
      tabDefs.forEach(([id,label])=>{const b=btn(label,id==='trials'?openTrials:()=>setTab(id),'st-tab'+(tab===id?' active':''));b.dataset.stTab=id;tabs.appendChild(b);});
      root.appendChild(tabs);
    }
    body=E('div');root.appendChild(body);renderBody();
  }
  function renderBody(){
    renderStageProgress();
    doc.querySelectorAll('[data-st-tab]').forEach(b=>b.classList.toggle('active',b.dataset.stTab===tab));
    clear(body);status=null;
    if(tab==='discuss')return renderDiscuss();
    if(tab==='intake'&&intake)return renderIntake();
    if(tab==='spec')return renderSpecConfirm();
    if(tab==='live')return renderLive();
    if(tab==='models')return renderModels();
    if(tab==='history')return renderHistory();
    if(tab==='trials')return renderTrials();
    if(tab==='deliveries')return renderDeliveries();
    const toolbar=E('div','studio-toolbar'),tools=E('div','studio-tools');
    const input=E('input'); input.type='file'; input.accept='.json,application/json';input.hidden=true;
    input.addEventListener('change',async()=>{try{const f=input.files[0];if(f){graph=normalize(JSON.parse(await f.text()),'本地 JSON');selected=graph.tasks[0]?.task_id;records=[];mark('已导入本地 TaskGraph');renderBody();}}catch(e){notice='导入失败：'+e.message;renderStatus();}input.value='';});
    append(tools,btn('导入 JSON',()=>input.click()),btn('载入现有任务图',loadAdapterGraph),btn('自动排布',()=>{const v=validate(graph), order=v.valid?v.order:graph.tasks.map(t=>t.task_id);order.forEach((id,i)=>{const t=graph.tasks.find(n=>n.task_id===id),r=Math.floor(i/3),c=i%3;t.x=35+(r%2?2-c:c)*223;t.y=48+r*174;});mark('已重新排布');renderCanvas();}),btn('−',()=>changeZoom(-.1)),btn('＋',()=>changeZoom(.1)),btn('1:1',()=>{zoom=1;renderCanvas();}),input);
    const right=E('div','studio-tools');append(right,badge('本地设计 · 不调用模型','warning'),btn('本地校验',dryRun),btn('运行工作台',openTrials,'st-primary'));
    append(toolbar,tools,right);body.appendChild(toolbar);
    const grid=E('div','studio-grid');const palette=E('aside','studio-palette');
    palette.appendChild(E('div','st-label','节点库 / NODES'));
    ['requirement','architect','decomposer','quality-gate','developer','tester','reviewer','observer'].forEach(role=>{
      const info=roleInfo(role), b=btn('',()=>addNode(role),'st-palette-item');b.draggable=true;b.addEventListener('dragstart',e=>e.dataTransfer.setData('text/plain',role));
      const icon=E('span','st-icon',info[1]);icon.dataset.tone=info[2];append(b,icon,E('span','',info[0]));palette.appendChild(b);
    });
    palette.appendChild(E('p','','点击添加或拖入画布。选择节点后编辑依赖；连线随位置自动更新。'));
    canvas=E('div','studio-canvas');canvas.addEventListener('dragover',e=>e.preventDefault());canvas.addEventListener('drop',e=>{e.preventDefault();const role=e.dataTransfer.getData('text/plain');if(!ROLE[role])return;const r=stage.getBoundingClientRect();addNode(role,Math.max(10,(e.clientX-r.left)/zoom-85),Math.max(10,(e.clientY-r.top)/zoom-40));});
    inspector=E('aside','studio-inspector');append(grid,palette,canvas,inspector);body.appendChild(grid);
    status=E('div','studio-status');body.appendChild(status);
    renderCanvas();renderInspector();renderStatus();
  }
  function renderIntake(){
    if(!intakeDraft||!Array.isArray(intakeDraft.features))intakeDraft=intake.initial();
    const view=E('div','st-intake-layout');
    const form=E('section','studio-view st-intake-form'),summary=E('aside','studio-view st-intake-summary');
    append(form,E('div','studio-eyebrow','01 / PROJECT BRIEF'),E('h3','','创建软件研发项目'),E('p','','输入任意软件研发项目的需求、功能范围和验收条件。工作流依据项目类型配置，以可评审、可追踪的过程作为课程交付，项目产物用于验证流程。'));
    const steps=E('div','st-intake-steps');
    [['01','输入需求'],['02','冻结规格'],['03','编排校验'],['04','执行与复盘']].forEach(([num,label])=>append(steps,append(E('div','st-intake-step'),E('b','',num),E('span','',label))));
    form.appendChild(steps);
    function persist(){safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;renderSummary();}
    function bindField(host,label,key,placeholder,textarea=false){
      const lab=E('label','',label);const input=E(textarea?'textarea':'input');input.value=intakeDraft[key]||'';input.placeholder=placeholder;
      if(textarea){input.rows=3;}else input.type='text';
      input.addEventListener('input',()=>{intakeDraft[key]=input.value;persist();});append(lab,input);host.appendChild(lab);
    }
    const pair=E('div','st-intake-pair');
    bindField(pair,'项目名称 *','name','例如：校园学习笔记分享平台');
    const tl=E('label','','流程模板 *'),sel=E('select');
    intake.templates.forEach(t=>{const o=E('option','',t.name);o.value=t.id;sel.appendChild(o);});sel.value=intakeDraft.template;
    sel.addEventListener('change',()=>{intakeDraft.template=sel.value;persist();});append(tl,sel);pair.appendChild(tl);form.appendChild(pair);
    const aiWrap=E('div','st-intake-ai');
    const aiText=E('textarea');aiText.rows=5;
    aiText.placeholder='粘贴任意需求描述：一段话、PRD 摘录、会议纪要、用户故事都可以。AI 会整理成下面的需求与验收条件，整理后你仍可逐项修改。';
    aiText.value=intakeDraft.source_text||'';
    const doAiParse=async(aiButton)=>{
      const source=aiText.value.trim();
      if(source.length<10){notice='请先粘贴需求描述（至少 10 个字）';renderStatus();return;}
      intakeDraft.source_text=source;safeWrite(INTAKE,intakeDraft);
      if(aiButton.dataset.busy==='1')return;
      aiButton.dataset.busy='1';aiButton.disabled=true;aiButton.textContent='整理中…';
      try{
        const r=await apiFetch('/api/studio/intake/parse',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({text:source})});
        const data=await r.json().catch(()=>({}));
        if(!r.ok||!data.ok)throw Error(data.error||('HTTP '+r.status));
        const raw=data.raw||{};
        intakeDraft={...intakeDraft,name:raw.name||'',goal:raw.goal||'',users:raw.users||'',
          constraints:raw.constraints||'',template:raw.template||intakeDraft.template,
          features:Array.isArray(raw.features)&&raw.features.length?raw.features.map(f=>({name:String(f.name||''),acceptance:String(f.acceptance||'')})):[{name:'',acceptance:''}]};
        const check=intake.validateBrief(intakeDraft);
        safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;
        notice=check.valid?'已按需求描述整理出 '+(intakeDraft.features.length)+' 条功能与验收条件，请逐项核对':'已整理需求，但仍有待补充字段：'+check.issues.join('；');
        renderBody();
      }catch(e){notice='AI 整理失败：'+e.message;renderStatus();}
      finally{aiButton.dataset.busy='';aiButton.disabled=false;aiButton.textContent='AI 整理为需求清单';}
    };
    const aiButton=btn('AI 整理为需求清单',()=>doAiParse(aiButton),'st-primary');aiButton.dataset.busy='';
    append(aiWrap,E('h4','','自由输入需求'),aiText,E('p','st-intake-hint','适合直接粘贴 PRD、会议纪要或一段自然语言描述；解析结果会填入下方表单，确认后再冻结规格。'),aiButton);
    form.appendChild(aiWrap);
    bindField(form,'项目目标 / 自然语言需求 *','goal','例如：开发一个用于校园社团沟通的网页应用，支持消息发送、查询和会话管理。',true);
    bindField(form,'目标用户','users','例如：学生、社团负责人');
    bindField(form,'技术约束与非功能需求','constraints','例如：使用测试数据、可本地启动、完成核心流程；不需要真实付款。',true);
    const importInput=E('input');importInput.type='file';importInput.accept='.json,application/json';importInput.hidden=true;
    importInput.addEventListener('change',async()=>{
      try{
        const file=importInput.files&&importInput.files[0];if(!file)return;
        const raw=JSON.parse(await file.text());
        if(!raw||typeof raw!=='object'||Array.isArray(raw))throw Error('需求 JSON 必须是对象');
        const template=intake.templates.some(t=>t.id===raw.template)?raw.template
          :(intake.templates.find(t=>t.name===raw.template)||{}).id||intake.templates[0].id;
        const features=Array.isArray(raw.features)?raw.features.map(f=>({name:String(f&&f.name||''),acceptance:String(f&&f.acceptance||'')})):[];
        intakeDraft={name:String(raw.name||''),goal:String(raw.goal||''),users:String(raw.users||''),
          constraints:String(raw.constraints||''),template,features};
        const check=intake.validateBrief(intakeDraft);
        safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;
        notice=check.valid?'已导入需求 JSON：'+(features.length)+' 条功能':'需求 JSON 已导入，但字段不完整：'+check.issues.join('；');
        renderBody();
      }catch(e){notice='导入需求 JSON 失败：'+e.message;renderStatus();}
      importInput.value='';
    });
    append(form,btn('导入需求 JSON',()=>importInput.click()),importInput);
    append(form,btn('载入校园报名验收案例',()=>{
      intakeDraft=clone(intake.examples.registration);
      safeWrite(INTAKE,intakeDraft);
      intakePreview=null;
      activeReviewBrief=null;
      renderBody();
    }));
    const featureTitle=E('div','st-intake-feature-title');
    const maxFeatures=intake.maxFeatures||30;
    const addFeatureBtn=btn('＋ 添加功能（'+intakeDraft.features.length+'/'+maxFeatures+'）',()=>{
      if(intakeDraft.features.length>=maxFeatures){
        notice='功能需求最多 '+maxFeatures+' 条，请先移除一条后再添加。';
        renderSummary();
        return;
      }
      intakeDraft.features.push({name:'',acceptance:''});
      persist();
      renderBody();
    });
    append(featureTitle,E('h4','','功能需求与验收条件 *'),addFeatureBtn);form.appendChild(featureTitle);
    intakeDraft.features.forEach((row,i)=>{
      const box=E('div','st-intake-feature'),head=E('div','st-intake-feature-head');
      append(head,E('span','st-intake-req','REQ-'+String(i+1).padStart(3,'0')+'  /  AC-'+String(i+1).padStart(3,'0')));if(intakeDraft.features.length>1)head.appendChild(btn('移除',()=>{intakeDraft.features.splice(i,1);persist();renderBody();},'st-danger'));box.appendChild(head);
      [['name','功能描述','例如：用户可以发送文本消息'],['acceptance','可验收条件','例如：发送成功后，会话列表显示最新消息']].forEach(([key,label,placeholder])=>{
        const wrap=E('label','',label),input=E(key==='acceptance'?'textarea':'input');if(key==='name')input.type='text';else input.rows=2;input.value=row[key]||'';input.placeholder=placeholder;input.addEventListener('input',()=>{row[key]=input.value;persist();});append(wrap,input);box.appendChild(wrap);
      });form.appendChild(box);
    });
    const buttons=E('div','studio-tools');buttons.style.marginTop='16px';
    append(buttons,btn('生成需求与规划草案',()=>{try{const brief=intake.buildBrief(intakeDraft),plan=intake.buildPlan(brief);intakePreview={brief,plan};activeReviewBrief=brief;notice='已生成规划草案（规则模板，未调用 AI）';renderSummary();}catch(e){notice=e.message;renderSummary();}},'st-primary'),btn('载入即时通讯案例',()=>{intakeDraft=clone(intake.examples.chat);safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;renderBody();}),btn('载入内容社区案例',()=>{intakeDraft=clone(intake.examples.community);safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;renderBody();}),btn('载入实验室预约案例',()=>{intakeDraft=clone(intake.examples.labBooking);safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;renderBody();}),btn('下载该案例 JSON',()=>download('lab-equipment-booking.json',JSON.stringify(intake.examples.labBooking,null,2))));
    form.appendChild(buttons);
    function renderSummary(){
      clear(summary);append(summary,E('div','studio-eyebrow','02 / ACCEPTANCE & TRACEABILITY'),E('h3','','项目准备情况'));
      const validation=intake.validateBrief(intakeDraft);
      const t=intake.templates.find(t=>t.id===intakeDraft.template);
      append(summary,badge(validation.valid?'需求字段齐备':'尚有待补充字段',validation.valid?'':'warning'),E('p','','模板：'+(t?.name||'尚未选择')+' · 版本 '+(t?.version||'—')));
      const items=E('div','st-intake-checks');
      [['项目目标',Boolean(String(intakeDraft.goal||'').trim())],['功能需求',intakeDraft.features.length>0&&intakeDraft.features.every(r=>String(r.name||'').trim())],['可验收条件',intakeDraft.features.length>0&&intakeDraft.features.every(r=>String(r.acceptance||'').trim())]].forEach(([label,ok])=>append(items,append(E('div','st-intake-check'),E('i','',ok?'✓':'○'),E('span','',label),E('small','',ok?'已填写':'待填写'))));
      summary.appendChild(items);
      if(!validation.valid)summary.appendChild(E('p','st-intake-problem',validation.issues.join('；')));
      if(intakePreview){
        const {brief,plan}=intakePreview,check=validate(plan);
        append(summary,E('div','studio-eyebrow','DRAFT / NOT EXECUTED'),E('h3','',brief.project_name),E('p','',brief.brief_id+' · '+brief.requirements.length+' 条需求 · '+plan.tasks.length+' 个规划节点 · '+check.waves.length+' 个执行波次'));
        const trace=E('div','st-intake-trace');brief.requirements.forEach((r,i)=>append(trace,append(E('div','st-intake-trace-row'),E('b','',r.requirement_id+'  '+r.title),E('small','',r.acceptance_id+'  '+r.acceptance_criteria),E('small','','DEV-'+String(i+1).padStart(3,'0')+' → TEST-'+String(i+1).padStart(3,'0')))));summary.appendChild(trace);
        const actions=E('div','studio-tools st-intake-submit');
        append(actions,btn('生成规格并确认',()=>{activeReviewBrief=brief;specDraft=null;specDiscuss=null;specMessage='已载入需求，点击「发起五角色讨论」开始。';setTab('spec');},'st-primary'),btn('预览可编辑流程图',()=>{graph=normalize(plan,plan.source);selected=graph.tasks[0]?.task_id;records=[];mark('已载入项目规划草案，可自定义节点 / 依赖');setTab('canvas');}),btn('导出需求与规划 JSON',()=>download(brief.brief_id+'.json',JSON.stringify({brief,plan},null,2))),btn('创建任务并冻结规格',()=>{
          if(!global.P5Flow){notice='现有任务流程尚未加载';renderSummary();return;}
          try{const chosen=graph.brief_id===brief.brief_id?graph:plan;const structure=validate(chosen),trace=intake.validateTrace(brief,chosen);if(!structure.valid||!trace.valid)throw Error(structure.issues.concat(trace.issues).join('；'));const task=global.P5Flow.createTask(brief.project_name,brief.template_id);const spec=intake.structuredSpec(brief,chosen);global.P5Flow.submitIdea(intake.asText(brief),spec);graph=normalize(chosen,chosen.source);selected=graph.tasks[0]?.task_id;records=[];save();activeReviewBrief=brief;specDraft=null;specDiscuss=null;specMessage='已创建本地项目 '+task.taskId+'，请先在规格确认页发起讨论并冻结规格。';setTab('spec');}
          catch(e){notice='创建任务失败：'+e.message;renderSummary();}
        },'st-primary'));summary.appendChild(actions);
      }else{
        append(summary,E('h4','','生成后的交付物'),E('div','st-intake-output','① 需求规格草案：项目目标、REQ / AC 编号与验收标准'),E('div','st-intake-output','② WBS / DAG：每项需求关联开发与测试节点'),E('div','st-intake-output','③ 人工确认：规格冻结之后才可进入执行'),E('div','st-intake-output','④ 质量门禁及历史：保留通过、失败、重试和证据引用'),E('div','st-intake-output','⑤ 课程验收：用不同项目案例比较模板、DAG、校验结果与观测记录'));
      }
      append(summary,E('p','',notice||''),E('p','','当前为本地规划功能。未接入真实模型的环节会明确显示为草案或模拟。模型的正式执行仍需后端主链路联调。'));
    }
    append(view,form,summary);body.appendChild(view);renderSummary();
  }

  const histCollapsed={value:true}, histShowArchived={value:false};
  const HIST_META_KEY='taskflow-delivery-meta-v1';
  function loadHistMeta(){try{const v=JSON.parse(localStorage.getItem(HIST_META_KEY)||'{}');return v&&typeof v==='object'&&!Array.isArray(v)?v:{};}catch(_){return{};}}
  function saveHistMeta(meta){try{localStorage.setItem(HIST_META_KEY,JSON.stringify(meta));}catch(_){}}
  function deliveryMeta(trialId){const m=loadHistMeta();return m[trialId]||{pinned:false,name:'',archived:false};}
  function patchDeliveryMeta(trialId,patch){const m=loadHistMeta();m[trialId]={...deliveryMeta(trialId),...patch};saveHistMeta(m);}
  function deliveryName(d){return deliveryMeta(d.trial_id).name||d.project||d.trial_id;}
  function closeHistMenu(){const el=doc.getElementById('hist-context-menu');if(el)el.remove();}
  function showHistMenu(event,d){
    event.preventDefault();event.stopPropagation();closeHistMenu();
    const menu=E('div','hist-menu');menu.id='hist-context-menu';
    const meta=deliveryMeta(d.trial_id);
    const items=[
      [meta.pinned?'取消置顶':'置顶',()=>{patchDeliveryMeta(d.trial_id,{pinned:!meta.pinned});renderHistoryPanel();}],
      ['重命名',()=>{const name=global.prompt('输入新的任务名称：',deliveryName(d));if(name&&name.trim()){patchDeliveryMeta(d.trial_id,{name:name.trim()});renderHistoryPanel();if(selectedDelivery?.trial_id===d.trial_id){const l=doc.getElementById('history-task-label');if(l)l.textContent=name.trim()+' · '+(d.port?'端口 '+d.port:'');}}}],
      ['复制访问地址',async()=>{const url=d.url||'';try{await navigator.clipboard.writeText(url);}catch(_){const t=E('textarea');t.value=url;doc.body.appendChild(t);t.select();try{doc.execCommand('copy');}catch(_){}t.remove();}notice='已复制访问地址：'+url;renderStatus();}],
      ['打开文件夹',async()=>{try{const r=await apiFetch('/api/deliveries/'+encodeURIComponent(d.trial_id)+'/open-folder');if(!r.ok)throw Error('HTTP '+r.status);notice='已打开文件夹：'+(await r.json()).path;}catch(e){notice='打开文件夹失败：'+e.message;}renderStatus();}],
      [meta.archived?'取消归档':'归档',()=>{patchDeliveryMeta(d.trial_id,{archived:!meta.archived});renderHistoryPanel();notice=(meta.archived?'已取消归档':'已归档')+'：'+deliveryName(d);renderStatus();}]
    ];
    items.forEach(([label,fn])=>{const b=btn(label,e=>{e.stopPropagation();closeHistMenu();fn();});menu.appendChild(b);});
    doc.body.appendChild(menu);
    const x=Math.min(event.clientX,global.innerWidth-185),y=Math.min(event.clientY,global.innerHeight-190);
    menu.style.left=Math.max(4,x)+'px';menu.style.top=Math.max(4,y)+'px';
  }
  function historyDate(iso){
    if(!iso)return'';
    const d=new Date(iso);if(Number.isNaN(d.getTime()))return'';
    const now=new Date(),diff=Math.floor((now-d)/86400000);
    if(diff===0)return'今天';if(diff===1)return'昨天';
    if(diff>1&&diff<7)return diff+' 天前';
    return String(d.getMonth()+1)+'/'+String(d.getDate()).padStart(2,'0');
  }
  function renderHistoryPanel(){
    const list=doc.getElementById('history-task-list');if(!list)return;
    const sorted=[...deliveries].sort((a,b)=>{
      const pa=deliveryMeta(a.trial_id).pinned?1:0,pb=deliveryMeta(b.trial_id).pinned?1:0;
      if(pa!==pb)return pb-pa;
      const ta=Date.parse(a.updated_at||a.created_at||'')||0,tb=Date.parse(b.updated_at||b.created_at||'')||0;
      return tb-ta;
    });
    const visible=sorted.filter(d=>histShowArchived.value||!deliveryMeta(d.trial_id).archived);
    const shown=histCollapsed.value?visible.slice(0,5):visible;
    list.replaceChildren();
    if(!shown.length){list.appendChild(E('div','hist-row','暂无历史任务'));return;}
    shown.forEach((d)=>{
      const meta=deliveryMeta(d.trial_id);
      const row=E('div','hist-row'+(selectedDelivery===d?' selected':''));
      const open=btn('',()=>showDelivery(d.trial_id),'hist-open');
      if(meta.pinned)open.appendChild(E('span','hist-pin','★'));
      open.appendChild(E('span','hist-name',meta.name||d.project||d.trial_id));
      open.appendChild(E('span','hist-date',historyDate(d.updated_at)));
      open.title=(meta.name||d.project||'')+' · '+d.trial_id+' · 端口 '+(d.port||'—');
      const dots=btn('⋯',e=>showHistMenu(e,d),'hist-more-btn');
      dots.title='更多操作';
      append(row,open,dots);list.appendChild(row);
    });
    const more=doc.getElementById('history-task-more');
    if(more){more.hidden=visible.length<=5;more.textContent=histCollapsed.value?('查看更多 ('+(visible.length-5)+')'):'收起';}
    const arch=doc.getElementById('history-task-archived-toggle');
    if(arch){arch.classList.toggle('on',histShowArchived.value);arch.textContent=histShowArchived.value?'隐藏归档':'显示归档';}
  }
  async function loadDeliveries(){
    try{
      const resp=await apiFetch('/api/deliveries',{cache:'no-store'});
      if(!resp.ok)throw Error('HTTP '+resp.status);
      const data=await resp.json();deliveries=Array.isArray(data.deliveries)?data.deliveries:[];
      renderHistoryPanel();
    }catch(e){
      const list=doc.getElementById('history-task-list');
      if(list){list.replaceChildren();list.appendChild(E('div','hist-row','加载失败：'+e.message));}
    }
  }
  function toggleHistoryPanel(force){
    const panel=doc.getElementById('history-task-panel'),trigger=doc.getElementById('history-task-trigger');
    if(!panel||!trigger)return;
    const open=typeof force==='boolean'?force:panel.hidden;
    panel.hidden=!open;trigger.setAttribute('aria-expanded',String(open));
  }
  function parseBriefText(text){
    // 交付物 manifest 里的 brief 是纯文本：项目名/目标/约束 + "DEV-001 标题 | 验收：…" 行。
    const lines=String(text||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
    let name='',goal='',users='',constraints='';const requirements=[];
    lines.forEach(line=>{
      if(line.startsWith('项目名称：'))name=line.slice(5).trim();
      else if(line.startsWith('项目目标：'))goal=line.slice(5).trim();
      else if(line.startsWith('目标用户：'))users=line.slice(5).trim();
      else if(line.startsWith('约束：'))constraints=line.slice(3).trim();
      else{
        const m=line.match(/^(\S+)\s+(.+?)\s*\|\s*验收[：:]\s*(.+)$/);
        if(m)requirements.push({requirement_id:m[1],title:m[2].trim(),acceptance_criteria:m[3].trim()});
      }
    });
    return {project_name:name,goal,target_users:users,constraints,requirements,brief_id:text?('BRIEF-'+String(text).length):''};
  }
  function adoptProjectBrief(d){
    // 选中历史项目后，把该项目的需求规格回填到前面各页面，使项目输入/规格确认/评审都指向同一项目。
    let brief=d&&d.brief;
    if(brief&&typeof brief==='string')brief=parseBriefText(brief);
    if(!brief||!Array.isArray(brief.requirements)||!brief.requirements.length)return false;
    const reqs=brief.requirements.map(r=>({name:String(r.title||''),acceptance:String(r.acceptance_criteria||'')})).filter(r=>r.name);
    if(!reqs.length)return false;
    const base=intakeDraft&&Array.isArray(intakeDraft.features)?intakeDraft:intake.initial();
    intakeDraft={...base,name:String(brief.project_name||''),goal:String(brief.goal||''),
      users:String(brief.target_users||''),features:reqs};
    activeReviewBrief={brief_id:String(brief.brief_id||d.trial_id||''),project_name:brief.project_name,
      goal:brief.goal,target_users:brief.target_users,constraints:brief.constraints,
      template_id:base.template,template_version:base.template_version,
      requirements:clone(brief.requirements)};
    intakePreview=null;specDraft=null;specDiscuss=null;specRounds=[];specFeedback='';specAutoGenerate=false;
    specConfirmed=null;specBusy=false;liveSelected=null;
    stopSpecDiscussWatch();
    safeWrite(INTAKE,intakeDraft);safeWrite(SPEC,null);
    return true;
  }
  async function adoptTrialBrief(trial){
    // 选中一个试运行项目后，把它的需求规格回填到前面各页面（结构化 brief 优先，纯文本兜底）。
    if(!trial)return false;
    const trialId=trial.id||'';
    const brief=trial?.version?.snapshot?.review_brief;
    if(brief&&brief.requirements&&brief.requirements.length)return adoptProjectBrief({brief,trial_id:trialId});
    let textBrief='';
    try{
      const md=await apiFetch('/api/studio/workflow-trials/'+encodeURIComponent(trialId)+'/deliverable',{cache:'no-store'});
      if(md.ok){const dd=await md.json();textBrief=(dd.deliverable&&dd.deliverable.brief)||'';}
    }catch(_){}
    return textBrief?adoptProjectBrief({brief:textBrief,trial_id:trialId}):false;
  }
  async function showDelivery(trialId){
    selectedDelivery=deliveries.find(d=>d.trial_id===trialId)||null;
    const label=doc.getElementById('history-task-label');
    if(label)label.textContent=selectedDelivery?((deliveryName(selectedDelivery))+' · '+(selectedDelivery.port?'端口 '+selectedDelivery.port:'')):'选择已产出代码的任务…';
    renderHistoryPanel();toggleHistoryPanel(false);
    if(selectedDelivery){
      try{
        const resp=await apiFetch('/api/studio/workflow-trials/'+encodeURIComponent(trialId),{cache:'no-store'});
        if(resp.ok){
          const data=await resp.json();const trial=data.trial||data;
          if(await adoptTrialBrief(trial))notice='已载入该项目需求规格，前面页面已同步。';
          else notice='该项目未记录需求规格，前面页面保留原内容。';
          renderStatus();
        }
      }catch(_){notice='读取项目规格失败，前面页面保留原内容。';}
    }
    if(tab==='deliveries')renderBody();else setTab('deliveries');
  }

  async function loadAdapterGraph(){
    try {
      const mode=global.P5Adapter.getMode(), raw=await global.P5Adapter.getTaskGraph();
      const nodeRecords=await global.P5Adapter.getNodeRecords().catch(()=>[]);
      graph=normalize(raw,mode==='real'?'后端读取 · 编辑副本':'现有 Mock 任务图');records=Array.isArray(nodeRecords)?nodeRecords:[];selected=graph.tasks[0]?.task_id;mark('已加载 '+graph.source+'；修改仅保存为本地草稿。');renderBody();
    }catch(e){notice='无法载入任务图：'+e.message;renderStatus();}
  }
  function changeZoom(delta){zoom=Math.max(.6,Math.min(1.5,Math.round((zoom+delta)*10)/10));renderCanvas();notice='缩放 '+Math.round(zoom*100)+'%';renderStatus();}
  const svg=(tag,attrs={})=>{const e=doc.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attrs).forEach(([k,v])=>e.setAttribute(k,String(v)));return e;};
  function bounds(){return {w:Math.max(710,...graph.tasks.map(t=>t.x+205)),h:Math.max(550,...graph.tasks.map(t=>t.y+130))};}
  function drawEdges(){
    if(!edges)return;edges.replaceChildren();
    const defs=svg('defs'),marker=svg('marker',{id:'studio-arrow',viewBox:'0 0 10 10',refX:8,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});marker.appendChild(svg('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#5c7f9f'}));defs.appendChild(marker);edges.appendChild(defs);
    graph.tasks.forEach(t=>t.dependencies.forEach(d=>{
      const source=graph.tasks.find(s=>s.task_id===d);if(!source)return;
      const sx=source.x+172, sy=source.y+46,tx=t.x,ty=t.y+46;
      let path;
      if(tx>=sx+15){const m=(sx+tx)/2;path='M '+sx+' '+sy+' C '+m+' '+sy+' '+m+' '+ty+' '+tx+' '+ty;}
      else if(t.x+172<=source.x-15){const a=source.x,b=t.x+172,m=(a+b)/2;path='M '+a+' '+sy+' C '+m+' '+sy+' '+m+' '+ty+' '+b+' '+ty;}
      else {const a=source.x+86,b=t.x+86,ys=source.y+94,yt=t.y;const m=(ys+yt)/2;path='M '+a+' '+ys+' C '+a+' '+m+' '+b+' '+m+' '+b+' '+yt;}
      edges.appendChild(svg('path',{d:path,fill:'none',stroke:'#5c7f9f','stroke-width':1.5,'marker-end':'url(#studio-arrow)'}));
    }));
  }
  function renderCanvas(){
    if(!canvas)return;
    const scroll=[canvas.scrollLeft,canvas.scrollTop];clear(canvas);
    stage=E('div','studio-stage');stage.style.zoom=String(zoom);const {w,h}=bounds();stage.style.width=w+'px';stage.style.height=h+'px';
    edges=svg('svg',{class:'studio-edges',width:w,height:h,'aria-hidden':'true'});stage.appendChild(edges);cards=new Map();
    graph.tasks.forEach(t=>{
      const info=roleInfo(t.role),card=E('div','st-node'+(selected===t.task_id?' selected':'')+(simulation?(simulation.valid?' sim-ok':' sim-bad'):''));
      card.tabIndex=0;card.setAttribute('role','button');card.setAttribute('aria-label',t.title+' '+t.task_id);card.style.left=t.x+'px';card.style.top=t.y+'px';card.title=t.title;
      const icon=E('span','st-icon',info[1]);icon.dataset.tone=info[2];
      append(card,append(E('div','st-node-top'),icon,append(E('div','',undefined),E('div','st-node-title',t.title),E('div','st-node-id',t.task_id))),append(E('div','st-node-output'),E('b','','产物 '),E('span','',t.deliverable||'未设置')),E('span','st-node-port'),E('span','st-node-port right'));
      card.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(t.task_id);}});
      card.addEventListener('pointerdown',e=>{
        if(e.button!==0)return;e.preventDefault();select(t.task_id);card.setPointerCapture(e.pointerId);
        const start=[e.clientX,e.clientY,t.x,t.y];let moved=false;
        const move=ev=>{let dx=(ev.clientX-start[0])/zoom,dy=(ev.clientY-start[1])/zoom;if(Math.abs(dx)+Math.abs(dy)>3)moved=true;if(!moved)return;t.x=Math.max(0,Math.round(start[2]+dx));t.y=Math.max(0,Math.round(start[3]+dy));card.style.left=t.x+'px';card.style.top=t.y+'px';let b=bounds();stage.style.width=b.w+'px';stage.style.height=b.h+'px';edges.setAttribute('width',b.w);edges.setAttribute('height',b.h);drawEdges();};
        const up=()=>{card.removeEventListener('pointermove',move);card.removeEventListener('pointerup',up);card.removeEventListener('pointercancel',up);if(moved)mark('已调整节点位置');};
        card.addEventListener('pointermove',move);card.addEventListener('pointerup',up);card.addEventListener('pointercancel',up);
      });
      cards.set(t.task_id,card);stage.appendChild(card);
    });
    drawEdges();canvas.appendChild(stage);canvas.scrollLeft=scroll[0];canvas.scrollTop=scroll[1];
  }
  function runtimeState(nodeId){return runtimeView&&runtimeView.steps[runtimeView.index]?.states[nodeId]||null;}
  function runtimeSteps(trial){
    const states={};Object.keys(trial.nodes||{}).forEach(id=>{states[id]='PENDING';});
    const steps=[{label:'试运行创建',event:null,states:{...states}}];
    (trial.events||[]).forEach(ev=>{
      const id=ev.node_id||ev.node||'';if(!id||states[id]===undefined)return;
      const type=ev.type||ev.event||'';
      if(type==='NODE_STARTED')states[id]='RUNNING';
      else if(type==='HUMAN_GATE')states[id]='WAITING_HUMAN';
      else if(type==='APPROVED')states[id]='PASSED';
      else if(['NODE_CHECKED','TEST_PASSED','DEV_FALLBACK'].includes(type))states[id]='PASSED';
      else if(['DEV_FAILED','TEST_FAILED'].includes(type))states[id]='FAILED';
      else if(['DEV_RETRY','TEST_RETRY'].includes(type))states[id]='RUNNING';
      else return;
      steps.push({label:eventLabels[type]||type,event:ev,states:{...states}});
    });
    Object.keys(states).forEach(id=>{const s=trial.nodes?.[id]?.status;if(s)states[id]=s;});
    steps.push({label:'当前状态',event:null,states:{...states}});
    return steps;
  }
  function latestTrialNode(trial){
    const events=trial.events||[];
    for(let i=events.length-1;i>=0;i--){const id=events[i].node_id;if(id)return id;}
    return trial.waiting_node||trial.failed_node||(trial.version.snapshot.tasks||[])[0]?.task_id||null;
  }
  function setRuntimeTrial(trial,index=null,live=false){
    stopRuntimePlay();
    const tasks=clone(trial.version.snapshot.tasks);
    runtimeView={trialId:trial.id,name:trial.name,tasks,steps:runtimeSteps(trial),index:0,timer:null,live};
    runtimeView.index=typeof index==='number'?Math.max(0,Math.min(index,runtimeView.steps.length-1)):runtimeView.steps.length-1;
    selected=tasks[0]?.task_id||null;
    selectedTrialNode=latestTrialNode(trial);
  }
  function syncRuntimeTrial(trial){
    if(!runtimeView||runtimeView.trialId!==trial.id){setRuntimeTrial(trial,null,false);return;}
    runtimeView.steps=runtimeSteps(trial);
    runtimeView.index=runtimeView.steps.length-1;
    selectedTrialNode=latestTrialNode(trial);
  }
  function stopRuntimePlay(){if(runtimeView?.timer){clearInterval(runtimeView.timer);runtimeView.timer=null;}}
  function stepRuntime(delta){
    if(!runtimeView)return;stopRuntimePlay();
    runtimeView.index=Math.max(0,Math.min(runtimeView.steps.length-1,runtimeView.index+delta));
    renderBody();
  }
  function toggleRuntimePlay(){
    if(!runtimeView)return;
    if(runtimeView.timer){stopRuntimePlay();renderBody();return;}
    if(runtimeView.index>=runtimeView.steps.length-1)runtimeView.index=0;
    runtimeView.timer=global.setInterval(()=>{
      if(!runtimeView)return;
      if(runtimeView.index>=runtimeView.steps.length-1){stopRuntimePlay();renderBody();return;}
      runtimeView.index+=1;renderBody();
    },700);
    renderBody();
  }
  function exitRuntime(){stopRuntimePlay();runtimeView=null;trialMessage='已退出逐步回放，显示试运行当前状态。';renderBody();}
  function workbenchFlow(trial,states){
    const wrap=E('div','st-run-flow'),tasks=trial.version.snapshot.tasks||[];
    const NODE_W=132,NODE_H=58,GAP_X=16,GAP_Y=26,COLS=4,PAD=12;
    const waves=(validate(trial.version.snapshot).waves||[]).map(w=>w.filter(id=>tasks.some(t=>t.task_id===id)));
    const pos={};let row=0;
    waves.forEach(wave=>{
      wave.forEach((id,i)=>{
        const col=i%COLS;if(i>0&&col===0)row+=1;
        pos[id]={x:PAD+col*(NODE_W+GAP_X),y:PAD+row*(NODE_H+GAP_Y)};
      });
      row+=1;
    });
    tasks.forEach((t,i)=>{if(!pos[t.task_id]){pos[t.task_id]={x:PAD+(i%COLS)*(NODE_W+GAP_X),y:PAD+row*(NODE_H+GAP_Y)+(Math.floor(i/COLS))*(NODE_H+GAP_Y)};}});
    const rows=row+Math.max(1,Math.ceil((tasks.length-waves.reduce((n,w)=>n+w.length,0))/COLS));
    const w=PAD*2+COLS*NODE_W+(COLS-1)*GAP_X,h=PAD*2+rows*(NODE_H+GAP_Y)-GAP_Y;
    wrap.style.width=w+'px';wrap.style.height=h+'px';
    const edgesEl=svg('svg',{class:'st-run-flow-edges',width:w,height:h,'aria-hidden':'true'});
    const defs=svg('defs'),marker=svg('marker',{id:'st-run-flow-arrow',viewBox:'0 0 10 10',refX:8,refY:5,markerWidth:5,markerHeight:5,orient:'auto-start-reverse'});
    marker.appendChild(svg('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#7d9bb9'}));defs.appendChild(marker);edgesEl.appendChild(defs);
    tasks.forEach(t=>(t.dependencies||[]).forEach(d=>{
      const a=pos[d],b=pos[t.task_id];if(!a||!b)return;
      const sx=a.x+NODE_W/2,sy=a.y+NODE_H,tx=b.x+NODE_W/2,ty=b.y;
      edgesEl.appendChild(svg('path',{d:'M '+sx+' '+sy+' C '+sx+' '+(sy+14)+' '+tx+' '+(ty-14)+' '+tx+' '+ty,fill:'none',stroke:'#7d9bb9','stroke-width':1.3,'marker-end':'url(#st-run-flow-arrow)'}));
    }));
    wrap.appendChild(edgesEl);
    tasks.forEach(t=>{
      const p=pos[t.task_id],state=states[t.task_id]||trial.nodes[t.task_id]?.status||'PENDING';
      const card=btn('',()=>{selectedTrialNode=t.task_id;renderBody();},'st-run-flow-node rt-'+state+(selectedTrialNode===t.task_id?' active':''));
      card.style.left=p.x+'px';card.style.top=p.y+'px';card.title=t.title+' · '+(RT_LABELS[state]||state);
      append(card,E('strong','',t.title),E('small','',t.task_id+' · '+(RT_LABELS[state]||state)));
      wrap.appendChild(card);
    });
    return wrap;
  }
  function workbenchRuntimeBar(trial){
    const rv=E('div','st-runtime-bar'),step=runtimeView.steps[runtimeView.index],total=runtimeView.steps.length;
    const progress=E('div','st-runtime-progress'),fill=E('i');fill.style.width=Math.round((runtimeView.index+1)/total*100)+'%';progress.appendChild(fill);
    append(rv,E('strong','','逐步回放 · '+(runtimeView.name||trial.id)),E('span','','第 '+(runtimeView.index+1)+' / '+total+' 步'),progress,
      btn('上一步',()=>stepRuntime(-1)),btn(runtimeView.timer?'暂停播放':'自动播放',()=>toggleRuntimePlay(),'st-primary'),
      btn('下一步',()=>stepRuntime(1)),btn('退出回放',()=>exitRuntime()));
    const ev=step.event;
    append(rv,E('div','st-runtime-event','当前事件：'+step.label+(ev?.node_id?' · 节点 '+ev.node_id:'')+(runtimeView.live?' · 跟随后端实时进度':'')));
    return rv;
  }
  function select(id){selected=id;if(cards)cards.forEach((c,k)=>c.classList.toggle('selected',k===id));renderInspector();}
  function field(host,label,value,change,kind='text'){
    const wrap=E('label','',label);const input=E(kind==='textarea'?'textarea':'input');if(kind==='number'){input.type='number';input.min='0';}else if(kind!=='textarea')input.type='text';input.value=value??'';input.addEventListener('change',()=>change(kind==='number'?Number(input.value):input.value));wrap.appendChild(input);host.appendChild(wrap);return input;
  }
  function renderInspector(){
    if(!inspector)return;clear(inspector);const t=graph.tasks.find(n=>n.task_id===selected);
    append(inspector,E('div','st-label','节点配置 / INSPECTOR'));
    if(!t){inspector.appendChild(E('div','st-empty','请选择节点'));return;}
    append(inspector,E('h3','',t.title),E('div','st-inspector-id',t.task_id+' · '+t.status));
    if(t.requirement_ids&&t.requirement_ids.length)append(inspector,E('div','st-inspector-note','关联需求：'+t.requirement_ids.join(' / ')));
    const update=(key,value)=>{t[key]=value;mark('已修改 '+t.task_id+' 的配置');renderCanvas();};
    field(inspector,'节点名称',t.title,v=>update('title',v));
    const l=E('label','','Agent 角色'),sel=E('select');
    Object.keys(ROLE).concat(ROLE[t.role]?[]:[t.role]).forEach(r=>{const o=E('option','',roleInfo(r)[0]+' · '+r);o.value=r;sel.appendChild(o);});sel.value=t.role;sel.addEventListener('change',()=>{if(sel.value!=='tester')t.test_suite='';update('role',sel.value);renderInspector();});append(l,sel);inspector.appendChild(l);

    if(t.role==='tester'){
      const label=E('label','','功能测试套件'),select=E('select');
      for(const [value,name] of [['','计划检查'],['campus-registration','校园报名容量与防重复']]){
        const option=E('option','',name);option.value=value;append(select,option);
      }
      select.value=t.test_suite||'';
      select.addEventListener('change',()=>update('test_suite',select.value));
      append(inspector,append(label,select));
    }
    field(inspector,'预期产物',t.deliverable,v=>update('deliverable',v));
    field(inspector,'优先级（越小越优先）',t.priority,v=>update('priority',v),'number');
    field(inspector,'任务描述 / 输入说明',t.description,v=>update('description',v),'textarea');
    field(inspector,'验收条件',t.acceptance_criteria,v=>update('acceptance_criteria',v),'textarea');
    const ml=E('label','','模型配置'), ms=E('select');[['default','全局模型'],['no-model','规则 / 无模型']].forEach(([v,label])=>{const o=E('option','',label);o.value=v;ms.appendChild(o);});ms.value=t.model_profile;ms.addEventListener('change',()=>update('model_profile',ms.value));append(ml,ms);inspector.appendChild(ml);
    append(inspector,E('label','','上游依赖（自动连线）'));const list=E('div','st-checklist');graph.tasks.filter(n=>n.task_id!==t.task_id).forEach(n=>{const check=E('input');check.type='checkbox';check.checked=t.dependencies.includes(n.task_id);check.addEventListener('change',()=>{t.dependencies=check.checked?[...new Set([...t.dependencies,n.task_id])]:t.dependencies.filter(d=>d!==n.task_id);mark('依赖已更新');renderCanvas();});append(list,append(E('label'),check,E('span','',n.title)));});inspector.appendChild(list);
    const relevant=records.filter(n=>n.task_id===t.task_id);
    if(relevant.length){append(inspector,E('label','','读取的执行尝试（原始证据）'),E('pre','',JSON.stringify(relevant.map(n=>({attempt_no:n.attempt_no,input:n.input_snapshot,output:n.result,error:n.error,outcome:n.outcome})),null,2)));}
    else append(inspector,E('div','st-inspector-note','当前为设计草稿，无真实执行输入 / 输出。请在执行与历史中查看后端实际记录。'));
    inspector.appendChild(btn('删除节点',()=>{graph.tasks=graph.tasks.filter(n=>n.task_id!==t.task_id);graph.tasks.forEach(n=>n.dependencies=n.dependencies.filter(d=>d!==t.task_id));selected=graph.tasks[0]?.task_id;mark('已删除 '+t.task_id+' 及其连线');renderCanvas();renderInspector();},'st-danger'));
  }
  function dryRun(){
    simulation=validate(graph);notice=simulation.valid?'本地调度校验通过：'+simulation.waves.length+' 个执行波次 / '+simulation.order.length+' 个节点（未调用 AI）':'校验失败：'+simulation.issues.join('；');
    history.unshift({id:'DRY-'+Date.now(),time:new Date().toISOString(),name:graph.name,graph:clone(graph),result:simulation});history=history.slice(0,30);safeWrite(HIST,history);renderCanvas();renderMetrics();renderStatus();setTab('history');
  }
  const LIVE_ROLES=[['product','产品需求分析'],['architect','架构设计建议'],['pm','WBS / DAG 规划评审'],['quality','验收标准评审']];
  let activeReviewBrief=null;
  let liveConfig=null, liveRecords=[], liveSelected=null, liveBusy=false,liveMessage='点击检测后端配置，然后发起评审。';
  let reviewApplyOpen=false, reviewApplyPicked={}, reviewApplyUndo=null, liveConv=null;
  async function liveRequest(path,options={}){
    const headers={'Accept':'application/json',...(options.headers||{})};
    const timeoutMs=options.timeoutMs||120000;
    const controller=(global.AbortController)?new AbortController():null;
    const timer=controller?setTimeout(()=>controller.abort(),timeoutMs):null;
    const fetchOpts={cache:'no-store',...options,headers};
    if(controller)fetchOpts.signal=controller.signal;
    try{
      const response=await apiFetch(path,fetchOpts);
      const data=await response.json();
      if(!response.ok||!data.ok)throw Error(data.error||('HTTP '+response.status));
      return data;
    }catch(e){
      if(e&&e.name==='AbortError')throw Error('请求超时（已等待 '+Math.round(timeoutMs/1000)+' 秒），服务端可能仍在处理，请稍后刷新记录查看结果');
      throw e;
    }finally{if(timer)clearTimeout(timer);}
  }
  async function refreshLive(){
    try{liveConfig=await liveRequest('/api/studio/model');const data=await liveRequest('/api/studio/reviews');liveRecords=data.reviews||[];liveMessage=liveConfig.configured?'后端配置已读取（实际连通性以成功调用为准）':'尚未配置 LLM_API_KEY，请检查项目根目录 .env';}catch(e){liveMessage='无法读取后端：'+e.message;}
    liveConv=null;
    const project=briefForSpec()?.project_name||liveRecords[0]?.project_name;
    if(project){try{const c=await liveRequest('/api/studio/reviews/convergence?project_name='+encodeURIComponent(project));liveConv=c;}catch(_){}}
    if(tab==='live')renderBody();
  }
  async function runLive(role,brief,opts){
    const quiet=opts&&opts.quiet;
    if(liveBusy&&!quiet)return;
    liveBusy=true;
    if(!quiet){liveMessage='正在真实调用 '+(LIVE_ROLES.find(r=>r[0]===role)?.[1]||role)+'，请稍候…';liveSelected=null;renderBody();}
    const spec_id=specConfirmed&&specConfirmed.spec_id;
    try{
      const data=await liveRequest('/api/studio/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role,brief,spec_id}),timeoutMs:300000});
      if(!quiet)liveSelected=data.review;
      const h=await liveRequest('/api/studio/reviews');liveRecords=h.reviews||[];
      if(!quiet)liveMessage=data.review.status==='SUCCEEDED'?'真实模型调用已完成，等待人工评审':'真实模型调用失败，已记录失败原因';
      return data.review;
    }catch(e){if(!quiet)liveMessage='调用失败：'+e.message;return null;}
    finally{liveBusy=false;if(!quiet&&tab==='live')renderBody();}
  }
  async function runAllLive(brief){
    if(liveBusy)return;
    liveBusy=true;liveSelected=null;liveMessage='';renderBody();
    const done=[],failed=[];
    try{
      for(let i=0;i<LIVE_ROLES.length;i++){
        const [id,label]=LIVE_ROLES[i];
        liveMessage='正在发起第 '+(i+1)+'/'+LIVE_ROLES.length+' 个角色评审：'+label+'…';if(tab==='live')renderBody();
        const review=await runLive(id,brief,{quiet:true});
        if(review&&review.status==='SUCCEEDED')done.push(label);else failed.push(label);
        liveMessage=done.length?'已完成：'+done.join('、'):'';
        if(failed.length)liveMessage+=(liveMessage?'；':'')+'失败：'+failed.join('、');
        if(tab==='live')renderBody();
      }
      liveMessage+=(liveMessage?'；':'')+'全部 '+LIVE_ROLES.length+' 个角色已处理，共 '+done.length+' 条独立评审记录可逐条评审。';
    }finally{liveBusy=false;if(tab==='live')renderBody();}
  }
  async function decideLive(decision){
    if(!liveSelected||liveBusy)return;
    liveBusy=true;renderBody();
    try{const record=await liveRequest('/api/studio/reviews/'+encodeURIComponent(liveSelected.review_id)+'/decision',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision})});liveSelected=record.review;liveMessage='已留存人工决定：'+decision+'。建议需人工转录至需求或规划草案。';const h=await liveRequest('/api/studio/reviews');liveRecords=h.reviews||[];}catch(e){liveMessage=e.message;}finally{liveBusy=false;if(tab==='live')renderBody();}
  }
  async function retryLiveReview(review){
    if(liveBusy||!review)return;
    const brief=review.input&&review.input.brief_id?review.input:null;
    if(!brief){liveMessage='该评审缺少可重试的需求快照，请从项目输入重新发起。';renderBody();return;}
    await runLive(review.role,brief);
  }
  function applyKey(review,idx){return review.review_id+'#'+idx;}
  function currentIntakeBriefId(){try{return intake.buildBrief(intakeDraft).brief_id;}catch(_){return null;}}
  function reviewMatchesCurrent(review){
    const rb=review&&review.input&&review.input.brief_id;
    const cb=currentIntakeBriefId();
    return Boolean(cb&&rb&&rb===cb);
  }
  function findingTarget(review,finding){
    const reqId=String(finding.requirement_id||'').trim();
    const m=/REQ-?0*(\d+)/i.exec(reqId);
    const idx=m?parseInt(m[1],10)-1:-1;
    const draftReqs=(intakeDraft&&intakeDraft.features)||[];
    const reviewReqs=(review.input&&review.input.requirements)||[];
    const inReview=reviewReqs.find(r=>r.requirement_id===reqId);
    const feature=idx>=0?draftReqs[idx]:null;
    const title=inReview&&inReview.title?inReview.title:(feature&&feature.name)||reqId;
    const sameBrief=reviewMatchesCurrent(review);
    const titleOk=!inReview||!inReview.title||!feature||String(feature.name||'').trim()===String(inReview.title||'').trim();
    const matched=Boolean(sameBrief&&titleOk&&feature&&idx>=0&&idx<draftReqs.length);
    return {reqId,idx,title,feature,matched,sameBrief,titleOk,
      original:feature?String(feature.acceptance||''):'',
      suggestion:String(finding.suggestion||'').trim()};
  }
  function applyPicks(review){
    const findings=(review.result&&review.result.findings)||[];
    return findings.map((f,idx)=>({idx,finding:f,key:applyKey(review,idx),target:findingTarget(review,f)}))
      .filter(x=>x.target.matched&&x.target.suggestion&&reviewApplyPicked[x.key]!==false);
  }
  const SUPPLEMENT_TAG='【评审补充】';
  function normSuggestion(s){return String(s||'').replace(/[\s，,。；;：:、.!！?？"'“”‘’（）()\[\]【】]+/g,'').toLowerCase();}
  function mergeSuggestions(list){
    const out=[];
    list.forEach(raw=>{
      const s=String(raw||'').trim().replace(/[。；;\s]+$/,'');
      if(!s)return;
      const n=normSuggestion(s);
      if(out.some(o=>{const m=normSuggestion(o);return m===n||m.includes(n)||n.includes(m);}))return;
      out.push(s);
    });
    return out;
  }
  function supplementBlock(suggestions){
    const marks=['①','②','③','④','⑤','⑥','⑦','⑧','⑨','⑩'];
    return SUPPLEMENT_TAG+'\n'+suggestions.map((s,i)=>(marks[i]||('('+(i+1)+')'))+' '+s).join('\n');
  }
  function stripOldSupplement(text){const t=String(text||'');const i=t.indexOf(SUPPLEMENT_TAG);return i>=0?t.slice(0,i).trim():t.trim();}
  function groupedApplies(review){
    const map=new Map();
    applyPicks(review).forEach(({target,key})=>{
      if(!map.has(target.idx))map.set(target.idx,{idx:target.idx,title:target.title,feature:target.feature,original:target.original,items:[]});
      map.get(target.idx).items.push({key,suggestion:target.suggestion});
    });
    return [...map.values()].map(g=>({...g,clean:mergeSuggestions(g.items.map(i=>i.suggestion)),keys:g.items.map(i=>i.key)}));
  }
  function applyReviewToIntake(review){
    if(liveBusy||!review)return;
    const groups=groupedApplies(review).filter(g=>g.clean.length);
    if(!groups.length){liveMessage='没有选中可写入的建议（需能对应到当前项目需求且建议非空）。';if(tab==='live')renderBody();return;}
    reviewApplyUndo={intakeDraft:clone(intakeDraft),specConfirmed:clone(specConfirmed),activeReviewBrief:clone(activeReviewBrief),
      intakePreview:clone(intakePreview),specDraft:clone(specDraft),specMessage:specMessage};
    groups.forEach(g=>{
      const base=stripOldSupplement(g.original);
      g.feature.acceptance=base?(base+'\n'+supplementBlock(g.clean)):supplementBlock(g.clean);
    });
    safeWrite(INTAKE,intakeDraft);
    specConfirmed=null;safeWrite(SPEC,null);
    activeReviewBrief=null;intakePreview=null;specDraft=null;specDiscuss=null;specRounds=[];specFeedback='';specAutoGenerate=false;
    specBusy=false;
    stopSpecDiscussWatch();
    reviewApplyOpen=false;reviewApplyPicked={};
    const total=groups.reduce((n,g)=>n+g.clean.length,0);
    specMessage='已将 '+total+' 条建议按 '+groups.length+' 条需求整理写入「项目输入」的验收条件（已去重编号）。原规格已失效，请重新发起讨论并冻结。';
    setTab('spec');
  }
  function applyReviewDiff(review){
    if(!review||!review.result)return;
    reviewApplyOpen=!reviewApplyOpen;
    if(reviewApplyOpen){
      const findings=review.result.findings||[];
      findings.forEach((f,idx)=>{const t=findingTarget(review,f);const k=applyKey(review,idx);if(reviewApplyPicked[k]===undefined)reviewApplyPicked[k]=Boolean(t.matched&&t.suggestion);});
    }
    if(tab==='live')renderBody();
  }
  function undoReviewApply(){
    if(!reviewApplyUndo)return;
    const u=reviewApplyUndo;
    intakeDraft=u.intakeDraft;specConfirmed=u.specConfirmed;activeReviewBrief=u.activeReviewBrief;
    intakePreview=u.intakePreview;specDraft=u.specDraft;specMessage=u.specMessage;
    safeWrite(INTAKE,intakeDraft);safeWrite(SPEC,specConfirmed);
    reviewApplyUndo=null;reviewApplyOpen=false;reviewApplyPicked={};
    specMessage='已撤销上次建议写入，恢复原需求与规格。';
    renderBody();
  }
  function openProjectReview(task){
    if(!task||!task.spec||!task.specConfirmed)throw Error('请先人工确认规格');
    const baseline=task.spec.requirement_baseline;
    liveSelected=null;
    if(baseline && Array.isArray(baseline.requirements) && baseline.requirements.length){
      activeReviewBrief={brief_id:baseline.brief_id,project_name:task.taskName,goal:baseline.project_goal,
        target_users:baseline.target_users,constraints:baseline.constraints,template_id:baseline.template_id,
        template_version:baseline.template_version,requirements:clone(baseline.requirements)};
      notice='已载入当前任务的已确认需求基线。';
      global.P5ActivatePage('studio');setTab('live');refreshLive();return;
    }
    // An older free-text task does not yet have traceable acceptance IDs.
    // Preserve user text, ask for acceptance criteria rather than inventing them.
    const desc=String(task.idea?.text||task.spec.description||'');
    const lines=desc.split(/\r?\n/).map(v=>v.trim()).filter(Boolean);
    intakeDraft=intake.initial();intakeDraft.name=task.taskName;intakeDraft.goal=desc;
    if(intake.templates.some(t=>t.id===task.templateId))intakeDraft.template=task.templateId;
    intakeDraft.features=(lines.length>1?lines.slice(1,(intake.maxFeatures||30)+1):['']).map(name=>({name,acceptance:''}));
    intakePreview=null;activeReviewBrief=null;notice='已保留旧任务文本。请补齐每项功能及验收条件，再生成草案并进入真实模型评审。';
    safeWrite(INTAKE,intakeDraft);global.P5ActivatePage('studio');setTab('intake');
  }
  function briefForSpec(){
    if(activeReviewBrief&&Array.isArray(activeReviewBrief.requirements))return activeReviewBrief;
    if(intakePreview&&intakePreview.brief)return intakePreview.brief;
    try{return intake.buildBrief(intakeDraft);}catch(_){return null;}
  }
  function renderSpecConfirm(){
    const p=E('div','studio-view');
    append(p,E('div','studio-eyebrow','02 / SPEC CONFIRMATION'),E('h3','','规格确认'),
      E('p','','先由五个角色（产品 / 架构 / 开发 / 测试 / 体验）围绕上一步的需求提案、交叉质疑并形成共识，再由 AI 依据共识生成 Design Spec 草案与需求汇总。你核对并冻结后，才可进入「真实模型评审」。未配置密钥时由本地规则演示，流程一致。'));
    p.appendChild(badge('规格确认 · 人工门禁','warning'));
    const brief=briefForSpec();
    if(!brief){append(p,E('p','st-intake-problem',specMessage),btn('返回项目输入',()=>setTab('intake'),'st-primary'));body.replaceChildren(p);return;}
    append(p,E('h3','','待确认需求 · '+brief.project_name),E('p','',brief.brief_id+' · '+(brief.requirements||[]).length+' 条需求'));
    const src=E('div','st-intake-trace');
    (brief.requirements||[]).forEach(r=>append(src,append(E('div','st-intake-trace-row'),E('b','',r.requirement_id+'  '+r.title),E('small','',r.acceptance_id+'  '+r.acceptance_criteria))));p.appendChild(src);

    const online=E('input');online.type='checkbox';online.checked=Boolean(specDiscuss?.online);
    const modeLabel=E('label','check');append(modeLabel,online,E('span','','使用在线模型讨论'));
    const discussBtn=btn(specDiscuss?'重新发起五角色讨论':'发起五角色讨论',async()=>{
      if(specBusy)return;specBusy=true;specMessage='';renderBody();
      try{
        const r=await discussApi('/api/final/discussions',{idea:brief.project_name+'：'+(brief.goal||''),brief,mode:online.checked?'model':'local'});
        specDiscuss=r;specDiscuss.online=online.checked;specDraft=null;specRounds=[];specFeedback='';specAutoGenerate=false;
        specMessage='讨论已发起，正在等待五个角色提案与互评…';
      }catch(e){specMessage='发起讨论失败：'+e.message;}
      finally{specBusy=false;renderBody();}
    },'st-primary');discussBtn.disabled=specBusy;
    const actions=E('div','studio-tools');append(actions,discussBtn,modeLabel,btn('返回项目输入',()=>setTab('intake')));p.appendChild(actions);
    if(reviewApplyUndo){const u=E('div','studio-tools');append(u,btn('撤销上次评审建议写入',()=>undoReviewApply(),'st-danger'));p.appendChild(u);}
    append(p,E('p','',specMessage||''));

    if(specDiscuss){
      const rec=specDiscuss;
      append(p,E('h4','','① 五角色讨论 · 第 '+(rec.revision||1)+' 轮'),
        E('div','st-run-notice',(rec.mode==='model'?'在线模型':'本地规则')+' · '+(DISCUSS_STAGES[rec.status]||rec.status)+(rec.error?' · '+rec.error:'')));
      if(rec.proposals&&rec.proposals.length){
        append(p,E('div','','角色独立提案：'));
        rec.proposals.forEach(it=>p.appendChild(discussCard(DISCUSS_ROLES[it.role]||it.role,it.points)));
      }
      if(rec.critiques&&rec.critiques.length){
        append(p,E('div','','交叉质疑与建议：'));
        rec.critiques.forEach(it=>p.appendChild(discussCard((DISCUSS_ROLES[it.author]||it.author)+' → '+(DISCUSS_ROLES[it.target]||it.target),[it.concern,it.suggestion])));
      }
      if(rec.consensus){
        append(p,E('h4','','② 讨论共识（需求基线）'));
        (rec.consensus.requirements||[]).forEach(it=>p.appendChild(discussCard(it.title,[it.acceptance])));
        if(rec.consensus.decisions&&rec.consensus.decisions.length)p.appendChild(discussCard('讨论取舍',rec.consensus.decisions));
        if(rec.consensus.open_questions&&rec.consensus.open_questions.length){
        p.appendChild(openQuestionsCard(rec.consensus.open_questions));
        // 批量处理待澄清项：确认后答案会随规格生成写入 Spec
        const batch=E('div','st-oq-batch');
        append(batch,E('div','st-oq-batch-label','批量处理待澄清项'));
        const row=E('div','studio-tools');
        append(row,
          btn('全部确认并重新生成规格草案',()=>{
            ensureClarifications().forEach(c=>{if(c.status==='pending'||c.status==='skipped'){c.status='recommended';c.answer=c.recommendation||DEFAULT_RECOMMENDATION;}});
            if(tab==='spec')renderBody();
            generateSpecDraft();
          },'st-primary'),
          btn('跳过未确认项',()=>{
            ensureClarifications().forEach(c=>{if(c.status==='pending'){c.status='skipped';c.answer='';}});
            specMessage='未确认项已跳过，将按当前讨论结果生成规格草案。';
            if(tab==='spec')renderBody();
            generateSpecDraft();
          }),
          btn('返回修改需求',()=>setTab('intake')));
        batch.appendChild(row);
        p.appendChild(batch);
      }
      }
    }

    if(specDiscuss&&specDiscuss.consensus&&['AWAITING_APPROVAL','DESIGN_REVIEW','APPROVED'].includes(specDiscuss.status)){
      const gen=btn(specBusy?'正在生成规格…':(specDraft?'重新生成规格草案':'③ 依据讨论生成规格'),()=>generateSpecDraft(),'st-primary');gen.disabled=specBusy;
      const row=E('div','studio-tools');append(row,gen);p.appendChild(row);
    }else if(!specDiscuss){
      append(p,E('div','st-empty','先点击「发起五角色讨论」，让五个角色围绕需求提案、互评并形成共识。'));
    }

    if(specDraft&&specDraft.spec_id!==specConfirmed?.spec_id){
      const spec=specDraft;
      append(p,E('h4','','Design Spec 草案 · '+spec.spec_id));
      const summaryBox=E('div','spec-summary-box');
      append(summaryBox,E('div','spec-summary-title','需求汇总'),
        E('p','',(spec.context?.spec_summary)||spec.description||''));
      if(spec.context?.ai_design_summary)append(summaryBox,E('p','spec-summary-design','设计说明：'+spec.context.ai_design_summary));
      p.appendChild(summaryBox);
      const list=E('div','st-intake-trace');
      (spec.requirements||[]).forEach(r=>append(list,append(E('div','st-intake-trace-row'),E('b','',r.requirement_id+'  '+r.title),E('small','',(r.description||'')+'  · '+(r.acceptance_ids||[]).join('、')))));p.appendChild(list);
      append(p,E('div','st-intake-output','阶段：'+(spec.stages||[]).map(s=>s.name).join(' → ')));

      if(specRounds.length>1||specDiscuss){
        const hist=E('div','st-timeline');
        specRounds.forEach((r,i)=>append(hist,append(E('div','st-timeline-row'),E('b','第 '+r.revision+' 轮'),
          E('span','',(r.feedback?'意见：'+r.feedback:'初次讨论')+' · '+(r.spec_id||'未生成规格')))));
        append(p,E('h4','','版本记录'),hist);
      }
      const fbWrap=E('div','st-intake-feature');
      const fbLabel=E('label','','对规格提意见（可重新生成）');
      const fbInput=E('textarea');fbInput.rows=3;fbInput.value=specFeedback;
      fbInput.placeholder='例如：删除“按课程筛选”这条；把“站内聊天”改为“留言”；增加“订单导出”。留空则仅重新讨论。';
      fbInput.addEventListener('input',()=>{specFeedback=fbInput.value;});
      append(fbLabel,fbInput);fbWrap.appendChild(fbLabel);p.appendChild(fbWrap);
      const reviseBtn=btn(specBusy?'正在重议…':'按意见重新生成',async()=>{
        if(specBusy||!specDiscuss)return;specBusy=true;renderBody();
        try{
          const r=await discussApi('/api/final/discussions/'+specDiscuss.id+'/revise',
            {feedback:specFeedback,operator:'规格评审'});
          specDiscuss=r;specDraft=null;specFeedback='';specAutoGenerate=false;
          if(!specRounds.some(x=>x.id===r.id))specRounds.push({id:r.id,revision:r.revision||1,feedback:r.feedback||'',consensus:r.consensus||null,spec_id:null});
          const ready=r.consensus&&['AWAITING_APPROVAL','DESIGN_REVIEW','APPROVED'].includes(r.status);
          if(ready){specBusy=false;await generateSpecDraft();}
          else{specAutoGenerate=true;specMessage='已按意见发起第 '+(r.revision||1)+' 轮讨论，共识生成后将自动重新生成规格…';}
        }catch(e){specMessage='重新生成失败：'+e.message;}
        finally{specBusy=false;renderBody();}
      },'st-primary');reviseBtn.disabled=specBusy;
      p.appendChild(reviseBtn);

      const confirmBtn=btn(specBusy?'正在冻结…':'确认并冻结规格',async()=>{
        if(specBusy)return;specBusy=true;renderBody();
        try{
          const confirmed_at=new Date().toISOString();
          const eff=specBriefFromConsensus(brief,specDiscuss&&specDiscuss.consensus);
          const baseline={...eff,baseline_status:'CONFIRMED',spec_id:spec.spec_id,confirmed_at,revision:(specDiscuss?.revision||1)};
          const rec=await liveRequest('/api/specs/confirm',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({spec_id:spec.spec_id,task_id:brief.brief_id,title:spec.title,confirmed_at,stages:spec.stages,requirement_baseline:baseline})});
          specConfirmed=rec;safeWrite(SPEC,rec);activeReviewBrief=baseline;
          specDraft=null;specMessage='规格 '+spec.spec_id+' 已冻结，可进入真实模型评审。';
          notice=specMessage;setTab('live');refreshLive();
        }catch(e){specMessage='冻结规格失败：'+e.message;renderBody();}
        finally{specBusy=false;}
      },'st-primary');confirmBtn.disabled=specBusy;
      const row=E('div','studio-tools');append(row,confirmBtn,btn('下载规格草案',()=>download(spec.spec_id+'.json',JSON.stringify(spec,null,2))));p.appendChild(row);
    }

    if(specConfirmed){
      const same=specConfirmed.requirement_baseline&&specConfirmed.requirement_baseline.brief_id===brief.brief_id;
      if(same){
        append(p,E('h4','','已冻结规格'),E('div','st-run-notice',specConfirmed.spec_id+' · '+specConfirmed.title+' · 冻结于 '+specConfirmed.confirmed_at));
        const row=E('div','studio-tools');
        append(row,btn('进入真实模型评审',()=>{setTab('live');refreshLive();},'st-primary'),
          btn('重新讨论并生成',()=>{specConfirmed=null;safeWrite(SPEC,null);specDraft=null;specDiscuss=null;specRounds=[];specFeedback='';specAutoGenerate=false;stopSpecDiscussWatch();specMessage='已清除确认，可重新发起讨论。';renderBody();},'st-danger'));
        p.appendChild(row);
      }else{
        append(p,E('p','st-intake-problem','你修改过项目需求，当前需求与之前冻结的规格不是同一版本，不能继续使用旧规格。请选择下方一种处理方式。'));
        append(p,E('p','st-hint-mono','当前需求：'+brief.brief_id+'　·　已冻结规格：'+(specConfirmed.requirement_baseline?.brief_id||'—')));
        const conflictRow=E('div','studio-tools');
        append(conflictRow,
          btn('清除旧规格，按当前需求重新生成',()=>{
            specConfirmed=null;safeWrite(SPEC,null);specDraft=null;specDiscuss=null;specRounds=[];specFeedback='';specAutoGenerate=false;
            stopSpecDiscussWatch();specMessage='已清除旧规格，请针对当前需求重新发起讨论并冻结。';renderBody();
          },'st-primary'),
          btn('返回项目输入',()=>setTab('intake')));
        p.appendChild(conflictRow);
      }
    }else if(!specDraft){
      append(p,E('div','st-empty','尚未生成或冻结规格。先发起五角色讨论，再依据共识生成规格。'));
    }
    body.replaceChildren(p);
    watchSpecDiscuss();
  }
  let liveBatchOpen={};
  function groupReviewBatches(records){
    const rows=[...(records||[])].sort((a,b)=>String(b.created_at||'').localeCompare(String(a.created_at||'')));
    const batches=[];
    rows.forEach(r=>{
      const brief=r.brief_id||('TIME:'+String(r.created_at||'').slice(0,13));
      const t=Date.parse(r.created_at||'')||0;
      const last=batches.length?batches[batches.length-1]:null;
      if(last&&last.brief===brief&&last.newest-t<=120000){
        last.items.push(r);last.newest=Math.min(last.newest,t);last.oldest=Math.max(last.oldest,t);
      }else{
        batches.push({brief,project:r.project_name,items:[r],newest:t,oldest:t});
      }
    });
    return batches;
  }
  function renderLive(){
    const p=E('div','studio-view');
    append(p,E('div','studio-eyebrow','REAL MODEL / HUMAN REVIEW'),E('h3','','真实模型分析与评审'),E('p','','本页调用后端环境中配置的 API 对项目需求做一次评审，只返回改进建议，不自动执行代码。项目输入会发送给你配置的模型服务。'));
    const tools=E('div','studio-tools');append(tools,btn('检测后端与刷新记录',refreshLive,'st-primary'),btn('返回规格确认',()=>setTab('spec')));p.appendChild(tools);
    append(p,E('p','',liveMessage));
    if(liveConfig)p.appendChild(badge(liveConfig.configured?'已配置 · '+liveConfig.model:'未配置密钥',liveConfig.configured?'':'warning'));
    let brief=null;
    try{brief=activeReviewBrief||intakePreview?.brief||intake.buildBrief(intakeDraft);}catch(_){}
    const baseline=specConfirmed&&specConfirmed.requirement_baseline;
    const confirmed=Boolean(baseline&&brief&&baseline.brief_id===brief.brief_id&&specConfirmed.spec_id);
    append(p,E('h3','','当前项目'));
    if(liveConv){
      const convBox=E('div',liveConv.converged?'st-run-notice':'st-intake-output');
      append(convBox,E('b','',liveConv.converged?'评审已收敛':'评审进度说明'));
      // 说明两个不同的概念：角色评审（每次都会跑 4 个角色）与轮次收敛（判断是否值得继续）
      append(convBox,E('div','','本次评审由 4 个角色（产品 / 架构 / 规划 / 验收）从各自角度各看一遍，属于同一次评审。'));
      const msg=String(liveConv.message||'');
      const friendly=msg.replace('至少需要两轮评审才能判断是否收敛。','这是第 1 轮。多跑几轮、当新建议大多在重复旧建议时，系统会提示可以收尾；这不是必须，随时可人工决定。');
      append(convBox,E('div','',friendly));
      if(liveConv.rounds&&liveConv.rounds>1)append(convBox,E('div','','已完成 '+liveConv.rounds+' 轮 · 新建议与之前的重合度 '+Math.round((liveConv.overlap||0)*100)+'%。'));
      if(liveConv.converged&&(liveConv.samples||[]).length){
        const sl=E('div','st-intake-trace');
        liveConv.samples.forEach(s=>append(sl,append(E('div','st-intake-trace-row'),E('small','',s))));
        convBox.appendChild(sl);
      }
      p.appendChild(convBox);
    }
    if(!confirmed){
      append(p,E('p','st-intake-problem','规格尚未确认：进入真实模型评审前，必须先在「规格确认」页由 AI 生成规格并由你冻结。'));
      p.appendChild(btn('前往规格确认',()=>setTab('spec'),'st-primary'));
    }else if(brief){
      append(p,E('p','',brief.project_name+' · '+brief.brief_id+' · '+brief.requirements.length+' 条需求 · 已冻结规格 '+specConfirmed.spec_id));
      if(specConfirmed.title)append(p,E('div','st-intake-output','规格标题：'+specConfirmed.title));
      const disabled=liveBusy||(liveConfig&&!liveConfig.configured);
      const allBtn=btn(liveBusy?'评审中…':'发起评审',()=>runAllLive(baseline),'st-primary');allBtn.disabled=disabled;p.appendChild(allBtn);
      p.appendChild(E('p','','调用模型对项目需求做一次评审，生成评审记录；可查看建议并作出人工决定。'));
    }else p.appendChild(E('div','st-empty','请先在项目输入页填写完整的需求与验收条件并确认规格。'));
    if(liveBusy){
      const busy=E('div','studio-tools');
      append(busy,E('p','',liveMessage||'处理中，请勿重复触发。等待真实服务响应。'));
      append(busy,btn('重置评审状态',()=>{liveBusy=false;liveMessage='已重置评审状态，可重新发起；服务端可能仍在跑上一批，请稍后刷新记录核对。';renderBody();},'st-danger'));
      p.appendChild(busy);
    }
    if(liveSelected){
      const r=liveSelected;
      append(p,E('h3','','评审详情'),E('p','',r.review_id+' · '+r.status+' · '+r.model+' · '+(r.duration_ms??'—')+' ms'));
      if(r.error){
        p.appendChild(E('p','st-intake-problem',r.error));
        if(r.status==='FAILED'){const rb=btn('重新发起评审',()=>r.merged?runAllLive(baseline):retryLiveReview(r),'st-primary');rb.disabled=liveBusy;p.appendChild(rb);}
      }
      if(r.result){
        append(p,E('h4','','模型摘要'),E('p','',r.result.summary));
        const list=E('div','st-intake-trace');
        (r.result.findings||[]).forEach(f=>append(list,append(E('div','st-intake-trace-row'),E('b','',f.requirement_id||'通用建议'),E('small','',f.issue),E('small','','建议：'+f.suggestion))));p.appendChild(list);
        const findings=(r.result.findings||[]);
        if(findings.length){
          const groups=groupedApplies(r).filter(g=>g.clean.length);
          p.appendChild(btn(reviewApplyOpen?'收起采纳预览':'一键采纳到需求（'+groups.length+' 条需求可写入）',()=>applyReviewDiff(r),'st-primary'));
          p.appendChild(E('p','','按需求合并建议、自动去重并编号成「评审补充」条目；写入后当前规格会失效，需重新讨论并冻结。可撤销。'));
          if(reviewApplyOpen){
            const box=E('div','st-timeline');
            groups.forEach(g=>{
              const checked=g.keys.some(k=>reviewApplyPicked[k]!==false);
              const cb=E('input');cb.type='checkbox';cb.checked=checked;
              cb.addEventListener('change',()=>{g.keys.forEach(k=>{reviewApplyPicked[k]=cb.checked;});});
              const row=append(E('div','st-timeline-row'),cb,E('div'));
              const base=stripOldSupplement(g.original);
              append(row.lastChild,E('b','',('REQ-'+String(g.idx+1).padStart(3,'0'))+'  '+g.title),
                E('div','st-intake-output','原：'+(base||'（空）')),
                E('div','st-intake-output','整理后新增：'),
                E('pre','',supplementBlock(g.clean)));
              box.appendChild(row);
            });
            findings.forEach((f,idx)=>{
              const t=findingTarget(r,f);
              if(t.matched&&t.suggestion)return;
              const why=!t.sameBrief?'该评审属于其他项目/需求版本，不能写入当前项目':(!t.titleOk?'需求标题与当前项目不一致，已跳过':(!t.suggestion?'无可写入的建议':'无法对应当前项目需求'));
              append(box,append(E('div','st-timeline-row'),E('b','',t.reqId||'通用建议'),E('span','',why+'，将跳过')));
            });
            p.appendChild(box);
            if(groups.length){const applyBtn=btn('确认整理写入选中需求',()=>applyReviewToIntake(r),'st-primary');applyBtn.disabled=liveBusy;p.appendChild(applyBtn);}
            else p.appendChild(E('div','st-empty','当前项目需求与本次评审不一致，无法自动写入。'));
          }
        }
        (r.result.next_steps||[]).forEach(s=>p.appendChild(E('div','st-intake-output',s)));
        append(p,E('h4','','观测数据'),E('pre','',JSON.stringify({call_id:r.result.call_id,request_ref:r.result.request_ref,response_ref:r.result.response_ref,usage:r.usage,decision:r.decision,created_at:r.created_at,decision_at:r.decision_at},null,2)));
        if(!r.decision){const d=E('div','studio-tools');const accept=btn('接受建议（人工）',()=>decideLive('ACCEPTED'),'st-primary'),reject=btn('驳回建议（人工）',()=>decideLive('REJECTED'),'st-danger');accept.disabled=reject.disabled=liveBusy;append(d,accept,reject);p.appendChild(d);}
        else p.appendChild(badge('人工决定：'+r.decision,r.decision==='REJECTED'?'warning':''));
        p.appendChild(btn('导出评审记录',()=>download(r.review_id+'.json',JSON.stringify(r,null,2))));
      }
    }
    append(p,E('h3','','真实模型调用历史'));
    if(!liveRecords.length)p.appendChild(E('div','st-empty','暂无记录，请刷新或发起真实调用。'));
    const openDetail=async(r)=>{try{const d=await liveRequest('/api/studio/reviews/'+encodeURIComponent(r.review_id));liveSelected=d.review;reviewApplyOpen=false;}catch(e){liveMessage=e.message;}if(tab==='live')renderBody();};
    const openBatch=async(batch)=>{
      try{
        const details=await Promise.all(batch.items.map(r=>liveRequest('/api/studio/reviews/'+encodeURIComponent(r.review_id)).then(d=>d.review)));
        const oks=details.filter(d=>d&&d.status==='SUCCEEDED');
        const base=details[0]||batch.items[0];
        const findings=oks.flatMap(d=>(d.result&&d.result.findings)||[]);
        const steps=oks.flatMap(d=>(d.result&&d.result.next_steps)||[]);
        const summary=oks.map(d=>(d.result&&d.result.summary)||'').filter(Boolean).join('\n');
        const errors=details.filter(d=>d&&d.error).map(d=>d.error);
        liveSelected={...base,review_id:'REV-'+(batch.brief)+'-'+batch.newest,
          status:oks.length?'SUCCEEDED':'FAILED',
          duration_ms:details.reduce((n,d)=>n+(d&&d.duration_ms||0),0),
          result:oks.length?{summary,findings,next_steps:steps}:null,
          error:errors.length?errors.join('；'):null,merged:true};
        reviewApplyOpen=false;
      }catch(e){liveMessage='读取评审结果失败：'+e.message;}
      if(tab==='live')renderBody();
    };
    groupReviewBatches(liveRecords).forEach(batch=>{
      const when=new Date(batch.newest).toLocaleString();
      const ok=batch.items.filter(r=>r.status==='SUCCEEDED').length;
      const label=ok===batch.items.length?'已完成':(ok?'部分完成':'失败');
      const summary=batch.items.length===1
        ?(batch.items[0].review_id+' · '+label+' · '+(batch.items[0].duration_ms??'—')+' ms')
        :(when+' · '+batch.items.length+' 条评审合并 · '+label);
      append(p,append(E('div','st-history-item'),
        append(E('div'),E('b','',batch.project+' · 评审记录'),E('small','',summary)),
        btn('详情',()=>batch.items.length===1?openDetail(batch.items[0]):openBatch(batch))));
    });
    body.appendChild(p);
  }

  let versions=[], trials=[], currentTrial=null, trialBusy=false, trialMessage='', autoBusy=false;
  let autoRunActive=false; // 一键跑通会话：人工门禁通过后自动续跑直到完成
  const trialLabels={READY:'待推进',RUNNING:'进行中',PAUSED:'暂停',WAITING_HUMAN:'待人工确认',PENDING:'待调度',PASSED:'检查通过',COMPLETED:'完成',REJECTED:'驳回',FAILED:'开发失败',FAILED_TEST:'测试失败'};
  const eventLabels={TRIAL_CREATED:'创建试运行',PAUSED:'暂停',RESUMED:'恢复',NODE_STARTED:'调度节点',NODE_CHECKED:'依赖检查通过',HUMAN_GATE:'等待人工确认',APPROVED:'人工通过',REJECTED:'人工驳回',TRIAL_COMPLETED:'试运行完成',DEV_FAILED:'开发失败',DEV_FALLBACK:'本地规则补跑',DEV_RETRY:'重试开发',TEST_PASSED:'测试通过',TEST_FAILED:'测试失败',TEST_RETRY:'重试测试'};
  const trialPath='/api/studio/workflow-trials', versionPath='/api/studio/workflow-versions';
  const DELIVERY_TIMEOUT_MS=600000;
  const trialPost=(path,data,timeoutMs)=>liveRequest(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data),timeoutMs});
  async function refreshTrials(){
    const [revisions,runs]=await Promise.all([liveRequest(versionPath),liveRequest(trialPath)]);
    versions=revisions.versions;
    trials=runs.trials;
  }
  async function openTrials(){
    setTab('trials');
    await runTrialAction(refreshTrials);
  }
  async function runTrialAction(action){
    if(trialBusy)return;
    trialBusy=true;
    trialMessage='';
    if(tab==='trials')renderBody();
    try{await action();}
    catch(error){trialMessage=error.message;}
    finally{trialBusy=false;if(tab==='trials')renderBody();}
  }
  function impact(before,after){
    const previous=new Map(before.tasks.map(t=>[t.task_id,t]));
    const next=new Map(after.tasks.map(t=>[t.task_id,t]));
    const semantics=t=>t&&JSON.stringify([t.title,t.role,t.deliverable,t.description,t.acceptance_criteria,t.model_profile,t.test_suite||'',t.priority,[...t.dependencies].sort(),[...(t.requirement_ids||[])].sort()]);
    const changed=[...new Set([...previous.keys(),...next.keys()])].filter(id=>semantics(previous.get(id))!==semantics(next.get(id)));
    const affected=new Set(changed);
    for(const id of affected){
      for(const t of [...previous.values(),...next.values()]){
        if(t.dependencies.includes(id))affected.add(t.task_id);
      }
    }
    return {changed,downstream:[...affected].filter(id=>!changed.includes(id))};
  }
  let selectedTrialNode=null, selectedAuditFilter='all', currentDeliverable=null, deliveryBusy=false;
  let runtimeMode=null;
  async function loadRuntimeMode(){try{runtimeMode=await liveRequest('/api/studio/runtime-mode');}catch(_){runtimeMode=null;}return runtimeMode;}
  let deliveryVersions=[], deliveryFeedback='';
  let autoStages=[];
  let trialStatusFilter='all', trialOnlyCurrent=false, trialShowAll=false;
  const trialStatusGroups={COMPLETED:'完成',FAILED:'失败',FAILED_TEST:'失败',REJECTED:'失败',RUNNING:'进行中',PAUSED:'进行中',WAITING_HUMAN:'待人工',READY:'待推进',PENDING:'待推进'};
  const trialStatusGroup=status=>trialStatusGroups[status]||'其他';
  const nodeReviewRoles={requirement:'需求评审',architect:'架构评审',decomposer:'规划评审','quality-gate':'质量评审',qa:'质量评审'};
  async function loadDeliveryVersions(trialId){
    try{
      const r=await apiFetch(trialPath+'/'+encodeURIComponent(trialId)+'/deliverable/versions',{cache:'no-store'});
      if(r.ok){const d=await r.json();deliveryVersions=d.versions||[];}
      else deliveryVersions=[];
    }catch(_){deliveryVersions=[];}
  }
  async function loadExistingDelivery(trial){
    if(!trial||trial.status!=='COMPLETED'){
      currentDeliverable=null;deliveryVersions=[];return;
    }
    const url=trialPath+'/'+encodeURIComponent(trial.id)+'/deliverable';
    try{
      const data=await liveRequest(url);
      if(trial.id!==currentTrial?.id)return;
      currentDeliverable=data.deliverable;
      await loadDeliveryVersions(trial.id);
      if(trial.id!==currentTrial?.id)return;
      try{
        const runtime=await liveRequest(url+'/run');
        if(currentDeliverable?.trial_id===trial.id)currentDeliverable.runtime=runtime;
      }catch(_){/* 运行状态读取失败不影响交付物展示 */}
    }catch(error){
      if(/尚未生成交付物/.test(error.message)){
        currentDeliverable=null;deliveryVersions=[];
      }
    }
  }
  function deliveryPanel(delivery,onChanged){
    const panel=E('section','st-run-panel st-run-audit');
    const runtime=delivery.runtime||{};
    append(panel,E('h4','','源码与可运行交付 · '+(delivery.project||delivery.trial_id)));
    append(panel,E('p','','以下文件已落盘到后端 artifacts/deliverables/'+delivery.trial_id+'，可单独启动，不依赖工作台进程。'));
    const meta=E('dl','st-node-meta');
    for(const [label,value] of [['启动命令',delivery.run||'python app.py'],
      ['访问地址',runtime.url||delivery.url||'—'],
      ['运行状态',runtime.running?'运行中 · 端口 '+runtime.port:'未运行'],
      ['生成模式',delivery.mode||'—'],['文件数量',(delivery.files||[]).length]]){
      append(meta,E('dt','',label),E('dd','',String(value)));
    }
    panel.appendChild(meta);
    const tools=E('div','studio-tools');
    tools.appendChild(btn(runtime.running?'重启应用':'启动应用',()=>onChanged('run'),'st-primary'));
    if(runtime.running){
      tools.appendChild(btn('停止应用',()=>onChanged('stop')));
      tools.appendChild(btn('打开应用',()=>global.open(runtime.url,'_blank')));
    }
    for(const name of delivery.files||[]){
      const type=name.endsWith('.html')?'text/html':'text/plain';
      tools.appendChild(btn('下载 '+name,()=>download(name,delivery.contents?.[name]||'',type)));
    }
    tools.appendChild(btn('下载交付清单',()=>download('deliverable.json',JSON.stringify(delivery,null,2))));
    panel.appendChild(tools);

    // 按意见重新生成 + 版本回退
    const tune=E('div','st-run-evidence');
    append(tune,E('h4','','调整产物'),E('p','','对界面不满意？写下意见（如「卡通换成小猫」「颜色再深一点」「加个统计图表」），重新生成并保留历史版本，可随时回退。'));
    const fb=E('textarea');fb.rows=3;fb.placeholder='输入修改意见…';fb.value=deliveryFeedback;
    const tuneBtns=E('div','studio-tools');
    const regen=btn('按意见重新生成',()=>onChanged('regenerate',{feedback:fb.value}),'st-primary');
    fb.addEventListener('input',()=>{deliveryFeedback=fb.value;regen.disabled=deliveryBusy||!fb.value.trim();});
    tune.appendChild(fb);
    regen.disabled=deliveryBusy||!fb.value.trim();
    tuneBtns.appendChild(regen);
    tune.appendChild(tuneBtns);
    if(deliveryVersions.length){
      const vl=E('div','st-intake-trace');
      append(vl,E('b','','历史版本（可回退）'));
      deliveryVersions.forEach(v=>{
        const row=append(E('div','st-intake-trace-row'),E('span','',v.version+(v.feedback?' · '+v.feedback:'')+(v.files_ok?'':'（文件不全）')));
        if(v.files_ok)append(row,btn('回退到此版',()=>onChanged('rollback',{version:v.version})));
        vl.appendChild(row);
      });
      tune.appendChild(vl);
    }
    panel.appendChild(tune);

    for(const name of delivery.files||[]){
      const box=E('details','st-run-evidence');
      box.open=name==='README.md';
      append(box,E('summary','',name),E('pre','',delivery.contents?.[name]||'（内容未找到）'));
      panel.appendChild(box);
    }
    return panel;
  }
  function renderTrials(){
    // 提前检查交付前置条件（真实开发 Agent 是否启用），避免用户走到最后才失败
    if(runtimeMode===null){loadRuntimeMode().then(()=>{if(tab==='trials')renderBody();});}
    const view=E('div','studio-view st-run-workbench');
    function action(label,handler,cls){
      const button=btn(label,()=>runTrialAction(handler),cls);
      button.disabled=trialBusy;
      return button;
    }
    const heading=E('header','st-run-header');
    append(heading,append(E('div'),E('h3','','运行工作台'),E('p','','锁定工作流版本，推进依赖与人工门禁，复查节点证据。')));
    const lock=action('锁定当前草稿',async()=>{
      const checked=validate(graph);
      if(!checked.valid)throw Error(checked.issues.join('；'));
      const candidates=[activeReviewBrief,intakePreview?.brief,intake.validateBrief(intakeDraft).valid?intake.buildBrief(intakeDraft):null].filter(Boolean);
      // 优先用与画布同源的规格；否则用当前规格（让锁定总能固化并同步到当前项目）。
      const brief=candidates.find(c=>c.brief_id===graph.brief_id)||candidates[0]||null;
      const snapshot=clone(graph);
      if(brief){
        // 同源规格（brief_id 与画布一致）仍走严格追溯门禁；
        // 跨源时（当前规格锁定到通用草稿）跳过追溯，仅固化规格以支持「锁定后切换」。
        if(brief.brief_id&&brief.brief_id===graph.brief_id){
          const trace=intake.validateTrace(brief,graph);
          if(!trace.valid)throw Error(trace.issues.join('；'));
        }
        const {brief_id,project_name,goal,target_users,constraints,template_id,template_version,requirements}=brief;
        snapshot.review_brief={brief_id,project_name,goal,target_users,constraints,template_id,template_version,requirements};
      }
      const {version}=await trialPost(versionPath,{graph:snapshot});
      trialMessage='已锁定 v'+version.revision+' · '+version.digest.slice(0,12);
      // 锁定后同步前面各页面：以刚固化的规格为准，让项目输入/规格确认/评审都指向本项目。
      if(snapshot.review_brief&&snapshot.review_brief.requirements&&snapshot.review_brief.requirements.length){
        adoptProjectBrief({brief:snapshot.review_brief,trial_id:version.id||version.graph_key||''});
        trialMessage+=' · 已同步项目规格到前面页面';
      }
      await refreshTrials();
    },'st-primary');
    append(heading,append(E('div','studio-tools'),action('刷新',async()=>{
      await refreshTrials();
      if(currentTrial){
        currentTrial=(await liveRequest(trialPath+'/'+encodeURIComponent(currentTrial.id))).trial;
        if(!runtimeView||runtimeView.trialId!==currentTrial.id)setRuntimeTrial(currentTrial,null,false);
        if(currentTrial.status==='COMPLETED'&&currentDeliverable?.trial_id!==currentTrial.id)await loadExistingDelivery(currentTrial);
        if(currentTrial.status!=='COMPLETED'){currentDeliverable=null;deliveryVersions=[];}
      }
    }),lock));
    append(view,heading);
    if(autoStages.length){
      const box=E('div','st-stage-feedback');
      box.setAttribute('role','status');
      append(box,E('div','st-stage-feedback-head',trialMessage||'自动推进进度'));
      for(const item of autoStages){
        const row=E('div','st-stage-feedback-row '+item.state);
        append(row,E('span','st-stage-feedback-state',AUTO_STAGE_LABELS[item.state]||item.state),
          E('strong','',item.label),E('small','',item.detail||''));
        box.appendChild(row);
      }
      append(view,box);
    }else if(trialBusy||trialMessage){
      const notice=E('p','st-run-notice',trialBusy?'正在处理…':trialMessage);
      notice.setAttribute('role','status');
      append(view,notice);
    }
    const layout=E('div','st-run-layout'), library=E('aside','st-run-side'), main=E('section','st-run-main');
    const sideControls=E('div','st-run-side-controls');
    append(layout,library,main);
    append(view,layout);

    append(library,sideControls);
    const latest=versions.find(version=>version.graph_key===graph.graph_id);
    if(latest){
      const changed=impact(latest.snapshot,graph);
      append(library,E('h4','','草稿影响'),E('p','','与 v'+latest.revision+' 对比'),
        E('p','','变更 '+(changed.changed.join('、')||'无')),E('p','','下游 '+(changed.downstream.join('、')||'无')));
    }
    append(library,E('h4','','已锁定版本'));
    if(!versions.length)append(library,E('p','','暂无版本记录'));
    for(const version of versions){
      const row=E('div','st-run-list-item');
      append(row,E('strong','',version.snapshot.name||version.graph_key),
        E('small','','v'+version.revision+' · '+version.digest.slice(0,12)),
        action('创建试运行',async()=>{
          currentTrial=(await trialPost(trialPath,{version_id:version.id})).trial;
          selectedTrialNode=null;
          selectedAuditFilter='all';
          currentDeliverable=null;deliveryVersions=[];autoStages=[];
          setRuntimeTrial(currentTrial,null,false);
          await refreshTrials();
        }));
      if(version.snapshot.tasks.some(task=>task.test_suite==='campus-registration')){
        append(row,action('运行容量缺陷案例',async()=>{
          currentTrial=(await trialPost(trialPath,{version_id:version.id,fixture:'capacity-defect'})).trial;
          selectedTrialNode=null;
          selectedAuditFilter='all';
          currentDeliverable=null;deliveryVersions=[];autoStages=[];
          setRuntimeTrial(currentTrial,null,false);
          await refreshTrials();
        }));
      }
      append(library,row);
    }
    append(library,E('h4','','运行记录'));
    const filters=E('div','studio-tools st-run-filters');
    const statusFilter=E('select');
    statusFilter.setAttribute('aria-label','运行记录状态筛选');
    for(const [value,label] of [['all','全部状态'],['完成','完成'],['失败','失败'],['进行中','进行中'],['待人工','待人工'],['待推进','待推进']]){
      const option=E('option','',label);option.value=value;statusFilter.appendChild(option);
    }
    statusFilter.value=trialStatusFilter;
    statusFilter.addEventListener('change',()=>{trialStatusFilter=statusFilter.value;renderBody();});
    filters.appendChild(statusFilter);
    const onlyCurrent=btn(trialOnlyCurrent?'显示全部项目':'只看当前项目',()=>{trialOnlyCurrent=!trialOnlyCurrent;renderBody();});
    onlyCurrent.disabled=!currentTrial;
    filters.appendChild(onlyCurrent);
    filters.appendChild(btn(trialShowAll?'收起旧记录':'显示更多',()=>{trialShowAll=!trialShowAll;renderBody();}));
    library.appendChild(filters);
    if(!trials.length)append(library,E('p','','暂无运行记录'));
    const versionById=new Map(versions.map(v=>[v.id,v]));
    const trialProject=t=>t.name||versionById.get(t.version_id)?.snapshot?.name||'未命名项目';
    const currentProject=currentTrial?.name||currentTrial?.version?.snapshot?.name||'';
    const sorted=[...trials].sort((a,b)=>String(b.created_at||b.updated_at||'').localeCompare(String(a.created_at||a.updated_at||'')));
    const filtered=sorted.filter(t=>(trialStatusFilter==='all'||trialStatusGroup(t.status)===trialStatusFilter)
      &&(!trialOnlyCurrent||!currentTrial||trialProject(t)===currentProject));
    let visible=filtered;
    if(!trialShowAll){
      visible=filtered.slice(0,10);
      const selected=filtered.find(t=>t.id===currentTrial?.id);
      if(selected&&!visible.some(t=>t.id===selected.id))visible=[selected,...visible.slice(0,9)];
    }
    const groups=new Map();
    for(const trial of visible){
      const name=trialProject(trial);
      if(!groups.has(name))groups.set(name,[]);
      groups.get(name).push(trial);
    }
    for(const [name,rows] of groups){
      append(library,E('div','st-run-group-head',name+' · '+rows.length));
      for(const trial of rows){
        const row=action(trial.id.slice(0,16)+' · '+trialLabels[trial.status],async()=>{
          currentTrial=(await liveRequest(trialPath+'/'+encodeURIComponent(trial.id))).trial;
          selectedTrialNode=null;
          selectedAuditFilter='all';
          currentDeliverable=null;deliveryVersions=[];autoStages=[];
          setRuntimeTrial(currentTrial,null,false);
          await Promise.all([loadExistingDelivery(currentTrial),adoptTrialBrief(currentTrial)]);
          if(tab==='trials')renderBody();
        },'st-run-link'+(currentTrial?.id===trial.id?' active':''));
        row.title=trial.id+' · '+name;
        append(library,row);
      }
    }
    if(!trialShowAll&&filtered.length>visible.length)append(library,btn('显示更多（'+(filtered.length-visible.length)+'）',()=>{trialShowAll=true;renderBody();}));
    if(!currentTrial){
      append(main,E('div','st-empty','锁定当前草稿后，从侧栏创建试运行或打开历史记录。'));
      append(body,view);
      return;
    }

    const trial=currentTrial, tasks=trial.version.snapshot.tasks, nodes=Object.values(trial.nodes);
    const bar=E('div','studio-tools st-run-actions');
    const gateOperator=E('input');gateOperator.value='验收人';gateOperator.placeholder='门禁确认人';gateOperator.style.maxWidth='160px';
    const gateComment=E('input');gateComment.placeholder='门禁说明 / 意见（可选）';gateComment.style.flex='1 1 220px';
    const gateEvidence=E('input');gateEvidence.placeholder='证据引用，逗号分隔（可选）';gateEvidence.style.flex='1 1 220px';
    const gateRow=E('div','studio-tools');
    append(gateRow,gateOperator,gateComment,gateEvidence);
    append(sideControls,E('h4','','执行控制'));
    append(main,append(E('div','st-run-header'),append(E('div'),E('h4','',trial.name),E('p','',trial.id+' · v'+trial.revision+' · '+trial.digest.slice(0,12))),
      badge(trialLabels[trial.status],['WAITING_HUMAN','PAUSED','REJECTED','FAILED','FAILED_TEST'].includes(trial.status)?'warning':'')));
    const step=[['advance','推进就绪节点'],['pause','暂停']];
    const operations={READY:step,RUNNING:step,PAUSED:[['resume','恢复']],WAITING_HUMAN:[['approve','通过人工门禁'],['reject','驳回试运行']]};
    if(trial.status==='WAITING_HUMAN')sideControls.appendChild(gateRow);
    for(const [key,label] of operations[trial.status]||[]){
      bar.appendChild(action(label,async()=>{
        const payload={action:key,expected_seq:trial.events.length};
        if(key==='approve'||key==='reject'){
          if(gateOperator.value.trim())payload.operator=gateOperator.value.trim();
          if(gateComment.value.trim())payload.comment=gateComment.value.trim();
          const refs=gateEvidence.value.split(/[,，]/).map(s=>s.trim()).filter(Boolean);
          if(refs.length)payload.evidence_refs=refs;
        }
        currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/action',payload)).trial;
        if(currentTrial.waiting_node||currentTrial.failed_node)selectedTrialNode=currentTrial.waiting_node||currentTrial.failed_node;
        syncRuntimeTrial(currentTrial);
        await refreshTrials();
        // 一键跑通会话中通过人工门禁后，自动续跑直到完成并生成交付物
        if(key==='approve'&&autoRunActive&&currentTrial.status!=='COMPLETED'){
          autoBusy=true;trialBusy=true;trialMessage='人工门禁已通过，继续自动推进…';
          if(tab==='trials')renderBody();
          try{await runAutoToEnd();}
          catch(error){failActiveAutoStage(error.message);trialMessage='续跑失败：'+error.message;}
          finally{autoBusy=false;trialBusy=false;autoRunActive=false;if(runtimeView)runtimeView.live=false;if(tab==='trials')renderBody();}
        }
      },key==='advance'||key==='approve'?'st-primary':undefined));
    }
    // 若因一键跑通停在人工门禁，给出明确的续跑提示
    if(trial.status==='WAITING_HUMAN'){
      append(bar,E('div','st-precheck-warn','已停在人工确认节点。点击上方「通过人工门禁」后，'+(autoRunActive?'将自动继续跑通到完成。':'可再点「一键跑通」继续。')));
    }
    async function autoAdvance(onUpdate){
      let steps=0;const devRetries={};
      while(steps<80){
        const fresh=(await liveRequest(trialPath+'/'+encodeURIComponent(trial.id))).trial;
        currentTrial=fresh;steps+=1;
        syncAutoStages(fresh);
        if(onUpdate)onUpdate(fresh,'读取试运行状态…第 '+steps+' 步');
        if(fresh.status==='COMPLETED')break;
        let actionKey=null;const payload={};
        if(fresh.status==='READY'||fresh.status==='RUNNING')actionKey='advance';
        else if(fresh.status==='WAITING_HUMAN'){
          selectedTrialNode=fresh.waiting_node||fresh.failed_node||selectedTrialNode;
          trialMessage='已停在人工确认节点，请核对需求基线后通过人工门禁，再继续推进。';
          break;
        }
        else if(fresh.status==='PAUSED')actionKey='resume';
        else if(fresh.status==='FAILED_TEST'){actionKey='retry_test';payload.fixture='healthy';}
        else if(fresh.status==='FAILED'){
          const nodeId=fresh.failed_node||'';
          if((devRetries[nodeId]||0)>=1)break;
          devRetries[nodeId]=(devRetries[nodeId]||0)+1;actionKey='retry_dev';
        }
        else break;
        payload.action=actionKey;payload.expected_seq=fresh.events.length;
        currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/action',payload)).trial;
        if(currentTrial.waiting_node||currentTrial.failed_node)selectedTrialNode=currentTrial.waiting_node||currentTrial.failed_node;
        syncAutoStages(currentTrial);
        trialMessage='自动推进中…第 '+steps+' 步 · '+trialLabels[currentTrial.status];
        if(onUpdate)onUpdate(currentTrial,trialMessage);
        await new Promise(resolve=>setTimeout(resolve,200));
      }
      if(currentTrial.status!=='COMPLETED'){
        trialMessage=currentTrial.status==='WAITING_HUMAN'
          ?'已停在人工确认节点，请通过人工门禁后继续。'
          :'自动推进停在「'+(trialLabels[currentTrial.status]||currentTrial.status)+'」，请在下方手动处理。';
      }
      return currentTrial;
    }
    async function generateDelivery(){
      await refreshTrials();
      trialMessage='试运行已完成，正在生成前后端（模型不可用时自动本地补跑，约 30 秒）…';
      if(tab==='trials')renderBody();
      const url=trialPath+'/'+encodeURIComponent(trial.id)+'/deliverable';
      let data;
      try{data=await liveRequest(url);}
      catch(error){
        if(!/尚未生成交付物/.test(error.message))throw error;
        data=await trialPost(url,{},DELIVERY_TIMEOUT_MS);
      }
      currentDeliverable=data.deliverable;
      await loadDeliveryVersions(trial.id);
      const runtime=await trialPost(url+'/run',{}).catch(()=>null);
      if(runtime)currentDeliverable.runtime=runtime;
      const modeNote=currentDeliverable?.mode==='local-fallback'
        ?'本地规则补跑已完成'
        :'源码已生成';
      trialMessage=runtime&&runtime.url
        ?'已完成：'+modeNote+'并自动启动，'+runtime.url
        :'已完成：'+modeNote+'，可在下方点「打开应用」启动。';
    }
    // 推进到完成并生成交付物；人工门禁会在 autoAdvance 内停下，由续跑按钮继续
    async function runAutoToEnd(){
      const result=await autoAdvance((t,msg)=>{
        syncRuntimeTrial(t);syncAutoStages(t);trialMessage=msg;
        if(tab==='trials')renderBody();
      });
      if(result.status==='COMPLETED'){
        setAutoStage('delivery','active','正在生成前后端');
        await generateDelivery();
        setAutoStage('delivery','done',currentDeliverable?.mode||'已生成');
        syncAutoStages(result);
        setAutoStage('delivery','done',currentDeliverable?.mode||'已生成');
      }
      return result;
    }
    async function beginAutoRun(){
      if(autoBusy||deliveryBusy)return;
      autoBusy=true;trialBusy=true;autoRunActive=true;trialMessage='正在自动推进试运行…';
      resetAutoStages(trial);
      setRuntimeTrial(trial,null,true);renderBody();
      let result=null;
      try{result=await runAutoToEnd();}
      catch(error){failActiveAutoStage(error.message);trialMessage='一键跑通失败：'+error.message;autoRunActive=false;}
      finally{
        autoBusy=false;trialBusy=false;deliveryBusy=false;
        // 停在人工门禁时保留会话标记，供「通过人工门禁」后自动续跑
        if(!result||result.status!=='WAITING_HUMAN')autoRunActive=false;
        if(runtimeView)runtimeView.live=false;
        renderBody();
      }
    }
    const autoButton=btn('一键跑通：推进到完成并生成源码',beginAutoRun,'st-primary');
    autoButton.disabled=autoBusy;
    autoButton.title='自动推进试运行到完成，同时在工作台流程图中实时逐步点亮节点，随后生成源码';
    bar.appendChild(autoButton);

    if(trial.status==='FAILED'&&trial.failed_node){
      append(bar,action('重试失败的开发节点',async()=>{
        const nodeId=trial.failed_node;
        currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/action',
          {action:'retry_dev',expected_seq:trial.events.length})).trial;
        selectedTrialNode=nodeId;
        await refreshTrials();
      },'st-primary'));
    }
    if(trial.status==='FAILED_TEST'){
      const retries=[['重试当前测试数据',trial.nodes[trial.failed_node].test_attempts.at(-1).fixture],
        ['切换到修正版样例并重试','healthy']];
      for(const [label,fixture] of retries){
        append(bar,action(label,async()=>{
          const nodeId=trial.failed_node;
          currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/action',
            {action:'retry_test',expected_seq:trial.events.length,fixture})).trial;
          selectedTrialNode=nodeId;
          await refreshTrials();
        }));
      }
    }
    if(trial.status==='COMPLETED'&&currentDeliverable?.trial_id===trial.id){
      bar.appendChild(btn('查看源码与交付',()=>{
        const panel=document.querySelector('.st-run-audit');
        panel?.scrollIntoView({behavior:'smooth',block:'start'});
        trialMessage='已加载现有交付物，可在下方查看源码、版本和应用状态。';
        renderBody();
      },'st-primary'));
      bar.appendChild(btn('按意见重新生成',()=>{
        const area=document.querySelector('.st-run-audit textarea');
        area?.scrollIntoView({behavior:'smooth',block:'center'});
        area?.focus();
        trialMessage='请在下方“调整产物”填写意见后提交。';
        renderBody();
      }));
      const runtime=currentDeliverable.runtime||{};
      bar.appendChild(btn(runtime.running?'停止应用':'启动应用',async()=>{
        if(deliveryBusy)return;
        deliveryBusy=true;renderBody();
        try{
          const base=trialPath+'/'+encodeURIComponent(trial.id)+'/deliverable';
          const data=await trialPost(base+(runtime.running?'/stop':'/run'),{});
          currentDeliverable.runtime=data;
          trialMessage=data.running?'应用已启动：'+(data.url||''):'应用已停止';
        }catch(error){trialMessage='应用操作失败：'+error.message;}
        finally{deliveryBusy=false;renderBody();}
      }));
    }else if(trial.status==='COMPLETED'){
      const deliverableButton=btn('生成源码与交付',async()=>{
        if(deliveryBusy)return;
        deliveryBusy=true;
        trialMessage='正在检查或生成完整前后端应用，请稍候…';
        renderBody();
        try{
          const url=trialPath+'/'+encodeURIComponent(trial.id)+'/deliverable';
          let data;
          try{data=await liveRequest(url);}
          catch(error){
            if(!/尚未生成交付物/.test(error.message))throw error;
            data=await trialPost(url,{},DELIVERY_TIMEOUT_MS);
          }
          currentDeliverable=data.deliverable;
          await loadDeliveryVersions(trial.id);
          const runtime=await liveRequest(url+'/run').catch(()=>null);
          if(runtime&&currentDeliverable?.trial_id===trial.id)currentDeliverable.runtime=runtime;
          trialMessage='源码与交付已生成，可按说明直接启动。';
        }catch(error){trialMessage='生成交付物失败：'+error.message;}
        finally{deliveryBusy=false;renderBody();}
      },'st-primary');
      deliverableButton.disabled=deliveryBusy;
      bar.appendChild(deliverableButton);
      // 前置条件预检：真实开发 Agent 未启用时，生成交付物会被后端拒绝，提前告知
      const devAgentOff=!runtimeMode||/未启用真实开发 Agent|P6_DEV_AGENT/.test(String(runtimeMode.reason||''));
      if(devAgentOff){
        const pre=E('div','st-precheck-warn');
        append(pre,E('b','','交付前置条件未满足：'),
          E('span','','真实开发 Agent 未启用（P6_DEV_AGENT 未设为 1）。直接生成交付物会失败。请在启动后端的终端设置 P6_DEV_AGENT=1 并重启后端；或先用「本地规则补跑」查看效果。'));
        bar.appendChild(pre);
        deliverableButton.title='需先设置 P6_DEV_AGENT=1 并重启后端';
      }
    }
    bar.appendChild(btn('下载真实日志',async()=>{
      try{
        const data=await liveRequest(trialPath+'/'+encodeURIComponent(trial.id)+'/log');
        download(trial.id+'.log',data.log,'text/plain');
        trialMessage='已导出真实运行日志（来自后端事件与节点证据）';
      }catch(error){trialMessage='导出日志失败：'+error.message;}
      renderBody();
    }));
    bar.appendChild(btn('导出复盘 JSON',()=>download(trial.id+'.json',JSON.stringify(trial,null,2))));
    append(sideControls,bar);
    const modelReviews=nodes.flatMap(node=>node.reviews||[]);
    const attempts=nodes.flatMap(node=>node.test_attempts||[]);
    const usageEvents=trial.events.filter(e=>e.usage&&typeof e.usage==='object');
    const tokenTotal=usageEvents.reduce((sum,e)=>{
      const u=e.usage||{};
      return sum+Number(u.prompt_tokens||u.input_tokens||0)+Number(u.completion_tokens||u.output_tokens||0);
    },0);
    const kpis=E('div','st-run-metrics');
    for(const [label,value] of [['节点完成',nodes.filter(node=>node.status==='PASSED').length+' / '+nodes.length],
      ['事件',trial.events.length],['模型评审',modelReviews.length],['测试尝试',attempts.length],
      ['模型调用',usageEvents.length+' 次 / '+tokenTotal+' tokens']]){
      append(kpis,append(E('div'),E('small','',label),E('strong','',String(value))));
    }
    append(sideControls,kpis);
    if(currentDeliverable?.trial_id===trial.id)append(main,deliveryPanel(currentDeliverable,async (action,payload)=>{
      const base=trialPath+'/'+encodeURIComponent(trial.id)+'/deliverable';
      try{
        if(action==='regenerate'||action==='rollback'){
          deliveryBusy=true;renderBody();
          const sub=action==='regenerate'?'/regenerate':'/rollback';
          const body=action==='regenerate'?{feedback:(payload&&payload.feedback)||''}:{version:(payload&&payload.version)||''};
          const data=await trialPost(base+sub,body,DELIVERY_TIMEOUT_MS);
          currentDeliverable=data.deliverable||currentDeliverable;
          deliveryVersions=data.versions||deliveryVersions;
          deliveryFeedback='';
          trialMessage=action==='regenerate'?'已按意见重新生成，可打开应用查看效果。':'已回退到指定版本。';
        }else{
          const data=await trialPost(base+'/'+action,{});
          currentDeliverable.runtime=data;
          trialMessage=action==='run'
            ?(data.running?'应用已启动：'+(data.url||''):'启动失败：'+(data.error||'未知错误'))
            :'应用已停止';
        }
      }catch(error){trialMessage='操作失败：'+error.message;}
      finally{deliveryBusy=false;renderBody();}
    }));
    const detail=E('div','st-run-detail'), graphPane=E('div','st-run-panel'), inspector=E('div','st-run-panel');
    append(detail,graphPane,inspector);
    append(main,detail);
    const byId=new Map(tasks.map(task=>[task.task_id,task]));
    const selectedTask=byId.get(selectedTrialNode)||byId.get(trial.waiting_node)||byId.get(trial.failed_node)||tasks[0];
    const waveHead=E('div','st-run-panel-head');
    append(waveHead,E('h4','','执行流程图 · 实时状态'));
    append(graphPane,waveHead);
    const flowStates=runtimeView&&runtimeView.trialId===trial.id?runtimeView.steps[runtimeView.index].states:Object.fromEntries(Object.keys(trial.nodes||{}).map(k=>[k,trial.nodes[k].status]));
    append(graphPane,workbenchFlow(trial,flowStates));
    const id=selectedTask.task_id, node=trial.nodes[id]||{};
    const shownState=runtimeView&&runtimeView.trialId===trial.id?runtimeState(id):node.status;
    const fmtTime=v=>v?new Date(v).toLocaleString():'—';
    const fmtDuration=()=>{
      if(!node.started_at||!node.finished_at)return '—';
      const ms=new Date(node.finished_at)-new Date(node.started_at);
      return ms<1000?Math.round(ms)+' ms':(ms/1000).toFixed(2)+' s';
    };
    const waveNo=(validate(trial.version.snapshot).waves||[]).findIndex(w=>w.includes(id))+1;
    const nodeMeta=pairs=>{const dl=E('dl','st-node-meta compact');for(const [label,value] of pairs)append(dl,E('dt','',label),E('dd','',value||'—'));return dl;};
    const nodeSection=(title,open=true)=>{
      const box=E('details','st-detail-section'+(open?'':' muted'));if(open)box.open=true;
      append(box,E('summary','',title));const inner=E('div','st-detail-body');box.appendChild(inner);inspector.appendChild(box);return inner;
    };
    const emptyNote=text=>E('p','st-inspector-note',text);
    const nodeEvents=(trial.events||[]).filter(e=>e.node_id===id);
    const nodeEvidence={trial_id:trial.id,node_id:id,state:shownState,task:selectedTask,node,events:nodeEvents};
    const copyNodeEvidence=()=>{
      const text=JSON.stringify(nodeEvidence,null,2);
      if(global.navigator?.clipboard?.writeText)global.navigator.clipboard.writeText(text).then(()=>{trialMessage='已复制节点证据 JSON';renderBody();}).catch(()=>{download(id+'-evidence.json',text);});
      else download(id+'-evidence.json',text);
    };
    const downloadNodeReport=()=>{
      const lines=['# 节点报告 · '+selectedTask.title,'','- 试运行：'+trial.id,'- 节点：'+id,'- 状态：'+(RT_LABELS[shownState]||shownState||'—'),'- 角色：'+roleInfo(selectedTask.role)[0],'- 波次：'+(waveNo||'—'),'','## 任务定义','',selectedTask.description||'—','','验收条件：'+(selectedTask.acceptance_criteria||'—'),'','交付物：'+(selectedTask.deliverable||'—'),'','## 执行信息','',JSON.stringify(node,null,2),'','## 节点事件','',...nodeEvents.map(e=>'- '+e.seq+' · '+fmtTime(e.time)+' · '+(eventLabels[e.type]||e.type)),''];
      download('node-'+id+'.md',lines.join('\n'),'text/markdown');
    };
    const nodeHead=E('div','st-node-inspector-head');
    append(nodeHead,
      E('div','st-inspector-id',id+' · '+roleInfo(selectedTask.role)[0]+' · 波次 '+(waveNo||'—')),
      E('h4','',selectedTask.title),
      E('span','st-run-state rt-'+shownState,RT_LABELS[shownState]||trialLabels[shownState]||shownState||'—'));
    inspector.appendChild(nodeHead);
    const inspectorTools=E('div','studio-tools st-node-inspector-tools');
    append(inspectorTools,btn('复制证据 JSON',copyNodeEvidence),btn('下载节点报告',downloadNodeReport));
    inspector.appendChild(inspectorTools);

    const defBody=nodeSection('任务定义',true);
    const verification=node.verification;
    append(defBody,nodeMeta([['角色',roleInfo(selectedTask.role)[0]],['计划交付物',selectedTask.deliverable],['关联需求',(selectedTask.requirement_ids||[]).join('、')],['任务描述',selectedTask.description],['验收条件',selectedTask.acceptance_criteria],
      ['验证等级',verification?(verification.level+' · '+(verification.mode||'local-rule')):'未标注（旧记录）'],
      ['未验证范围',verification?(verification.unverified_scopes||[]).join('、'):'未标注（旧记录）']]));
    const depBox=E('div','st-node-links');
    append(depBox,E('strong','','上游依赖：'));
    (selectedTask.dependencies||[]).forEach(d=>{depBox.appendChild(btn(d,()=>{selectedTrialNode=d;renderBody();}));});
    if(!(selectedTask.dependencies||[]).length)depBox.appendChild(E('span','','无'));
    append(depBox,E('strong','','下游影响：'));
    const downstream=tasks.filter(t=>(t.dependencies||[]).includes(id)).map(t=>t.task_id);
    downstream.forEach(d=>{depBox.appendChild(btn(d,()=>{selectedTrialNode=d;renderBody();}));});
    if(!downstream.length)depBox.appendChild(E('span','','无'));
    defBody.appendChild(depBox);

    const execBody=nodeSection('执行概览',true);
    append(execBody,nodeMeta([['状态',RT_LABELS[shownState]||trialLabels[shownState]||shownState],['开始时间',fmtTime(node.started_at)],['结束时间',fmtTime(node.finished_at)],['耗时',fmtDuration()],['检查记录',node.evidence]]));
    if(runtimeView&&runtimeView.trialId===trial.id){
      const step=runtimeView.steps[runtimeView.index];
      append(execBody,nodeMeta([['当前回放步骤',(runtimeView.index+1)+' / '+runtimeView.steps.length],['当前事件',step?.label||'—'],['事件节点',step?.event?.node_id||'—']]));
    }

    const timelineBody=nodeSection('执行时间线',false);
    if(nodeEvents.length){
      const tl=E('div','st-timeline');
      nodeEvents.forEach(e=>{
        const extra=[e.review_id&&('评审 '+e.review_id),e.outcome&&('结果 '+e.outcome)].filter(Boolean).join(' · ');
        append(tl,append(E('div','st-timeline-row'),E('b','',String(e.seq)),E('span','',eventLabels[e.type]||e.type+(extra?' · '+extra:'')),E('small','',fmtTime(e.time))));
      });
      timelineBody.appendChild(tl);
    }else timelineBody.appendChild(emptyNote('该节点暂无事件记录。'));

    const implBody=nodeSection('生成产物',!!node.implementation);
    if(node.implementation){
      const impl=node.implementation,usage=impl.usage||{};
      append(implBody,nodeMeta([['生成模式',impl.mode],['工作区',impl.workspace],['文件数量',(impl.files||[]).length],['Token','prompt '+usage.prompt_tokens+' / completion '+usage.completion_tokens+' / total '+usage.total_tokens+(usage.prompt_cache_hit_tokens?' / cache hit '+usage.prompt_cache_hit_tokens:'')]]));
      (impl.files||[]).forEach(f=>{
        const item=E('details','st-run-evidence');
        append(item,E('summary','',f.path+' · '+(f.rationale||'实现文件')));
        const pre=E('pre','','加载中…');
        item.addEventListener('toggle',async()=>{
          if(!item.open||pre.dataset.loaded)return;
          try{
            const d=await liveRequest(trialPath+'/'+encodeURIComponent(trial.id)+'/artifacts/'+encodeURIComponent(id));
            const hit=(d.files||[]).find(x=>x.path===f.path);
            pre.textContent=hit?hit.content:'（文件未找到）';pre.dataset.loaded='1';
          }catch(e){pre.textContent='读取失败：'+e.message;}
        });
        append(item,pre);implBody.appendChild(item);
      });
      if(impl.notes)append(implBody,E('pre','',impl.notes));
    }else implBody.appendChild(emptyNote('该节点暂无生成产物记录。'));

    const testBody=nodeSection('测试证据',!!(node.test_attempts||[]).length);
    if((node.test_attempts||[]).length){
      const testOutcomes={accepted:'报名成功',duplicate:'重复报名',full:'名额已满'};
      const caseText=c=>{
        if(c.expected&&c.actual&&('result' in c.expected))return '预期 '+(testOutcomes[c.expected.result]||c.expected.result)+' · '+c.expected.count+' 人；实际 '+(testOutcomes[c.actual.result]||c.actual.result)+' · '+c.actual.count+' 人';
        return JSON.stringify(c);
      };
      for(const attempt of node.test_attempts){
        const evidence=E('details','st-run-evidence');evidence.open=true;
        append(evidence,E('summary','','第 '+attempt.attempt_no+' 次 · '+(attempt.fixture==='healthy'?'修正版样例':attempt.fixture==='capacity-defect'?'容量缺陷样例':attempt.fixture||'默认样例')+' · '+(attempt.passed?'通过':'失败')),
          E('small','',(attempt.duration_ms||0)+' ms · '+fmtTime(attempt.finished_at)));
        if(attempt.error)append(evidence,E('p','st-intake-problem',attempt.error));
        for(const result of attempt.cases||[])append(evidence,append(E('div','st-intake-output'),E('strong','',(result.passed?'通过 · ':'失败 · ')+(result.name||'用例')),E('p','',caseText(result))));
        testBody.appendChild(evidence);
      }
    }else testBody.appendChild(emptyNote('该节点暂无测试记录。'));

    const reviewBody=nodeSection('模型评审',!!(node.reviews||[]).length);
    if(trial.version.snapshot.review_brief&&nodeReviewRoles[selectedTask.role]){
      if(node.status==='PASSED')reviewBody.appendChild(action('调用真实'+nodeReviewRoles[selectedTask.role],async()=>{
        currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/node-review',{node_id:id})).trial;
        await refreshTrials();
      },'st-primary'));
      else append(reviewBody,emptyNote('推进此节点后可发起模型评审。'));
    }else if(nodeReviewRoles[selectedTask.role])append(reviewBody,emptyNote('从项目输入生成包含需求基线的草案并锁版，可为该节点调用模型评审。'));
    if((node.reviews||[]).length){
      for(const review of node.reviews){
        const evidence=E('details','st-run-evidence');
        append(evidence,E('summary','',(review.status==='SUCCEEDED'?'评审完成':'评审失败')+' · '+(review.model||'—')+' · '+(review.duration_ms||0)+' ms'),
          E('small','',review.review_id),E('p','',review.result?.summary||review.error||''),E('small','','Token '+(review.usage?.total_tokens??'—')));
        for(const item of review.result?.findings||[])append(evidence,E('p','',[item.requirement_id,item.issue,item.suggestion].filter(Boolean).join(' · ')));
        for(const step of review.result?.next_steps||[])append(evidence,E('p','','建议：'+step));
        reviewBody.appendChild(evidence);
      }
    }else reviewBody.appendChild(emptyNote('该节点暂无模型评审记录。'));

    const audit=E('section','st-run-panel st-run-audit'), filter=E('select');
    filter.setAttribute('aria-label','事件筛选');
    for(const [value,label] of [['all','全部事件'],['gate','人工门禁'],['model','模型评审'],['test','测试与重试'],['node','所选节点']]){
      const option=E('option','',label);
      option.value=value;
      append(filter,option);
    }
    filter.value=selectedAuditFilter;
    filter.addEventListener('change',()=>{selectedAuditFilter=filter.value;renderBody();});
    append(audit,append(E('div','st-run-header'),E('h4','','运行时间线'),filter));
    const findings=trial.events.filter(event=>{
      if(selectedAuditFilter==='gate')return ['HUMAN_GATE','APPROVED','REJECTED'].includes(event.type);
      if(selectedAuditFilter==='model')return event.type==='MODEL_REVIEW_RECORDED';
      if(selectedAuditFilter==='test')return event.type.startsWith('TEST_');
      if(selectedAuditFilter==='node')return event.node_id===id;
      return true;
    });
    for(const event of findings){
      const row=E('div','st-audit-row');
      append(row,E('small','',new Date(event.time).toLocaleTimeString()),E('strong','',eventLabels[event.type]||'模型评审已记录'),
        E('span','',byId.get(event.node_id)?.title||'流程'),E('small','',event.outcome||''));
      const gateDetail=[event.operator,event.comment,event.verification_level,event.challenge_id?('challenge='+event.challenge_id.slice(0,8)):''].filter(Boolean).join(' · ');
      if(gateDetail)append(row,E('small','',gateDetail));
      append(audit,row);
    }
    if(!findings.length)append(audit,E('p','','此筛选条件下暂无事件。'));
    append(main,audit);
    append(body,view);
  }


  function renderModels(){
    const p=E('div','studio-view');append(p,E('h3','','模型与 API 配置'),E('p','','在此选择要接入的后端 API 地址与访问令牌，并维护非敏感模型配置。API Key 由后端 .env 或环境变量管理，不在网页输入、读取或保存密钥。'));
    const cfg=apiConfig();
    const apiBox=E('div','st-run-panel');
    append(apiBox,E('h4','','后端 API 地址（可自行选择接入）'),
      E('p','','部署在 Vercel 等静态站点时，在此填写可访问的 Taskflow 后端地址（例如 http://127.0.0.1:3000 或隧道 HTTPS 地址），即可使用讨论、评审、试运行与交付物生成。地址与令牌仅保存在当前浏览器，不写入服务器。'));
    const apiInput=E('input');apiInput.type='text';apiInput.value=cfg.base;apiInput.placeholder='留空=与页面同源；例如 http://127.0.0.1:3000';apiInput.style.flex='1 1 360px';
    const tokenInput=E('input');tokenInput.type='password';tokenInput.value=cfg.token;tokenInput.placeholder='访问令牌（可选，对应 P6_API_TOKEN）';tokenInput.style.maxWidth='240px';
    const apiState=E('p','','当前：'+(cfg.base||'同源后端')+(cfg.token?' · 已配置令牌':''));
    const applyApi=()=>{setApiConfig({base:apiInput.value,token:tokenInput.value});apiState.textContent='已保存：'+(apiConfig().base||'同源后端')+(apiConfig().token?' · 已配置令牌':'');};
    const presetRow=E('div','studio-tools');
    [['同源后端',''],['本机 3000','http://127.0.0.1:3000']].forEach(([label,val])=>presetRow.appendChild(btn(label,()=>{apiInput.value=val;applyApi();})));
    const apiRow=E('div','studio-tools');append(apiRow,apiInput,tokenInput);
    const apiTools=E('div','studio-tools');append(apiTools,btn('保存并连接',applyApi,'st-primary'));
    append(apiBox,presetRow,apiRow,apiTools,apiState);p.appendChild(apiBox);
    const modeNote=E('p','','正在读取开发 Agent 运行模式…');p.appendChild(modeNote);
    apiFetch('/api/studio/runtime-mode',{cache:'no-store'}).then(r=>r.json()).then(d=>{modeNote.textContent=(d.available?'真实模型可用':'本地规则补跑')+' · '+(d.reason||'');}).catch(e=>{modeNote.textContent='运行模式读取失败：'+e.message;});
    const form=E('div','st-model-grid st-form'),l=E('label','','模型服务商'),sel=E('select');
    const providers={'DeepSeek':['https://api.deepseek.com/v1','deepseek-chat'],'阿里云百炼':['https://dashscope.aliyuncs.com/compatible-mode/v1','qwen-plus'],'智谱 GLM':['https://open.bigmodel.cn/api/paas/v4','glm-4.5-flash'],'自定义 OpenAI 兼容':['','']};
    Object.keys(providers).forEach(k=>{const o=E('option','',k);o.value=k;sel.appendChild(o);});sel.value=profile.provider;append(l,sel);form.appendChild(l);
    const mod=field(form,'模型名称',profile.model,v=>profile.model=v);
    const base=field(form,'Base URL',profile.base,v=>profile.base=v);base.parentElement.classList.add('full');
    sel.addEventListener('change',()=>{profile.provider=sel.value;[profile.base,profile.model]=providers[sel.value];base.value=profile.base;mod.value=profile.model;preview.textContent=configText();});
    const saveProfile=()=>{profile={provider:sel.value,base:base.value.trim(),model:mod.value.trim()};safeWrite(MODEL,profile);preview.textContent=configText();}; 
    append(p,form);const tools=E('div','studio-tools');tools.style.margin='14px 0';append(tools,btn('保存模型配置',saveProfile,'st-primary'),btn('导出 .env 示例',()=>{saveProfile();download('taskflow.env.example',configText(),'text/plain');}),btn('检测 P6 后端',async()=>{try{const r=await apiFetch('/api/health',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const data=await r.json();backendState=data.ok?'P6 后端可访问 · 不代表大模型已认证':'P6 返回非正常状态';}catch(e){backendState='后端不可访问：'+e.message;}health.textContent=backendState;}));p.appendChild(tools);
    const health=E('p','',backendState);p.appendChild(health);
    const configText=()=>['LLM_API_KEY=请在后端本地填写','LLM_BASE_URL='+profile.base,'LLM_MODEL='+profile.model].join('\n');
    const preview=E('pre','',configText());p.appendChild(preview);
    append(p,E('p','','请把配置值填入后端的 .env 或环境变量，并在上方「后端 API 地址」选择要接入的服务；配置连通后可进入「真实模型评审」或「运行工作台」发起真实执行。'));body.appendChild(p);
  }
  async function readRemote(){
    try{const r=await apiFetch('/api/runs',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();remoteRuns=Array.isArray(d.runs)?d.runs:[];backendState='读取了 '+remoteRuns.length+' 条后端运行记录';}catch(e){backendState='读取后端历史失败：'+e.message;}renderBody();
  }
  // ===== Agent 讨论生成规格（从 Submission 移植，自包含） =====
  const DISCUSS_ROLES={pm:'产品 Agent',architect:'架构 Agent',developer:'开发 Agent',tester:'测试 Agent',ux:'体验 Agent'};
  const DISCUSS_STAGES={PROPOSING:'五个角色正在独立提案',CRITIQUING:'各角色正在交叉质疑',SYNTHESIZING:'正在汇总需求基线',AWAITING_APPROVAL:'待确认需求基线',DESIGN_REVIEW:'待确认 Design Spec',APPROVED:'规格已冻结',FAILED:'讨论失败'};
  let discussRecord=null,discussTimer=null;
  function stopDiscussWatch(){if(discussTimer){clearTimeout(discussTimer);discussTimer=null;}}
  function discussCard(title,lines){
    const card=E('div','st-intake-feature');
    append(card,E('div','st-intake-feature-head',title));
    (lines||[]).forEach(line=>append(card,E('div','st-intake-output',line)));
    return card;
  }
  // 待澄清需要用户决策，用强调样式与普通共识区分，避免被跳过
  function openQuestionsCard(lines){
    const list=ensureClarifications();
    const card=E('div','st-open-questions');
    const head=E('div','st-open-questions-head');
    const answered=list.filter(c=>c.status==='recommended'||c.status==='custom').length;
    append(head,E('span','st-open-questions-tag','需你确认 '+list.length+' 项'),
      E('span','','待澄清问题 · 已确认 '+answered+'/'+list.length));
    card.appendChild(head);
    (list||[]).forEach((item,i)=>{
      const row=E('div','st-oq-item '+(item.status==='pending'?'':('is-'+item.status)));
      append(row,E('div','st-oq-q',(i+1)+'. '+item.question));
      // 展示推荐方案全文，让用户采纳前能看到具体答案
      const recBox=E('div','st-oq-recommendation');
      append(recBox,E('b','','推荐方案：'),E('span','',item.recommendation||DEFAULT_RECOMMENDATION));
      row.appendChild(recBox);
      const statusTag=item.status==='recommended'?'已采纳推荐':item.status==='custom'?'已自定义回答':item.status==='skipped'?'暂不处理':'待确认';
      append(row,E('div','st-oq-status',statusTag));
      const ops=E('div','st-oq-ops');
      const rec=btn('采纳推荐方案',()=>{item.status='recommended';item.answer=item.recommendation||DEFAULT_RECOMMENDATION;refresh();},'st-oq-btn');
      const custom=btn('自定义回答',()=>{item.status='custom';item.answer=item.answer||'';refresh();},'st-oq-btn');
      const skip=btn('暂不处理',()=>{item.status='skipped';item.answer='';refresh();},'st-oq-btn');
      if(item.status==='recommended')rec.disabled=true;
      if(item.status==='custom')custom.disabled=true;
      if(item.status==='skipped')skip.disabled=true;
      append(ops,rec,custom,skip);
      row.appendChild(ops);
      if(item.status==='custom'){
        const input=E('textarea');input.rows=2;input.value=item.answer;
        input.placeholder='输入你对这个问题的决定…';
        input.addEventListener('input',()=>{item.answer=input.value;});
        row.appendChild(input);
      }
      card.appendChild(row);
    });
    card.appendChild(E('div','st-open-questions-hint','逐项确认后会写入最终规格；也可在页面底部批量处理。'));
    function refresh(){if(tab==='spec'||tab==='discuss')renderBody();}
    return card;
  }
  async function discussApi(path,body){
    const opt=body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{};
    const r=await apiFetch(path,{cache:'no-store',...opt});
    const d=await r.json();
    if(!r.ok)throw Error(d.error||('HTTP '+r.status));
    return d;
  }
  function watchDiscuss(){
    stopDiscussWatch();
    if(!discussRecord)return;
    if(['PROPOSING','CRITIQUING','SYNTHESIZING'].includes(discussRecord.status)){
      discussTimer=setTimeout(async()=>{
        try{const u=await discussApi('/api/final/discussions/'+discussRecord.id);if(discussRecord)renderDiscuss(u);}catch(e){mark('讨论轮询失败：'+e.message);}
      },700);
    }
  }
  function renderDiscuss(record){
    if(record)discussRecord=record;
    stopDiscussWatch();
    const p=E('div','studio-view');
    append(p,E('div','studio-eyebrow','MULTI-AGENT / REQUIREMENT SPEC'),E('h3','','Agent 讨论生成规格'),
      E('p','','五个角色（产品 / 架构 / 开发 / 测试 / 体验）先独立提案，再交叉质疑，汇总为需求基线，经设计评审后冻结为 Design Spec。本地规则无需密钥；勾选在线模型则调用后端已配置的模型。'));
    const idea=E('input');idea.type='text';idea.placeholder='例如：我想做一个校园活动报名网页，支持创建活动、学生报名、名额已满时拒绝';
    idea.value=(discussRecord&&discussRecord.idea)||'';idea.style.width='100%';
    const online=E('input');online.type='checkbox';
    const modeLabel=E('label','check');append(modeLabel,online,E('span','','使用在线模型讨论'));
    const canRecord=Boolean(global.MediaRecorder&&navigator.mediaDevices&&navigator.mediaDevices.getUserMedia);
    let recorder=null,voiceBase='',recording=false,chunks=[],mimeType='';
    let micStream=null,audioCtx=null,meterTimer=null;
    const voiceState=E('div','st-run-notice');voiceState.style.display='none';
    const voiceText=E('span');
    const voiceMeter=E('div');voiceMeter.style.cssText='height:6px;border-radius:4px;background:#dbe7f0;margin-top:6px;overflow:hidden';
    const voiceMeterFill=E('div');voiceMeterFill.style.cssText='height:100%;width:0;background:#2fa36b;transition:width .12s';
    append(voiceMeter,voiceMeterFill);append(voiceState,voiceText,voiceMeter);
    const voiceNotice=text=>{voiceText.textContent=text||'';voiceState.style.display=text?'block':'none';};
    const stopMic=()=>{
      if(meterTimer){clearInterval(meterTimer);meterTimer=null;}
      if(audioCtx){try{audioCtx.close();}catch(_){}audioCtx=null;}
      if(micStream){micStream.getTracks().forEach(t=>t.stop());micStream=null;}
      voiceMeterFill.style.width='0';
    };
    const uploadAudio=async blob=>{
      voiceBtn.disabled=true;voiceBtn.textContent='⏳ 本地识别中…';
      voiceNotice('正在用本地离线模型转写录音，请稍候…');
      try{
        const dataUrl=await new Promise((res,rej)=>{
          const r=new FileReader();r.onload=()=>res(r.result);r.onerror=()=>rej(new Error('读取录音失败'));r.readAsDataURL(blob);
        });
        const ext=mimeType.includes('ogg')?'ogg':(mimeType.includes('mp4')?'m4a':'webm');
        const j=await discussApi('/api/transcribe',{
          audio:dataUrl,filename:'voice.'+ext
        });
        const text=String(j.text||'').trim();
        if(text){
          idea.value=voiceBase+text;
          voiceNotice('✅ 识别完成：'+text);
        }else{
          voiceNotice('录音已收到但未识别到文字：请靠近麦克风、提高音量、连续说 3 秒以上，或手动填写');
        }
      }catch(e){
        voiceNotice('本地语音识别失败：'+(e.message||e));
        mark('本地语音识别失败：'+(e.message||e));
      }finally{
        voiceBtn.disabled=false;voiceBtn.textContent='🎤 语音输入';stopMic();
      }
    };
    const startVoice=async()=>{
      stopMic();
      voiceBtn.disabled=true;voiceBtn.textContent='🎙️ 请求麦克风…';
      voiceNotice('正在请求麦克风权限，请在弹窗中点击「允许」…');
      try{
        micStream=await navigator.mediaDevices.getUserMedia({audio:true});
      }catch(e){
        stopMic();voiceBtn.disabled=false;voiceBtn.textContent='🎤 语音输入';
        const msg=e.name==='NotAllowedError'?'麦克风权限被拒绝，请点击弹窗「允许」或在地址栏开启麦克风'
          :(e.name==='NotFoundError'?'未检测到可用麦克风设备':'无法访问麦克风：'+e.message);
        voiceNotice('语音输入不可用：'+msg);mark('语音输入不可用：'+msg);return;
      }
      try{
        audioCtx=new (global.AudioContext||global.webkitAudioContext)();
        const ana=audioCtx.createAnalyser();ana.fftSize=512;
        audioCtx.createMediaStreamSource(micStream).connect(ana);
        const buf=new Uint8Array(ana.frequencyBinCount);
        meterTimer=setInterval(()=>{
          ana.getByteTimeDomainData(buf);
          let sum=0;for(let i=0;i<buf.length;i++){const v=(buf[i]-128)/128;sum+=v*v;}
          voiceMeterFill.style.width=Math.min(100,Math.round(Math.sqrt(sum/buf.length)*350))+'%';
        },100);
      }catch(_){}
      const types=['audio/webm;codecs=opus','audio/webm','audio/ogg;codecs=opus','audio/mp4'];
      mimeType=types.find(t=>MediaRecorder.isTypeSupported(t))||'';
      try{
        recorder=new MediaRecorder(micStream,mimeType?{mimeType}:undefined);
      }catch(e){
        stopMic();voiceBtn.disabled=false;voiceBtn.textContent='🎤 语音输入';
        voiceNotice('无法启动录音：'+e.message);mark('无法启动录音：'+e.message);return;
      }
      chunks=[];
      recorder.ondataavailable=ev=>{if(ev.data&&ev.data.size)chunks.push(ev.data);};
      recorder.onstop=()=>{
        recording=false;
        stopMic();
        const blob=new Blob(chunks,{type:mimeType||'audio/webm'});
        if(blob.size<200){voiceBtn.textContent='🎤 语音输入';voiceNotice('录音过短或未采集到声音，请重试');return;}
        uploadAudio(blob);
      };
      voiceBase=idea.value.trim()?idea.value.trim()+' ':'';
      try{recorder.start(200);}catch(e){
        stopMic();voiceBtn.disabled=false;voiceBtn.textContent='🎤 语音输入';
        voiceNotice('无法启动录音：'+e.message);mark('无法启动录音：'+e.message);return;
      }
      recording=true;voiceBtn.disabled=false;voiceBtn.textContent='⏹ 停止并转写';
      voiceNotice('🎙️ 正在录音，请说话（下方绿条表示麦克风音量），说完点「停止并转写」…');
    };
    const voiceBtn=btn(canRecord?'🎤 语音输入':'🎤 语音不可用',()=>{
      if(!canRecord){voiceNotice('当前浏览器不支持录音，请使用 Chrome 或 Edge');mark('当前浏览器不支持录音');return;}
      if(recording){recording=false;if(recorder&&recorder.state!=='inactive')recorder.stop();return;}
      startVoice();
    });
    voiceBtn.title=canRecord?'录音后由本地离线模型转写为文字，结果填入上方输入框':'当前浏览器不支持 MediaRecorder，请使用 Chrome / Edge';
    const startBtn=btn('发起 Agent 讨论',async()=>{
      if(recording){recording=false;if(recorder&&recorder.state!=='inactive')recorder.stop();stopMic();voiceNotice('');}
      const text=idea.value.trim();if(!text){mark('请先填写项目想法');return;}
      startBtn.disabled=true;mark('');
      try{
        const r=await discussApi('/api/final/discussions',{idea:text,mode:online.checked?'model':'local'});
        renderDiscuss(r);
      }catch(e){mark('发起讨论失败：'+e.message);startBtn.disabled=false;}
    },'st-primary');
    idea.style.flex='1 1 0';idea.style.minWidth='0';voiceBtn.style.flex='0 0 auto';
    const ideaRow=E('div','studio-tools');append(ideaRow,idea,voiceBtn);
    const actions=E('div','studio-tools');append(actions,startBtn,modeLabel);
    const form=E('div','st-form');append(form,E('label','','项目想法'),ideaRow,actions,voiceState);p.appendChild(form);
    const rec=discussRecord;
    if(!rec){p.appendChild(E('div','st-empty','尚未发起讨论。填写想法后点击「发起 Agent 讨论」。'));body.replaceChildren(p);watchDiscuss();return;}
    const status=E('div','st-run-notice','第 '+(rec.revision||1)+' 轮 · '+(rec.mode==='model'?'在线模型':'本地规则')+' · '+(DISCUSS_STAGES[rec.status]||rec.status)+(rec.error?' · '+rec.error:''));
    p.appendChild(status);
    if(rec.proposals&&rec.proposals.length){
      p.appendChild(E('h4','','角色独立提案'));
      rec.proposals.forEach(item=>p.appendChild(discussCard(DISCUSS_ROLES[item.role]||item.role,item.points)));
    }
    if(rec.critiques&&rec.critiques.length){
      p.appendChild(E('h4','','交叉质疑与建议'));
      rec.critiques.forEach(item=>p.appendChild(discussCard((DISCUSS_ROLES[item.author]||item.author)+' → '+(DISCUSS_ROLES[item.target]||item.target),[item.concern,item.suggestion])));
    }
    if(rec.consensus){
      p.appendChild(E('h4','','需求基线（共识）'));
      (rec.consensus.requirements||[]).forEach(item=>p.appendChild(discussCard(item.title,[item.acceptance])));
      if(rec.consensus.decisions&&rec.consensus.decisions.length)p.appendChild(discussCard('讨论取舍',rec.consensus.decisions));
      if(rec.consensus.open_questions&&rec.consensus.open_questions.length)p.appendChild(discussCard('待澄清',rec.consensus.open_questions));
    }
    if(rec.status==='AWAITING_APPROVAL'&&rec.consensus){
      const clarify=E('input');clarify.type='text';clarify.placeholder='可选：对基线的补充说明';clarify.style.width='100%';
      const operator=E('input');operator.value='产品经理';operator.style.maxWidth='180px';
      const approve=btn('确认基线并进入设计',async()=>{
        approve.disabled=true;
        try{
          const extra=clarificationText();
          const clarification=[clarify.value,extra].filter(Boolean).join('\n');
          const r=await discussApi('/api/final/discussions/'+rec.id+'/approve',{operator:operator.value||'产品经理',clarification});renderDiscuss(r);
        }catch(e){mark('确认失败：'+e.message);approve.disabled=false;}
      },'st-primary');
      const row=E('div','studio-tools');append(row,operator,clarify,approve);p.appendChild(row);
    }
    if(rec.status==='DESIGN_REVIEW'&&rec.contract){
      p.appendChild(E('h4','','Design Spec（工程契约）'));
      const res=E('input');res.type='text';res.value=rec.contract.resource||'';res.placeholder='资源名，如 entries';res.style.maxWidth='220px';
      const save=btn('确认 Design Spec',async()=>{
        save.disabled=true;
        try{const contract={...rec.contract,resource:res.value.trim()||rec.contract.resource};const r=await discussApi('/api/final/discussions/'+rec.id+'/confirm-design',{operator:'设计师',contract,accept_partial:true});renderDiscuss(r);}catch(e){mark('确认规格失败：'+e.message);save.disabled=false;}
      },'st-primary');
      const row=E('div','studio-tools');append(row,E('span','','资源名'),res,save);p.appendChild(row);
      p.appendChild(E('pre','',JSON.stringify(rec.contract,null,2)));
    }
    if(rec.spec){
      p.appendChild(E('h4','','已冻结规格 · '+rec.spec.title));
      p.appendChild(E('div','st-intake-output',rec.spec.title+' · '+(rec.spec.requirements||[]).length+' 条已确认需求 · '+rec.spec.spec_id));
      const load=btn('载入规格到流程画布',()=>{
        try{
          const spec=rec.spec;
          const tasks=(spec.stages||[]).map((st,idx)=>({task_id:st.stage_id||('S-'+(idx+1)),title:st.name,role:st.role,dependencies:st.depends_on||[],deliverable:st.deliverable,priority:10,description:'',acceptance_criteria:(st.acceptance_criteria||[]).join('；'),model_profile:'default',status:'PLANNED',x:35+(idx%3)*223,y:48+Math.floor(idx/3)*174}));
          let briefId=graph.brief_id;try{const b=briefForSpec();if(b&&b.brief_id)briefId=b.brief_id;}catch(_){}
          graph={...graph,name:spec.title,brief_id:briefId||spec.spec_id,tasks:tasks.length?tasks:graph.tasks};
          selected=graph.tasks[0]&&graph.tasks[0].task_id;mark('');save();
          mark('已将规格 '+spec.spec_id+' 载入流程画布');setTab('canvas');
        }catch(e){mark('载入画布失败：'+e.message);}
      },'st-primary');
      const dspec=btn('下载规格 JSON',()=>download(spec_id_name(rec.spec)+'.json',JSON.stringify(rec.spec,null,2)));
      const row=E('div','studio-tools');append(row,load,dspec);p.appendChild(row);
    }
    body.replaceChildren(p);
    watchDiscuss();
  }
  function spec_id_name(spec){return (spec&&spec.spec_id)||'design-spec';}
  function renderDeliveries(){
    const panel=E('div','studio-view');
    append(panel,E('div','studio-eyebrow','HISTORY / GENERATED CODE'),E('h3','','历史任务 · 已产出前后端代码'),E('p','','以下是已跑通并生成可运行前后端代码的试运行。可直接在下方选择任务，也可用左侧「历史任务」下拉框切换项目。'));
    const actions=E('div','studio-tools');append(actions,btn('刷新清单',async()=>{await loadDeliveries();renderBody();}));panel.appendChild(actions);
    if(!selectedDelivery){
      const sorted=[...deliveries].sort((a,b)=>{
        const pa=deliveryMeta(a.trial_id).pinned?1:0,pb=deliveryMeta(b.trial_id).pinned?1:0;
        if(pa!==pb)return pb-pa;
        const ta=Date.parse(a.updated_at||a.created_at||'')||0,tb=Date.parse(b.updated_at||b.created_at||'')||0;
        return tb-ta;
      });
      if(!sorted.length){
        append(panel,E('div','st-empty','暂无历史任务。先到「运行工作台」跑通并生成源码与交付，或点上方「刷新清单」重新读取。'));
        const go=E('div','studio-tools');append(go,btn('去运行工作台',()=>setTab('trials'),'st-primary'));panel.appendChild(go);
        body.appendChild(panel);return;
      }
      panel.appendChild(E('h4','','可查看的历史任务 · '+sorted.length+' 项'));
      sorted.forEach(d=>{
        const meta=deliveryMeta(d.trial_id);
        const row=E('div','st-history-item');
        const info=append(E('div'),
          E('b','',deliveryName(d)+(meta.pinned?' ★':'')+(meta.archived?'（已归档）':'')),
          E('small','',d.trial_id+' · '+(d.mode||'—')+' · 端口 '+(d.port||'—')+' · '+historyDate(d.updated_at||d.created_at)));
        append(row,info,btn('查看交付',()=>showDelivery(d.trial_id),'st-primary'));
        panel.appendChild(row);
      });
      body.appendChild(panel);return;
    }
    const d=selectedDelivery;
    append(panel,E('h3','',deliveryName(d)),E('p','','试运行 '+d.trial_id+' · 模式 '+(d.mode||'—')));
    const meta=E('div','st-intake-checks');
    [['项目',d.project],['试运行 ID',d.trial_id],['端口',String(d.port||'—')],['启动命令',d.run||'—'],['访问地址',d.url||'—']].forEach(([k,v])=>append(meta,append(E('div','st-intake-check'),E('b','',k+'：'),E('span','',v))));
    panel.appendChild(meta);
    append(panel,E('h4','','已生成文件'),...((d.files||[]).map(f=>E('div','st-intake-output',f))));
    const ops=E('div','studio-tools');
    append(ops,btn('返回任务列表',()=>{
      selectedDelivery=null;
      const label=doc.getElementById('history-task-label');
      if(label)label.textContent='选择已产出代码的任务…';
      renderHistoryPanel();renderBody();
    }));
    append(ops,btn('打开应用',()=>launchDelivery(d)));
    append(ops,btn('查看源码与交付',()=>openTrialDelivery(d.trial_id)));
    panel.appendChild(ops);body.appendChild(panel);
  }
  async function openTrialDelivery(trialId){
    try{
      const resp=await apiFetch('/api/studio/workflow-trials/'+encodeURIComponent(trialId)+'/deliverable',{cache:'no-store'});
      if(!resp.ok)throw Error('HTTP '+resp.status);
      const data=await resp.json();currentDeliverable=data.deliverable;await loadDeliveryVersions(trialId);openTrials();
    }catch(e){notice='读取交付详情失败：'+e.message;renderStatus();}
  }
  async function launchDelivery(d){
    const base='/api/studio/workflow-trials/'+encodeURIComponent(d.trial_id)+'/deliverable';
    let url=d.url||'';
    try{
      let resp=await apiFetch(base+'/run',{cache:'no-store'});
      let state=resp.ok?await resp.json():{};
      if(!state.running){
        notice='正在启动 '+d.project+' 的交付服务…';renderStatus();
        resp=await apiFetch(base+'/run',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
        if(!resp.ok){const t=await resp.text();throw Error(t.slice(0,120));}
        state=await resp.json();
      }
      for(let i=0;i<20&&!state.running;i++){
        await new Promise(r=>setTimeout(r,300));
        const s=await apiFetch(base+'/run',{cache:'no-store'});
        if(s.ok)state=await s.json();
      }
      url=(state.running&&state.url)||state.preferred_url||url;
      if(!url)throw Error('未获取到访问地址');
      notice='已启动 '+d.project+'：'+url;renderStatus();
      global.open(url,'_blank');
    }catch(e){notice='启动应用失败：'+e.message;renderStatus();}
  }

  function renderHistory(){
    const panel=E('div','studio-view');append(panel,E('h3','','试运行与历史追溯'),E('p','','本地试运行仅检查可执行结构与调度波次；真实运行通过 P6 API 读取，两类记录明确区分。'));
    const actions=E('div','studio-tools');append(actions,btn('读取真实后端历史',readRemote,'st-primary'),btn('返回画布',()=>setTab('canvas')));
    panel.appendChild(actions);panel.appendChild(E('p','',backendState));
    if(history.length)history.forEach((h,i)=>{
      const row=E('div','st-history-item');append(row,append(E('div'),E('b','',h.name+' · '+(h.result.valid?'结构校验通过':'结构校验失败')),E('small','',h.id+' · '+new Date(h.time).toLocaleString()+' · 本地试算')),btn('查看波次',()=>{const box=doc.getElementById('st-dry-detail');clear(box);box.appendChild(E('h3','',h.id+' · 试运行详情'));if(h.result.issues.length)box.appendChild(E('pre','',h.result.issues.join('\n')));const line=E('div','st-timeline');h.result.waves.forEach((wave,j)=>append(line,append(E('div','st-timeline-row'),E('b','','WAVE '+(j+1)),E('span','',wave.map(id=>h.graph.tasks.find(t=>t.task_id===id)?.title||id).join(' / ')),E('small','',wave.length+' 节点'))));box.appendChild(line);box.scrollIntoView({block:'nearest'});}));panel.appendChild(row);
    });else panel.appendChild(E('div','st-empty','暂无本地试运行记录'));
    const detail=E('div','st-history-detail');detail.id='st-dry-detail';panel.appendChild(detail);
    if(history.length){const h=history[0];append(detail,E('h3','','最近一次 · '+(h.result.valid?'验证通过':'验证失败')));if(h.result.issues.length)detail.appendChild(E('pre','',h.result.issues.join('\n')));const line=E('div','st-timeline');h.result.waves.forEach((wave,j)=>append(line,append(E('div','st-timeline-row'),E('b','','WAVE '+(j+1)),E('span','',wave.map(id=>h.graph.tasks.find(t=>t.task_id===id)?.title||id).join(' / ')),E('small','','本地试算'))));detail.appendChild(line);}
    panel.appendChild(E('h3','','真实后端运行'));remoteRuns.forEach(r=>{const id=r.run_id||r.runId;if(!id)return;append(panel,append(E('div','st-history-item'),append(E('div'),E('b','',id),E('small','',String(r.status||'已记录'))),btn('证据详情',async()=>{try{const resp=await apiFetch('/api/runs/'+encodeURIComponent(id));if(!resp.ok)throw Error('HTTP '+resp.status);remoteDetail=await resp.json();}catch(e){remoteDetail={error:e.message};}renderBody();})));});if(!remoteRuns.length)panel.appendChild(E('div','st-empty','尚未读取真实运行，或后端无记录'));if(remoteDetail)panel.appendChild(E('pre','',JSON.stringify(remoteDetail,null,2)));body.appendChild(panel);
  }
  header();
  const historyTrigger=doc.getElementById('history-task-trigger');
  if(historyTrigger)historyTrigger.addEventListener('click',()=>toggleHistoryPanel());
  const historyMore=doc.getElementById('history-task-more');
  if(historyMore)historyMore.addEventListener('click',()=>{histCollapsed.value=!histCollapsed.value;renderHistoryPanel();});
  const archiveToggle=doc.getElementById('history-task-archived-toggle');
  if(archiveToggle)archiveToggle.addEventListener('click',()=>{histShowArchived.value=!histShowArchived.value;renderHistoryPanel();});
  doc.addEventListener('click',e=>{
    const menu=doc.getElementById('hist-context-menu');
    if(menu&&!menu.contains(e.target))closeHistMenu();
    const panel=doc.getElementById('history-task-panel'),trigger=doc.getElementById('history-task-trigger');
    if(panel&&trigger&&!panel.hidden&&!panel.contains(e.target)&&!trigger.contains(e.target))toggleHistoryPanel(false);
  });
  loadDeliveries().then(()=>{if(tab==='deliveries')renderBody();});
  const page=doc.getElementById('studio-page');
  function syncPage(){doc.body.classList.toggle('studio-open',page.classList.contains('active'));}
  new MutationObserver(syncPage).observe(page,{attributes:true,attributeFilter:['class']});
  if(typeof global.P5ActivatePage==='function')global.P5ActivatePage('studio');
  syncPage();
  global.TaskflowStudio=Object.freeze({...api,openProjectReview});
})(typeof window!=='undefined'?window:globalThis);
