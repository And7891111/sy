const test = require('node:test');
const assert = require('node:assert/strict');
const {seed,validate,normalize}=require('../js/studio.js');
test('标准软件工程模板包含八个节点且可调度',()=>{
  const g=seed(), result=validate(g);
  assert.equal(g.tasks.length,8);assert.equal(result.valid,true);
  assert.equal(result.order[0],'REQ-01');assert.equal(result.order.at(-1),'OBS-01');
});
test('并行节点被归入相同调度波次',()=>{
  const g=seed();g.tasks[2].dependencies=['REQ-01'];
  const result=validate(g);assert.equal(result.valid,true);
  assert.ok(result.waves[1].includes('ARC-01'));assert.ok(result.waves[1].includes('PM-01'));
});
test('循环依赖、未知依赖与空交付物被阻断',()=>{
  for(const invalid of ['cycle','missing','deliverable']){
    const g=seed();
    if(invalid==='cycle')g.tasks[0].dependencies.push('OBS-01');
    if(invalid==='missing')g.tasks[0].dependencies.push('NO-SUCH-ID');
    if(invalid==='deliverable')g.tasks[0].deliverable='';
    assert.equal(validate(g).valid,false);
  }
});
test('导入 TaskGraph 保留依赖和产物字段',()=>{
  const g=normalize(seed(),'import');
  assert.equal(g.source,'import');assert.equal(g.tasks[1].dependencies[0],'REQ-01');assert.equal(g.tasks[1].deliverable,'Design Spec');
  assert.throws(()=>normalize({tasks:[{task_id:'x'},{task_id:'x'}]}),/ID/);
});
