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
  const KEY = 'taskflow.studio.v1', HIST = 'taskflow.studio.history.v1', MODEL = 'taskflow.studio.model.v1', INTAKE = 'taskflow.studio.intake.v1';
  const safeRead = (k, fallback) => { try { return JSON.parse(global.localStorage.getItem(k)) || fallback; } catch (_) { return fallback; } };
  const safeWrite = (k,v) => { try {global.localStorage.setItem(k,JSON.stringify(v));return true;}catch(_){return false;} };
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
  let intake=global.TaskflowIntake, intakeDraft=intake?safeRead(INTAKE,intake.initial()):null, intakePreview=null;
  let profile=safeRead(MODEL,{provider:'DeepSeek',base:'https://api.deepseek.com/v1',model:'deepseek-chat'});
  if(!Array.isArray(history))history=[];
  const E=(tag,cls,txt)=>{const e=doc.createElement(tag);if(cls)e.className=cls;if(txt!==undefined)e.textContent=txt;return e;};
  const btn=(label,fn,cls='')=>{const e=E('button',cls,label);e.type='button';e.addEventListener('click',fn);return e;};
  const append=(host,...children)=>{children.forEach(c=>host.appendChild(c));return host;};
  const badge=(text,tone='')=>append(E('span','st-badge '+tone),E('i','st-dot'),E('span','',text));
  const clear=e=>{e.replaceChildren();};
  let metrics,body,stage,edges,inspector,status,cards,canvas;
  function mark(text){dirty=true;simulation=null;notice=text||'草稿有未保存更改';renderMetrics();renderStatus();}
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
  function setTab(next){tab=next;renderBody();}
  function header(){
    clear(root);const head=E('div','studio-head'), text=E('div');
    append(text,E('div','studio-eyebrow','TASKFLOW / WORKFLOW DESIGN STUDIO'),E('div','studio-title','流程设计工作台'),E('div','studio-subtitle','设计、校验、观测 · 软件工程全生命周期'));
    const action=E('div','studio-head-actions');
    append(action,btn('项目输入',()=>setTab('intake')),btn('保存草稿',save),btn('导出 JSON',()=>download('taskflow-workflow.json',JSON.stringify(graph,null,2)),'st-primary'));
    append(root,append(head,text,action));metrics=E('div','studio-overview');root.appendChild(metrics);
    renderMetrics();
    const tabs=E('div','studio-tabs');[['intake','项目输入'],['live','真实模型评审'],['canvas','流程画布'],['trials','运行工作台'],['models','模型与 API'],['history','执行与历史']].forEach(([id,label])=>{const b=btn(label,id==='trials'?openTrials:()=>setTab(id),'st-tab'+(tab===id?' active':''));b.dataset.stTab=id;tabs.appendChild(b);});
    root.appendChild(tabs);body=E('div');root.appendChild(body);renderBody();
  }
  function renderBody(){
    root.querySelectorAll('[data-st-tab]').forEach(b=>b.classList.toggle('active',b.dataset.stTab===tab));
    clear(body);status=null;
    if(tab==='intake'&&intake)return renderIntake();
    if(tab==='live')return renderLive();
    if(tab==='models')return renderModels();
    if(tab==='history')return renderHistory();
    if(tab==='trials')return renderTrials();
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
    bindField(form,'项目目标 / 自然语言需求 *','goal','例如：开发一个用于校园社团沟通的网页应用，支持消息发送、查询和会话管理。',true);
    bindField(form,'目标用户','users','例如：学生、社团负责人');
    bindField(form,'技术约束与非功能需求','constraints','例如：使用测试数据、可本地启动、完成核心流程；不需要真实付款。',true);
    append(form,btn('载入校园报名验收案例',()=>{
      intakeDraft=clone(intake.examples.registration);
      safeWrite(INTAKE,intakeDraft);
      intakePreview=null;
      activeReviewBrief=null;
      renderBody();
    }));
    const featureTitle=E('div','st-intake-feature-title');append(featureTitle,E('h4','','功能需求与验收条件 *'),btn('＋ 添加功能',()=>{if(intakeDraft.features.length>=12)return;intakeDraft.features.push({name:'',acceptance:''});persist();renderBody();}));form.appendChild(featureTitle);
    intakeDraft.features.forEach((row,i)=>{
      const box=E('div','st-intake-feature'),head=E('div','st-intake-feature-head');
      append(head,E('span','st-intake-req','REQ-'+String(i+1).padStart(3,'0')+'  /  AC-'+String(i+1).padStart(3,'0')));if(intakeDraft.features.length>1)head.appendChild(btn('移除',()=>{intakeDraft.features.splice(i,1);persist();renderBody();},'st-danger'));box.appendChild(head);
      [['name','功能描述','例如：用户可以发送文本消息'],['acceptance','可验收条件','例如：发送成功后，会话列表显示最新消息']].forEach(([key,label,placeholder])=>{
        const wrap=E('label','',label),input=E(key==='acceptance'?'textarea':'input');if(key==='name')input.type='text';else input.rows=2;input.value=row[key]||'';input.placeholder=placeholder;input.addEventListener('input',()=>{row[key]=input.value;persist();});append(wrap,input);box.appendChild(wrap);
      });form.appendChild(box);
    });
    const buttons=E('div','studio-tools');buttons.style.marginTop='16px';
    append(buttons,btn('生成需求与规划草案',()=>{try{const brief=intake.buildBrief(intakeDraft),plan=intake.buildPlan(brief);intakePreview={brief,plan};activeReviewBrief=brief;notice='已生成规划草案（规则模板，未调用 AI）';renderSummary();}catch(e){notice=e.message;renderSummary();}},'st-primary'),btn('载入即时通讯案例',()=>{intakeDraft=clone(intake.examples.chat);safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;renderBody();}),btn('载入内容社区案例',()=>{intakeDraft=clone(intake.examples.community);safeWrite(INTAKE,intakeDraft);intakePreview=null;activeReviewBrief=null;renderBody();}));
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
        append(actions,btn('真实模型分析与评审',()=>{setTab('live');refreshLive();},'st-primary'),btn('预览可编辑流程图',()=>{graph=normalize(plan,plan.source);selected=graph.tasks[0]?.task_id;records=[];mark('已载入项目规划草案，可自定义节点 / 依赖');setTab('canvas');}),btn('导出需求与规划 JSON',()=>download(brief.brief_id+'.json',JSON.stringify({brief,plan},null,2))),btn('创建任务并进入规格确认',()=>{
          if(!global.P5Flow){notice='现有任务流程尚未加载';renderSummary();return;}
          try{const chosen=graph.brief_id===brief.brief_id?graph:plan;const structure=validate(chosen),trace=intake.validateTrace(brief,chosen);if(!structure.valid||!trace.valid)throw Error(structure.issues.concat(trace.issues).join('；'));const task=global.P5Flow.createTask(brief.project_name,brief.template_id);const spec=intake.structuredSpec(brief,chosen);global.P5Flow.submitIdea(intake.asText(brief),spec);graph=normalize(chosen,chosen.source);selected=graph.tasks[0]?.task_id;records=[];save();notice='已创建本地项目 '+task.taskId+'，等待人工冻结规格';setTab('canvas');global.P5ActivatePage('spec');}
          catch(e){notice='创建任务失败：'+e.message;renderSummary();}
        },'st-primary'));summary.appendChild(actions);
      }else{
        append(summary,E('h4','','生成后的交付物'),E('div','st-intake-output','① 需求规格草案：项目目标、REQ / AC 编号与验收标准'),E('div','st-intake-output','② WBS / DAG：每项需求关联开发与测试节点'),E('div','st-intake-output','③ 人工确认：规格冻结之后才可进入执行'),E('div','st-intake-output','④ 质量门禁及历史：保留通过、失败、重试和证据引用'),E('div','st-intake-output','⑤ 课程验收：用不同项目案例比较模板、DAG、校验结果与观测记录'));
      }
      append(summary,E('p','',notice||''),E('p','','当前为本地规划功能。未接入真实模型的环节会明确显示为草案或模拟。模型的正式执行仍需后端主链路联调。'));
    }
    append(view,form,summary);body.appendChild(view);renderSummary();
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
    const defs=svg('defs'),marker=svg('marker',{id:'studio-arrow',viewBox:'0 0 10 10',refX:8,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'});marker.appendChild(svg('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'#72949e'}));defs.appendChild(marker);edges.appendChild(defs);
    graph.tasks.forEach(t=>t.dependencies.forEach(d=>{
      const source=graph.tasks.find(s=>s.task_id===d);if(!source)return;
      const sx=source.x+172, sy=source.y+46,tx=t.x,ty=t.y+46;
      let path;
      if(tx>=sx+15){const m=(sx+tx)/2;path='M '+sx+' '+sy+' C '+m+' '+sy+' '+m+' '+ty+' '+tx+' '+ty;}
      else if(t.x+172<=source.x-15){const a=source.x,b=t.x+172,m=(a+b)/2;path='M '+a+' '+sy+' C '+m+' '+sy+' '+m+' '+ty+' '+b+' '+ty;}
      else {const a=source.x+86,b=t.x+86,ys=source.y+94,yt=t.y;const m=(ys+yt)/2;path='M '+a+' '+ys+' C '+a+' '+m+' '+b+' '+m+' '+b+' '+yt;}
      edges.appendChild(svg('path',{d:path,fill:'none',stroke:'#72949e','stroke-width':1.5,'marker-end':'url(#studio-arrow)'}));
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
  let liveConfig=null, liveRecords=[], liveSelected=null, liveBusy=false,liveMessage='点击检测后端配置，并选择当前项目的评审角色。';
  async function liveRequest(path,options={}){
    const token=new URLSearchParams(global.location.search).get('token');
    const headers={'Accept':'application/json',...(options.headers||{})};
    if(token)headers.Authorization='Bearer '+token;
    const response=await fetch(path,{cache:'no-store',...options,headers});
    const data=await response.json();
    if(!response.ok||!data.ok)throw Error(data.error||('HTTP '+response.status));
    return data;
  }
  async function refreshLive(){
    try{liveConfig=await liveRequest('/api/studio/model');const data=await liveRequest('/api/studio/reviews');liveRecords=data.reviews||[];liveMessage=liveConfig.configured?'后端配置已读取（实际连通性以成功调用为准）':'尚未配置 LLM_API_KEY，请检查项目根目录 .env';}catch(e){liveMessage='无法读取后端：'+e.message;}
    if(tab==='live')renderBody();
  }
  async function runLive(role,brief){
    if(liveBusy)return;
    liveBusy=true;liveMessage='正在真实调用 '+(LIVE_ROLES.find(r=>r[0]===role)?.[1]||role)+'，请稍候…';liveSelected=null;renderBody();
    try{const data=await liveRequest('/api/studio/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role,brief})});liveSelected=data.review;liveMessage=liveSelected.status==='SUCCEEDED'?'真实模型调用已完成，等待人工评审':'真实模型调用失败，已记录失败原因';const h=await liveRequest('/api/studio/reviews');liveRecords=h.reviews||[];}catch(e){liveMessage='调用失败：'+e.message;}finally{liveBusy=false;if(tab==='live')renderBody();}
  }
  async function decideLive(decision){
    if(!liveSelected||liveBusy)return;
    liveBusy=true;renderBody();
    try{const record=await liveRequest('/api/studio/reviews/'+encodeURIComponent(liveSelected.review_id)+'/decision',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision})});liveSelected=record.review;liveMessage='已留存人工决定：'+decision+'。建议需人工转录至需求或规划草案。';const h=await liveRequest('/api/studio/reviews');liveRecords=h.reviews||[];}catch(e){liveMessage=e.message;}finally{liveBusy=false;if(tab==='live')renderBody();}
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
    intakeDraft.features=(lines.length>1?lines.slice(1,13):['']).map(name=>({name,acceptance:''}));
    intakePreview=null;activeReviewBrief=null;notice='已保留旧任务文本。请补齐每项功能及验收条件，再生成草案并进入真实模型评审。';
    safeWrite(INTAKE,intakeDraft);global.P5ActivatePage('studio');setTab('intake');
  }
  function renderLive(){
    const p=E('div','studio-view');
    append(p,E('div','studio-eyebrow','REAL MODEL / HUMAN REVIEW'),E('h3','','真实模型分析与评审'),E('p','','本页调用后端环境中配置的 API。每个角色由用户单独触发，只返回需求、架构或质量建议，不自动执行代码。项目输入会发送给你配置的模型服务。'));
    const tools=E('div','studio-tools');append(tools,btn('检测后端与刷新记录',refreshLive,'st-primary'),btn('返回项目输入',()=>setTab('intake')));p.appendChild(tools);
    append(p,E('p','',liveMessage));
    if(liveConfig)p.appendChild(badge(liveConfig.configured?'已配置 · '+liveConfig.model:'未配置密钥',liveConfig.configured?'':'warning'));
    let brief=null;
    try{brief=activeReviewBrief||intakePreview?.brief||intake.buildBrief(intakeDraft);}catch(_){}
    append(p,E('h3','','当前项目'));
    if(brief){
      append(p,E('p','',brief.project_name+' · '+brief.brief_id+' · '+brief.requirements.length+' 条需求'));
      const roles=E('div','studio-tools');
      LIVE_ROLES.forEach(([id,label])=>{const b=btn('调用 '+label,()=>runLive(id,brief),'st-primary');b.disabled=liveBusy||(liveConfig&&!liveConfig.configured);roles.appendChild(b);});p.appendChild(roles);
    }else p.appendChild(E('div','st-empty','请先在项目输入页填写完整的需求与验收条件。'));
    if(liveBusy)p.appendChild(E('p','','处理中，请勿重复触发。等待真实服务响应。'));
    if(liveSelected){
      const r=liveSelected;
      append(p,E('h3','','评审详情'),E('p','',r.review_id+' · '+r.role+' · '+r.status+' · '+r.model+' · '+(r.duration_ms??'—')+' ms'));
      if(r.error)p.appendChild(E('p','st-intake-problem',r.error));
      if(r.result){
        append(p,E('h4','','模型摘要'),E('p','',r.result.summary));
        const list=E('div','st-intake-trace');
        (r.result.findings||[]).forEach(f=>append(list,append(E('div','st-intake-trace-row'),E('b','',f.requirement_id||'通用建议'),E('small','',f.issue),E('small','','建议：'+f.suggestion))));p.appendChild(list);
        (r.result.next_steps||[]).forEach(s=>p.appendChild(E('div','st-intake-output',s)));
        append(p,E('h4','','观测数据'),E('pre','',JSON.stringify({call_id:r.result.call_id,request_ref:r.result.request_ref,response_ref:r.result.response_ref,usage:r.usage,decision:r.decision,created_at:r.created_at,decision_at:r.decision_at},null,2)));
        if(!r.decision){const d=E('div','studio-tools');const accept=btn('接受建议（人工）',()=>decideLive('ACCEPTED'),'st-primary'),reject=btn('驳回建议（人工）',()=>decideLive('REJECTED'),'st-danger');accept.disabled=reject.disabled=liveBusy;append(d,accept,reject);p.appendChild(d);}
        else p.appendChild(badge('人工决定：'+r.decision,r.decision==='REJECTED'?'warning':''));
        p.appendChild(btn('导出评审记录',()=>download(r.review_id+'.json',JSON.stringify(r,null,2))));
      }
    }
    append(p,E('h3','','真实模型调用历史'));
    if(!liveRecords.length)p.appendChild(E('div','st-empty','暂无记录，请刷新或发起真实调用。'));
    liveRecords.forEach(r=>append(p,append(E('div','st-history-item'),append(E('div'),E('b','',r.project_name+' · '+(LIVE_ROLES.find(x=>x[0]===r.role)?.[1]||r.role)),E('small','',r.review_id+' · '+r.status+' · '+(r.duration_ms??'—')+' ms · '+(r.decision||'待决策'))),btn('详情',async()=>{try{const d=await liveRequest('/api/studio/reviews/'+encodeURIComponent(r.review_id));liveSelected=d.review;}catch(e){liveMessage=e.message;}if(tab==='live')renderBody();}))));
    body.appendChild(p);
  }

  let versions=[], trials=[], currentTrial=null, trialBusy=false, trialMessage='';
  const trialLabels={READY:'待推进',RUNNING:'进行中',PAUSED:'暂停',WAITING_HUMAN:'待人工确认',PENDING:'待调度',PASSED:'检查通过',COMPLETED:'完成',REJECTED:'驳回',FAILED_TEST:'测试失败'};
  const eventLabels={TRIAL_CREATED:'创建试运行',PAUSED:'暂停',RESUMED:'恢复',NODE_STARTED:'调度节点',NODE_CHECKED:'依赖检查通过',HUMAN_GATE:'等待人工确认',APPROVED:'人工通过',REJECTED:'人工驳回',TRIAL_COMPLETED:'试运行完成',TEST_PASSED:'测试通过',TEST_FAILED:'测试失败',TEST_RETRY:'重试测试'};
  const trialPath='/api/studio/workflow-trials', versionPath='/api/studio/workflow-versions';
  const trialPost=(path,data)=>liveRequest(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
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
  let selectedTrialNode=null, selectedAuditFilter='all';
  const nodeReviewRoles={requirement:'需求评审',architect:'架构评审',decomposer:'规划评审','quality-gate':'质量评审',qa:'质量评审'};
  function renderTrials(){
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
      const brief=[activeReviewBrief,intakePreview?.brief,intake.validateBrief(intakeDraft).valid?intake.buildBrief(intakeDraft):null]
        .find(candidate=>candidate&&candidate.brief_id===graph.brief_id);
      const snapshot=clone(graph);
      if(brief){
        const trace=intake.validateTrace(brief,graph);
        if(!trace.valid)throw Error(trace.issues.join('；'));
        const {brief_id,project_name,goal,target_users,constraints,template_id,template_version,requirements}=brief;
        snapshot.review_brief={brief_id,project_name,goal,target_users,constraints,template_id,template_version,requirements};
      }
      const {version}=await trialPost(versionPath,{graph:snapshot});
      trialMessage='已锁定 v'+version.revision+' · '+version.digest.slice(0,12);
      await refreshTrials();
    },'st-primary');
    append(heading,append(E('div','studio-tools'),action('刷新',async()=>{
      await refreshTrials();
      if(currentTrial)currentTrial=(await liveRequest(trialPath+'/'+encodeURIComponent(currentTrial.id))).trial;
    }),lock));
    append(view,heading);
    if(trialBusy||trialMessage){
      const notice=E('p','st-run-notice',trialBusy?'正在处理…':trialMessage);
      notice.setAttribute('role','status');
      append(view,notice);
    }
    const layout=E('div','st-run-layout'), library=E('aside','st-run-side'), main=E('section','st-run-main');
    append(layout,library,main);
    append(view,layout);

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
          await refreshTrials();
        }));
      if(version.snapshot.tasks.some(task=>task.test_suite==='campus-registration')){
        append(row,action('运行容量缺陷案例',async()=>{
          currentTrial=(await trialPost(trialPath,{version_id:version.id,fixture:'capacity-defect'})).trial;
          selectedTrialNode=null;
          selectedAuditFilter='all';
          await refreshTrials();
        }));
      }
      append(library,row);
    }
    append(library,E('h4','','运行记录'));
    if(!trials.length)append(library,E('p','','暂无运行记录'));
    for(const trial of trials){
      const row=action(trial.id.slice(0,16)+' · '+trialLabels[trial.status],async()=>{
        currentTrial=(await liveRequest(trialPath+'/'+encodeURIComponent(trial.id))).trial;
        selectedTrialNode=null;
        selectedAuditFilter='all';
      },'st-run-link'+(currentTrial?.id===trial.id?' active':''));
      row.title=trial.id;
      append(library,row);
    }
    if(!currentTrial){
      append(main,E('div','st-empty','锁定当前草稿后，从侧栏创建试运行或打开历史记录。'));
      append(body,view);
      return;
    }

    const trial=currentTrial, tasks=trial.version.snapshot.tasks, nodes=Object.values(trial.nodes);
    const bar=E('div','studio-tools');
    append(main,append(E('div','st-run-header'),append(E('div'),E('h4','',trial.name),E('p','',trial.id+' · v'+trial.revision+' · '+trial.digest.slice(0,12))),
      badge(trialLabels[trial.status],['WAITING_HUMAN','PAUSED','REJECTED','FAILED_TEST'].includes(trial.status)?'warning':'')));
    const step=[['advance','推进就绪节点'],['pause','暂停']];
    const operations={READY:step,RUNNING:step,PAUSED:[['resume','恢复']],WAITING_HUMAN:[['approve','通过人工门禁'],['reject','驳回试运行']]};
    for(const [key,label] of operations[trial.status]||[]){
      bar.appendChild(action(label,async()=>{
        currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/action',{action:key,expected_seq:trial.events.length})).trial;
        if(currentTrial.waiting_node||currentTrial.failed_node)selectedTrialNode=currentTrial.waiting_node||currentTrial.failed_node;
        await refreshTrials();
      },key==='advance'||key==='approve'?'st-primary':undefined));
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
    append(main,append(bar,btn('导出复盘 JSON',()=>download(trial.id+'.json',JSON.stringify(trial,null,2)))));
    const modelReviews=nodes.flatMap(node=>node.reviews||[]);
    const attempts=nodes.flatMap(node=>node.test_attempts||[]);
    const kpis=E('div','st-run-metrics');
    for(const [label,value] of [['节点完成',nodes.filter(node=>node.status==='PASSED').length+' / '+nodes.length],
      ['事件',trial.events.length],['模型评审',modelReviews.length],['测试尝试',attempts.length]]){
      append(kpis,append(E('div'),E('small','',label),E('strong','',String(value))));
    }
    append(main,kpis);
    const detail=E('div','st-run-detail'), graphPane=E('div','st-run-panel'), inspector=E('div','st-run-panel');
    append(detail,graphPane,inspector);
    append(main,detail);
    const byId=new Map(tasks.map(task=>[task.task_id,task]));
    const selectedTask=byId.get(selectedTrialNode)||byId.get(trial.waiting_node)||byId.get(trial.failed_node)||tasks[0];
    append(graphPane,E('h4','','依赖与调度波次'));
    validate(trial.version.snapshot).waves.forEach((wave,index)=>{
      const strip=E('div','st-wave-nodes');
      for(const id of wave){
        const task=byId.get(id), node=trial.nodes[id];
        const tile=btn('',()=>{selectedTrialNode=id;renderBody();},'st-wave-node'+(id===selectedTask.task_id?' active':''));
        append(tile,E('strong','',task.title),E('small','',id+' · '+trialLabels[node.status]));
        append(strip,tile);
      }
      append(graphPane,append(E('div','st-wave'),E('small','','波次 '+(index+1)),strip));
    });
    const id=selectedTask.task_id, node=trial.nodes[id];
    append(inspector,E('h4','','节点检查'),E('strong','',selectedTask.title));
    const meta=E('dl','st-node-meta');
    for(const [label,value] of [['状态',trialLabels[node.status]],['角色',roleInfo(selectedTask.role)[0]],
      ['依赖',selectedTask.dependencies.join('、')||'—'],['计划交付物',selectedTask.deliverable],
      ['关联需求',(selectedTask.requirement_ids||[]).join('、')||'—'],
      ['开始时间',node.started_at?new Date(node.started_at).toLocaleString():'—'],
      ['检查记录',node.evidence||'—']]){
      append(meta,E('dt','',label),E('dd','',value));
    }
    append(inspector,meta);
    if(trial.version.snapshot.review_brief&&nodeReviewRoles[selectedTask.role]){
      if(node.status==='PASSED'){
        append(inspector,action('调用真实'+nodeReviewRoles[selectedTask.role],async()=>{
          currentTrial=(await trialPost(trialPath+'/'+encodeURIComponent(trial.id)+'/node-review',{node_id:id})).trial;
          await refreshTrials();
        },'st-primary'));
      }else append(inspector,E('p','','推进此节点后可发起模型评审。'));
    }else if(nodeReviewRoles[selectedTask.role]){
      append(inspector,E('p','','从项目输入生成包含需求基线的草案并锁版，可为该节点调用模型评审。'));
    }

    const testOutcomes={accepted:'报名成功',duplicate:'重复报名',full:'名额已满'};
    for(const attempt of node.test_attempts||[]){
      const evidence=E('details','st-run-evidence');
      evidence.open=true;
      const fixture=attempt.fixture==='healthy'?'修正版样例':'容量缺陷样例';
      append(evidence,E('summary','','第 '+attempt.attempt_no+' 次 · '+fixture+' · '+(attempt.passed?'通过':'失败')),
        E('small','',attempt.duration_ms+' ms · '+new Date(attempt.finished_at).toLocaleString()));
      for(const result of attempt.cases){
        const expected=testOutcomes[result.expected.result]+'，'+result.expected.count+' 人';
        const actual=testOutcomes[result.actual.result]+'，'+result.actual.count+' 人';
        append(evidence,append(E('div','st-intake-output'),E('strong','',(result.passed?'通过 · ':'失败 · ')+result.name),
          E('p','','预期 '+expected+' · 实际 '+actual)));
      }
      append(inspector,evidence);
    }
    for(const review of node.reviews||[]){
      const evidence=E('details','st-run-evidence');
      append(evidence,E('summary','',(review.status==='SUCCEEDED'?'评审完成':'评审失败')+' · '+review.model+' · '+review.duration_ms+' ms'),
        E('small','',review.review_id),
        E('p','',review.result?.summary||review.error||''),
        E('small','','Token '+(review.usage?.total_tokens??'—')));
      for(const item of review.result?.findings||[]){
        append(evidence,E('p','',[item.requirement_id,item.issue,item.suggestion].filter(Boolean).join(' · ')));
      }
      append(inspector,evidence);
    }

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
      append(audit,row);
    }
    if(!findings.length)append(audit,E('p','','此筛选条件下暂无事件。'));
    append(main,audit);
    append(body,view);
  }


  function renderModels(){
    const p=E('div','studio-view');append(p,E('h3','','模型与 API 配置'),E('p','','在此维护非敏感模型配置。API Key 由后端 .env 或环境变量管理，不在网页输入、读取或保存密钥。模型配置不会自动写入后端。'));
    const form=E('div','st-model-grid st-form'),l=E('label','','模型服务商'),sel=E('select');
    const providers={'DeepSeek':['https://api.deepseek.com/v1','deepseek-chat'],'阿里云百炼':['https://dashscope.aliyuncs.com/compatible-mode/v1','qwen-plus'],'智谱 GLM':['https://open.bigmodel.cn/api/paas/v4','glm-4.5-flash'],'自定义 OpenAI 兼容':['','']};
    Object.keys(providers).forEach(k=>{const o=E('option','',k);o.value=k;sel.appendChild(o);});sel.value=profile.provider;append(l,sel);form.appendChild(l);
    const mod=field(form,'模型名称',profile.model,v=>profile.model=v);
    const base=field(form,'Base URL',profile.base,v=>profile.base=v);base.parentElement.classList.add('full');
    sel.addEventListener('change',()=>{profile.provider=sel.value;[profile.base,profile.model]=providers[sel.value];base.value=profile.base;mod.value=profile.model;preview.textContent=configText();});
    const saveProfile=()=>{profile={provider:sel.value,base:base.value.trim(),model:mod.value.trim()};safeWrite(MODEL,profile);preview.textContent=configText();}; 
    append(p,form);const tools=E('div','studio-tools');tools.style.margin='14px 0';append(tools,btn('保存模型配置',saveProfile,'st-primary'),btn('导出 .env 示例',()=>{saveProfile();download('taskflow.env.example',configText(),'text/plain');}),btn('检测 P6 后端',async()=>{try{const r=await fetch('/api/health',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const data=await r.json();backendState=data.ok?'P6 后端可访问 · 不代表大模型已认证':'P6 返回非正常状态';}catch(e){backendState='后端不可访问：'+e.message;}health.textContent=backendState;}));p.appendChild(tools);
    const health=E('p','',backendState);p.appendChild(health);
    const configText=()=>['LLM_API_KEY=请在后端本地填写','LLM_BASE_URL='+profile.base,'LLM_MODEL='+profile.model].join('\n');
    const preview=E('pre','',configText());p.appendChild(preview);
    append(p,E('p','','请把配置值填入项目根目录的 .env，并在后端环境变量中配置同名字段。现有网页的全面真实执行入口仍待 P1/P4/P6 联调；可进入「真实模型评审」发起单次真实模型调用。'));body.appendChild(p);
  }
  async function readRemote(){
    try{const r=await fetch('/api/runs',{cache:'no-store'});if(!r.ok)throw Error('HTTP '+r.status);const d=await r.json();remoteRuns=Array.isArray(d.runs)?d.runs:[];backendState='读取了 '+remoteRuns.length+' 条后端运行记录';}catch(e){backendState='读取后端历史失败：'+e.message;}renderBody();
  }
  function renderHistory(){
    const panel=E('div','studio-view');append(panel,E('h3','','试运行与历史追溯'),E('p','','本地试运行仅检查可执行结构与调度波次；真实运行通过 P6 API 读取，两类记录明确区分。'));
    const actions=E('div','studio-tools');append(actions,btn('读取真实后端历史',readRemote,'st-primary'),btn('返回画布',()=>setTab('canvas')),btn('打开原审计页面',()=>global.P5ActivatePage('audit')));
    panel.appendChild(actions);panel.appendChild(E('p','',backendState));
    if(history.length)history.forEach((h,i)=>{
      const row=E('div','st-history-item');append(row,append(E('div'),E('b','',h.name+' · '+(h.result.valid?'结构校验通过':'结构校验失败')),E('small','',h.id+' · '+new Date(h.time).toLocaleString()+' · 本地试算')),btn('查看波次',()=>{const box=doc.getElementById('st-dry-detail');clear(box);box.appendChild(E('h3','',h.id+' · 试运行详情'));if(h.result.issues.length)box.appendChild(E('pre','',h.result.issues.join('\n')));const line=E('div','st-timeline');h.result.waves.forEach((wave,j)=>append(line,append(E('div','st-timeline-row'),E('b','','WAVE '+(j+1)),E('span','',wave.map(id=>h.graph.tasks.find(t=>t.task_id===id)?.title||id).join(' / ')),E('small','',wave.length+' 节点'))));box.appendChild(line);box.scrollIntoView({block:'nearest'});}));panel.appendChild(row);
    });else panel.appendChild(E('div','st-empty','暂无本地试运行记录'));
    const detail=E('div','st-history-detail');detail.id='st-dry-detail';panel.appendChild(detail);
    if(history.length){const h=history[0];append(detail,E('h3','','最近一次 · '+(h.result.valid?'验证通过':'验证失败')));if(h.result.issues.length)detail.appendChild(E('pre','',h.result.issues.join('\n')));const line=E('div','st-timeline');h.result.waves.forEach((wave,j)=>append(line,append(E('div','st-timeline-row'),E('b','','WAVE '+(j+1)),E('span','',wave.map(id=>h.graph.tasks.find(t=>t.task_id===id)?.title||id).join(' / ')),E('small','','本地试算'))));detail.appendChild(line);}
    panel.appendChild(E('h3','','真实后端运行'));remoteRuns.forEach(r=>{const id=r.run_id||r.runId;if(!id)return;append(panel,append(E('div','st-history-item'),append(E('div'),E('b','',id),E('small','',String(r.status||'已记录'))),btn('证据详情',async()=>{try{const resp=await fetch('/api/runs/'+encodeURIComponent(id));if(!resp.ok)throw Error('HTTP '+resp.status);remoteDetail=await resp.json();}catch(e){remoteDetail={error:e.message};}renderBody();})));});if(!remoteRuns.length)panel.appendChild(E('div','st-empty','尚未读取真实运行，或后端无记录'));if(remoteDetail)panel.appendChild(E('pre','',JSON.stringify(remoteDetail,null,2)));body.appendChild(panel);
  }
  header();
  const page=doc.getElementById('studio-page');
  function syncPage(){doc.body.classList.toggle('studio-open',page.classList.contains('active'));}
  new MutationObserver(syncPage).observe(page,{attributes:true,attributeFilter:['class']});
  if(typeof global.P5ActivatePage==='function')global.P5ActivatePage('studio');
  syncPage();
  global.TaskflowStudio=Object.freeze({...api,openProjectReview});
})(typeof window!=='undefined'?window:globalThis);
