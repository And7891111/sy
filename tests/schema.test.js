const test = require('node:test');
const assert = require('node:assert/strict');
const db = require('../src/db/init');

const expectedTables = [
  'requirement',
  'dag_graph',
  'node_run',
  'review_record',
  'score_record',
  'runtime_event',
];

test('占位表全部初始化', () => {
  const rows = db.prepare("SELECT name FROM sqlite_master WHERE type='table'").all();
  const names = rows.map((r) => r.name);
  for (const table of expectedTables) {
    assert.ok(names.includes(table), `缺少表: ${table}`);
  }
});

test('外键约束已开启', () => {
  const result = db.pragma('foreign_keys', { simple: true });
  assert.equal(result, 1);
});

test('dag_graph 含契约 TaskGraph 字段', () => {
  const cols = db.prepare('PRAGMA table_info(dag_graph)').all().map((c) => c.name);
  for (const col of ['graph_uid', 'version', 'tasks_json']) {
    assert.ok(cols.includes(col), `dag_graph 缺少字段: ${col}`);
  }
});

test('node_run 含契约 RunRecord/NodeRunRecord 字段', () => {
  const cols = db.prepare('PRAGMA table_info(node_run)').all().map((c) => c.name);
  for (const col of ['run_uid', 'task_uid', 'attempt_no', 'outcome', 'result_json', 'error_json']) {
    assert.ok(cols.includes(col), `node_run 缺少字段: ${col}`);
  }
});

test('runtime_event 含契约 RuntimeEvent 字段', () => {
  const cols = db.prepare('PRAGMA table_info(runtime_event)').all().map((c) => c.name);
  for (const col of ['run_uid', 'event_uid', 'sequence', 'event_type', 'timestamp', 'task_uid', 'payload']) {
    assert.ok(cols.includes(col), `runtime_event 缺少字段: ${col}`);
  }
});
