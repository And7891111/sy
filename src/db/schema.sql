-- 用户需求表
CREATE TABLE IF NOT EXISTS requirement (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT,
  content TEXT,
  status TEXT DEFAULT 'PLANNED',
  created_at TEXT DEFAULT (datetime('now','localtime'))
);

-- DAG任务图表（P2分解Agent输出）—— 对齐契约 TaskGraph
CREATE TABLE IF NOT EXISTS dag_graph (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  req_id INTEGER NOT NULL,
  graph_uid TEXT,
  version TEXT,
  tasks_json TEXT DEFAULT '[]',
  created_at TEXT DEFAULT (datetime('now','localtime')),
  FOREIGN KEY (req_id) REFERENCES requirement(id)
);

-- 节点运行记录表（P1调度器、P4沙箱使用）—— 对齐契约 RunRecord / NodeRunRecord
CREATE TABLE IF NOT EXISTS node_run (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dag_id INTEGER NOT NULL,
  run_uid TEXT,
  graph_uid TEXT,
  graph_version TEXT,
  run_status TEXT,
  task_uid TEXT,
  attempt_no INTEGER DEFAULT 1,
  input_snapshot TEXT,
  outcome TEXT,
  result_json TEXT,
  error_json TEXT,
  started_at TEXT,
  finished_at TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime')),
  FOREIGN KEY (dag_id) REFERENCES dag_graph(id)
);

-- 评审记录表（P3）—— 字段由 P3 补充，表名/外键冻结
CREATE TABLE IF NOT EXISTS review_record (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL,
  reviewer TEXT,
  decision TEXT,
  comment TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime')),
  FOREIGN KEY (run_id) REFERENCES node_run(id)
);

-- 评分记录表（P3）—— 字段由 P3 补充，表名/外键冻结
CREATE TABLE IF NOT EXISTS score_record (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL,
  dimension TEXT,
  score REAL,
  comment TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime')),
  FOREIGN KEY (run_id) REFERENCES node_run(id)
);

-- 运行事件表（P1）—— 对齐契约 RuntimeEvent，事件持久化预留，实现待 P1
CREATE TABLE IF NOT EXISTS runtime_event (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL,
  run_uid TEXT,
  event_uid TEXT,
  sequence INTEGER,
  event_type TEXT,
  timestamp TEXT,
  task_uid TEXT,
  payload TEXT,
  created_at TEXT DEFAULT (datetime('now','localtime')),
  FOREIGN KEY (run_id) REFERENCES node_run(id)
);
