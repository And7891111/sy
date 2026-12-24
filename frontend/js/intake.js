(function(global){
  'use strict';
  const TEMPLATES=[
    {id:'TPL-SE-WORKFLOW',version:'3.0',name:'标准软件工程',extra:[]},
    {id:'TPL-CHAT-WORKFLOW',version:'3.0',name:'即时通讯 / 对话应用',extra:[['CHAT-CHECK','会话状态与消息一致性检查','tester','会话状态检查报告']]},
    {id:'TPL-CONTENT-COMMUNITY-WORKFLOW',version:'3.0',name:'内容社区 / 分享平台',extra:[['CONTENT-CHECK','内容流程与发布验收','tester','内容发布验证报告']]},
    {id:'TPL-CAMPUS-REGISTRATION',version:'3.0',name:'校园报名 / 容量验收',extra:[]}
  ];
  const trim=v=>String(v??'').trim(),copy=v=>JSON.parse(JSON.stringify(v)),MAX_FEATURES=30;
  const initial=()=>({name:'',goal:'',users:'',constraints:'',template:TEMPLATES[0].id,features:[{name:'',acceptance:''}]});
  const examples={
    registration:{name:'校园活动报名',goal:'实现社团活动报名并保证报名人数不超过名额。',users:'学生、活动组织者',constraints:'以两人名额和三位虚拟学生验证报名边界。',template:'TPL-CAMPUS-REGISTRATION',features:[
      {name:'报名容量与防重复',acceptance:'剩余名额允许报名；重复报名不占名额；满员后拒绝并保持人数不变。'}
    ]},
    chat:{name:'校园即时通讯原型',goal:'开发一个面向校园社团成员的轻量即时通讯应用，支持消息交流和会话管理。',users:'学生、社团负责人',constraints:'先实现本地演示版；使用虚拟测试数据；不实现真实支付或第三方账号登录。',template:TEMPLATES[1].id,features:[{name:'会话列表与消息发送',acceptance:'选择会话后可以发送文本消息；发送成功后列表显示最新消息。'},{name:'历史消息查询',acceptance:'刷新页面后仍能查看已保存的本地消息；按关键词查询返回匹配结果。'},{name:'未读消息状态',acceptance:'收到新的示例消息时未读数增加；打开会话后清零。'}]},
    community:{name:'校园学习笔记分享原型',goal:'开发一套校园学习经验分享平台，学生可以发布学习笔记、浏览内容并收藏。',users:'大学生、内容管理员',constraints:'只使用测试数据；UI 为原创设计；先完成可运行的最小版本。',template:TEMPLATES[2].id,features:[{name:'笔记发布与编辑',acceptance:'填写标题正文后可以发布；作者能修改自己的示例笔记。'},{name:'笔记列表与分类筛选',acceptance:'首页按最新发布时间展示笔记；切换分类仅显示对应笔记。'},{name:'收藏与取消收藏',acceptance:'点击收藏后出现在个人收藏列表；取消后立即移除。'}]},
    labBooking:{name:'实验室设备预约与借用平台',goal:'开发一个面向学生的实验室设备预约与借用平台，支持按日期查看设备空闲情况、提交预约申请并由管理员审核，借用后记录归还状态。',users:'在校学生、实验室管理员',constraints:'使用虚拟测试数据；不接入真实校园账号或支付；以少量设备与日期验证预约冲突、审核与归还边界。',template:TEMPLATES[0].id,features:[{name:'设备列表与空闲查询',acceptance:'按设备名称或类别筛选可得设备；选择日期后显示该日可预约时段，已被占用时段不可再选。'},{name:'预约提交与冲突校验',acceptance:'同一设备同一天同一时段只能提交一次预约；时段冲突时拒绝提交并说明冲突原因，不产生重复记录。'},{name:'管理员审核预约',acceptance:'待审核预约可批准或驳回；批准后设备在该时段变为占用，驳回后恢复可预约且保留审核记录。'},{name:'借用归还与逾期标记',acceptance:'借用中的设备可登记归还；超过约定归还日期的记录自动标记为逾期并在列表中突出显示。'}]}
  };
  function validateBrief(raw){
    const errors=[];if(!trim(raw.name))errors.push('请填写项目名称');if(!trim(raw.goal))errors.push('请填写项目目标 / 自然语言需求');
    if(!TEMPLATES.some(t=>t.id===raw.template))errors.push('请选择有效的流程模板');
    const rows=Array.isArray(raw.features)?raw.features:[];
    if(!rows.length||rows.length>MAX_FEATURES)errors.push('须有 1–'+MAX_FEATURES+' 条功能需求');
    const seen=new Set();rows.forEach((r,i)=>{if(!trim(r.name))errors.push('第 '+(i+1)+' 条功能缺少名称');if(!trim(r.acceptance))errors.push('第 '+(i+1)+' 条功能缺少可验收条件');const n=trim(r.name).toLowerCase();if(n&&seen.has(n))errors.push('第 '+(i+1)+' 条功能重复');seen.add(n);});
    return {valid:!errors.length,issues:errors};
  }
  function buildBrief(raw,createdAt=new Date().toISOString()){
    const check=validateBrief(raw);if(!check.valid)throw Error(check.issues.join('；'));
    const template=TEMPLATES.find(t=>t.id===raw.template);
    const reqs=raw.features.map((r,i)=>({requirement_id:'REQ-'+String(i+1).padStart(3,'0'),title:trim(r.name),acceptance_id:'AC-'+String(i+1).padStart(3,'0'),acceptance_criteria:trim(r.acceptance)}));
    const text=[trim(raw.name),trim(raw.goal),trim(raw.users),trim(raw.constraints),template.id,...reqs.map(r=>r.title+'|'+r.acceptance_criteria)].join('\n');
    let h=2166136261;for(let i=0;i<text.length;i++){h^=text.charCodeAt(i);h=Math.imul(h,16777619)>>>0;}
    return {brief_id:'BRIEF-'+h.toString(36).toUpperCase(),status:'DRAFT',created_at:createdAt,project_name:trim(raw.name),goal:trim(raw.goal),target_users:trim(raw.users),constraints:trim(raw.constraints),template_id:template.id,template_version:template.version,requirements:reqs,source:'user-structured-input'};
  }
  function buildPlan(brief){
    const template=TEMPLATES.find(t=>t.id===brief.template_id);if(!template)throw Error('未知工作流模板');
    const tasks=[],all=brief.requirements.map(r=>r.requirement_id);
    function add(id,title,role,deps,deliverable,refs,criteria,description){
      const index=tasks.length,row=Math.floor(index/3),col=index%3;
      tasks.push({task_id:id,title,role,dependencies:deps,priority:10,deliverable,requirement_ids:refs,acceptance_criteria:criteria,description,status:'PLANNED',model_profile:'default',x:35+(row%2?2-col:col)*223,y:48+row*174});
    }
    add('REQ-BASE','需求基线整理','requirement',[],'需求规格草案',all,'需求 ID、验收条件、范围完整',brief.goal);
    add('REVIEW-REQ','人工确认需求基线','reviewer',['REQ-BASE'],'批准或退回的记录',all,'由用户确认需求与验收编号','未确认不得进入正式执行。');
    add('ARC-01','架构与 Design Spec','architect',['REVIEW-REQ'],'设计规格',all,'设计覆盖全部需求并记录接口及约束',brief.constraints);
    add('PM-01','WBS / DAG 规划','decomposer',['ARC-01'],'WBS、DAG 与任务依赖',all,'每项需求关联开发和测试任务','根据已确认规格生成计划。');
    add('QA-PRE','执行前质量门禁','quality-gate',['PM-01'],'预检报告',all,'依赖无环；需求可追踪；测试和交付标准完整','P3 检查规划证据；通过后才进入执行。');
    brief.requirements.forEach((r,i)=>{
      const suffix=String(i+1).padStart(3,'0'), refs=[r.requirement_id];
      add('DEV-'+suffix,'开发 · '+r.title,'developer',['QA-PRE'],'源代码 / 实现产物',refs,r.acceptance_criteria,'实现：'+r.title);
      add('TEST-'+suffix,'验证 · '+r.title,'tester',['DEV-'+suffix],'测试报告与验收证据',refs,r.acceptance_id+'：'+r.acceptance_criteria,'记录通过/失败及可复现证据。');
      if(brief.template_id==='TPL-CAMPUS-REGISTRATION'&&i===0){
        tasks[tasks.length-1].test_suite='campus-registration';
      }
    });
    const tests=brief.requirements.map((_,i)=>'TEST-'+String(i+1).padStart(3,'0'));
    const extra=[];
    template.extra.forEach(([id,title,role,artifact])=>{add(id,title,role,tests,artifact,all,'记录专项验证的真实结果','模板专属检查');extra.push(id);});
    add('QA-FINAL','产物质量验收','quality-gate',tests.concat(extra),'门禁结论与追溯矩阵',all,'全部功能验收证据齐全；失败项记录返工建议','由 P3 评审测试报告。');
    add('RELEASE','人工验收与交付','reviewer',['QA-FINAL'],'交付清单及审批记录',all,'用户确认验收结果和交付项','人工审批，未通过不得交付。');
    add('OBS-01','观测数据与复盘','observer',['RELEASE'],'执行记录、失败原因与改进建议',all,'可定位到节点、尝试编号和证据引用','汇总各阶段真实记录。');
    return {graph_id:brief.brief_id+'-GRAPH',version:'1.0',name:brief.project_name,source:'结构化输入 · 规则规划草案',brief_id:brief.brief_id,template_id:brief.template_id,template_version:brief.template_version,tasks};
  }
  function validateTrace(brief,graph){
    const issues=[], tasks=Array.isArray(graph.tasks)?graph.tasks:[];
    const byId=new Map(tasks.map(t=>[t.task_id,t]));
    function ancestors(t){const seen=new Set(),pending=[...(t.dependencies||[])];while(pending.length){const id=pending.pop();if(seen.has(id))continue;seen.add(id);const item=byId.get(id);if(item)pending.push(...(item.dependencies||[]));}return seen;}
    for(const r of brief.requirements){
      const dev=tasks.filter(t=>t.role==='developer'&&Array.isArray(t.requirement_ids)&&t.requirement_ids.includes(r.requirement_id));
      const test=tasks.filter(t=>t.role==='tester'&&Array.isArray(t.requirement_ids)&&t.requirement_ids.includes(r.requirement_id)&&String(t.acceptance_criteria||'').includes(r.acceptance_id)&&dev.some(d=>ancestors(t).has(d.task_id)));
      if(!dev.length)issues.push(r.requirement_id+' 缺少开发节点');
      if(!test.length)issues.push(r.requirement_id+' 缺少关联验收编号且依赖开发任务的测试节点');
    }
    if(!tasks.some(t=>t.role==='quality-gate'))issues.push('至少保留一道质量门禁');
    return {valid:!issues.length,issues};
  }
  function asText(brief){return [brief.project_name,'项目目标：'+brief.goal,'流程模板：'+brief.template_id+'@'+brief.template_version,'面向用户：'+(brief.target_users||'待确认'),'约束：'+(brief.constraints||'待确认'),...brief.requirements.flatMap(r=>[r.requirement_id+' '+r.title,r.acceptance_id+' '+r.acceptance_criteria])].join('\n');}
  function structuredSpec(brief,graph){return {brief_id:brief.brief_id,baseline_status:'DRAFT',project_goal:brief.goal,target_users:brief.target_users,constraints:brief.constraints,template_id:brief.template_id,template_version:brief.template_version,requirements:copy(brief.requirements),planned_graph:copy(graph),source:'structured-user-input',stages:['需求基线','架构设计','WBS / DAG 规划','执行前质量门禁','开发与验证','产物验收','交付与复盘']};}
  const api={templates:TEMPLATES,maxFeatures:MAX_FEATURES,initial,examples,validateBrief,buildBrief,buildPlan,validateTrace,asText,structuredSpec};
  if(typeof module!=='undefined'&&module.exports)module.exports=api;
  global.TaskflowIntake=Object.freeze(api);
})(typeof window!=='undefined'?window:globalThis);
