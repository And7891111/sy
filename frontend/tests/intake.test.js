const test=require('node:test');
const assert=require('node:assert/strict');
const intake=require('../js/intake');
const studio=require('../js/studio');
const flow=require('../js/flow');
test('输入缺少可验证验收条件时拒绝生成',()=>{
  const d=intake.initial(); d.name='测试应用';d.goal='完成验证';d.features[0].name='查询记录';
  assert.equal(intake.validateBrief(d).valid,false);
  assert.throws(()=>intake.buildBrief(d),/验收条件/);
});
test('两个项目类型产生不同模板专项节点',()=>{
  const a=intake.buildBrief(intake.examples.chat),b=intake.buildBrief(intake.examples.community);
  const pa=intake.buildPlan(a),pb=intake.buildPlan(b);
  assert.ok(pa.tasks.some(t=>t.task_id==='CHAT-CHECK'));
  assert.ok(pb.tasks.some(t=>t.task_id==='CONTENT-CHECK'));
  assert.ok(!pa.tasks.some(t=>t.task_id==='CONTENT-CHECK'));
  for(const p of [pa,pb])assert.equal(studio.validate(p).valid,true);
});
test('全部需求有开发、测试和验收编号',()=>{
  const brief=intake.buildBrief(intake.examples.chat),p=intake.buildPlan(brief);
  assert.equal(intake.validateTrace(brief,p).valid,true);
  for(const r of brief.requirements){
    assert.ok(r.acceptance_id);
    assert.ok(p.tasks.some(t=>t.role==='tester'&&t.requirement_ids.includes(r.requirement_id)&&t.acceptance_criteria.includes(r.acceptance_id)));
  }
  const normalized=studio.normalize(p);
  assert.equal(intake.validateTrace(brief,normalized).valid,true);
  normalized.tasks=normalized.tasks.filter(t=>t.task_id!=='TEST-001');
  assert.equal(intake.validateTrace(brief,normalized).valid,false);
});
test('规格冻结前后保留需求基线且不伪造真实执行',()=>{
  flow.reset();
  const b=intake.buildBrief(intake.examples.chat),p=intake.buildPlan(b);
  flow.createTask(b.project_name,b.template_id);
  const spec=flow.submitIdea(intake.asText(b),intake.structuredSpec(b,p));
  assert.equal(spec.requirement_baseline.baseline_status,'DRAFT');
  assert.equal(flow.getCurrentTask().specConfirmed,false);
  assert.throws(()=>flow.startRun(),/确认规格/);
  const confirmed=flow.confirmSpec();
  assert.equal(confirmed.requirement_baseline.baseline_status,'CONFIRMED');
  assert.equal(confirmed.requirement_baseline.requirements.length,3);
  assert.equal(confirmed.requirement_baseline.planned_graph.graph_id,p.graph_id);
  let selected=null;
  global.TaskflowStudio={openProjectReview:(task)=>{selected=task;}};
  try {
    assert.equal(flow.startRun().status,'REVIEW_READY');
    assert.equal(selected.spec.requirement_baseline.baseline_status,'CONFIRMED');
    assert.throws(()=>flow.startDemoRun(),/真实模型评审/);
  } finally { delete global.TaskflowStudio; }
  assert.equal(flow.getHistory().length,0);
  flow.reset();
});
