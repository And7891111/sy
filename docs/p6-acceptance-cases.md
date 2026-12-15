# P6 独立验收用例

版本：P6 skeleton v0.1.0  
适用对象：`agentcode-multiagent` 本地/线上演示版本  
验收基线：`R-A3-DEMO`、`docs/p6-evidence-templates.md`、示例项目 `SE-TeamPrjoect-main (1)` 的四类答辩场景

## 0. 验收前准备

```powershell
python -m p6 verify
scripts\start-demo.bat
```

默认地址：`http://127.0.0.1:3000/`

如设置 token：

```powershell
$env:P6_API_TOKEN="p6-demo-token"
python -m p6 serve --port 3000 --open
```

接口访问需要：

```text
Authorization: Bearer p6-demo-token
```

## 1. 用例总表

| 编号 | 场景 | 状态 | 证据类型 |
| --- | --- | --- | --- |
| P6-TC-01 | 一键启动与健康检查 | 可自动化 | API 输出、截图 |
| P6-TC-02 | 真实运行数据摄入 | 可自动化 | run_id、数据库行数、报告路径 |
| P6-TC-03 | 通用性：换规格结果不同 | 待 P2 提供双规格 | 两份 WBS/图/产物对比 |
| P6-TC-04 | 可定制性：新增评审节点与错误依赖 | 部分可演示 | 校验失败、锁版、旧运行回查 |
| P6-TC-05 | 可观测与复盘：失败→重试→证据 | 待 P3/P4 真实失败场景 | 两次尝试、首次失败、最终门禁 |
| P6-TC-06 | 人工控制：暂停/继续/审批/检查点 | 内核可演示，UI 待接 | 操作人、事件、截图 |
| P6-TC-07 | 历史与证据检索 | 可自动化 | run_id、evidence 搜索结果 |
| P6-TC-08 | 重启后历史仍在 | 可自动化 | 重启前后同一 run_id 查询结果 |
| P6-TC-09 | 发布包可复现 | 可自动化 | zip、README-DEMO、启动截图 |
| P6-TC-10 | 示例项目对照：HAMA/Twin-Graph | 当前缺口 | 差距清单与补齐证明 |

## 2. P6-TC-01 一键启动与健康检查

### 步骤

```powershell
scripts\start-demo.bat
```

浏览器打开 `http://127.0.0.1:3000/`，再访问：

```text
GET /api/health
```

### 通过标准

- 页面能打开，不是 404；
- `/api/health` 返回 `ok: true`；
- 返回中包含 `db`、`counts`、`version`；
- 服务只监听 `127.0.0.1`。

### 证据

- 浏览器首页截图：`screenshots/P6-TC-01-home.png`
- health 响应截图或 JSON：`evidence/P6-TC-01-health.json`

## 3. P6-TC-02 真实运行数据摄入

### 步骤

```powershell
python -m p6 verify --db data/p6-verify.sqlite3
```

或直接调用 API：

```text
POST /api/runs/ingest
```

### 通过标准

返回中至少包含：

```text
run_id = R-A3-DEMO
counts.runs >= 1
counts.nodes >= 5
counts.events >= 10
counts.artifacts >= 5
counts.snapshots >= 1
report_path 非空
```

### 证据

- `evidence/P6-TC-02-verify.json`
- `artifacts/reports/p1-assignment3-summary.md`

## 4. P6-TC-03 通用性：换规格结果不同

### 前置

P2 需提供两份规格：

```text
chat 即时通讯规格
content-community 内容社区规格
```

### 步骤

1. 用第一份规格生成 WBS 与任务图；
2. 用第二份规格生成 WBS 与任务图；
3. 对比任务数量、依赖边、产物。

### 通过标准

- 两份规格生成不同 WBS；
- 任务编号、依赖边、产物引用不同；
- 每个任务都能回查需求来源。

### 证据

- `evidence/P6-TC-03-spec-a.json`
- `evidence/P6-TC-03-spec-b.json`
- `screenshots/P6-TC-03-compare.png`

### 当前状态

当前 P6 API 只有 `R-A3-DEMO` 单运行基线；此用例需 P2 完成后执行。

## 5. P6-TC-04 可定制性：新增评审节点与错误依赖

### 步骤

1. 在锁定前新增评审节点；
2. 构造一条错误依赖；
3. 调用试运行/校验；
4. 修复后锁版；
5. 打开旧运行，确认仍是旧图。

### 通过标准

- 错误依赖被阻止，错误码含 `TASK_GRAPH_INVALID`；
- 修复后可试运行并锁版；
- 旧运行 `open_graph` 仍返回原始依赖；
- 新版本与旧版本 digest 不同。

### API 辅助

```text
GET /api/task-graph?run_id=R-A3-DEMO
GET /api/mermaid-source?run_id=R-A3-DEMO
```

### 证据

- 错误依赖截图：`screenshots/P6-TC-04-invalid-dependency.png`
- 新旧图 Mermaid：`evidence/P6-TC-04-graph-before.mmd`、`graph-after.mmd`

## 6. P6-TC-05 可观测与复盘：失败→重试→证据

### 步骤

1. 构造一次真实验证失败；
2. 查看首次失败事件；
3. 重试；
4. 查看第二次尝试编号；
5. 查看最终门禁结论；
6. 用证据搜索跳回。

### 通过标准

- 首次失败有错误快照；
- 重试生成新的 `attempt_no`；
- 最终门禁结论不是“无条件 APPROVE”；
- 可按 run_id 查到两次尝试和最终结论。

### API 辅助

```text
GET /api/events?run_id=R-A3-DEMO
GET /api/error-snapshot?run_id=R-A3-DEMO
GET /api/evidence/search?q=R-A3-DEMO
```

### 当前状态

P6 骨架已能查询事件和证据，但真实失败场景需 P3/P4 提供。

## 7. P6-TC-06 人工控制：暂停/继续/审批/检查点

### 步骤

1. 启动运行；
2. 暂停；
3. 确认暂停期间派发任务数为 0；
4. 继续；
5. 人工审批；
6. 创建/恢复检查点；
7. 查看事件中的操作人和结果。

### 通过标准

- 暂停期间 `paused_dispatch_count = 0`；
- 继续后调度恢复；
- 审批事件带 `operator` 与 `operation_result`；
- 检查点恢复可追溯。

### 证据

- `evidence/P6-TC-06-control-events.json`
- `screenshots/P6-TC-06-pause.png`
- `screenshots/P6-TC-06-approval.png`

## 8. P6-TC-07 历史与证据检索

### 步骤

```text
GET /api/runs
GET /api/runs/R-A3-DEMO
GET /api/evidence/search?q=R-A3-DEMO
```

### 通过标准

- `/api/runs` 返回 `R-A3-DEMO`；
- 运行详情包含 nodes、events、artifacts、evidence、summary；
- 证据搜索至少返回报告证据。

### 证据

- `evidence/P6-TC-07-runs.json`
- `evidence/P6-TC-07-run-detail.json`
- `evidence/P6-TC-07-search.json`

## 9. P6-TC-08 重启后历史仍在

### 步骤

1. 启动服务并摄入 demo；
2. 记录 `/api/runs` 结果；
3. 停止服务；
4. 再次启动；
5. 再次查询 `/api/runs`。

### 通过标准

- 两次都能查到 `R-A3-DEMO`；
- `data/p6.sqlite3` 存在；
- 事件数量不减少。

### 证据

- `evidence/P6-TC-08-before-restart.json`
- `evidence/P6-TC-08-after-restart.json`

## 10. P6-TC-09 发布包可复现

### 步骤

```powershell
python -m p6 package
```

解压生成的 `release/agentcode-multiagent-P6-v0.1.0.zip`，运行其中的 `scripts/start-demo.bat`。

### 通过标准

- zip 包含 `README-DEMO.txt`；
- zip 包含 `p6/`、`orchestrator/`、`frontend/`、`scripts/`；
- 解压后可一键启动。

### 证据

- `evidence/P6-TC-09-release-path.txt`
- `screenshots/P6-TC-09-unpacked-start.png`

## 11. P6-TC-10 示例项目对照

### 对照对象

```text
C:\Users\ccnan\Desktop\SE-TeamPrjoect-main (1)\SE-TeamPrjoect-main
```

### 重点差距

- 当前无 HAMA 七阶段与人工门；
- 当前无 Twin-Graph、画布编辑、Change Impact；
- 当前无 React/xyflow 工作台；
- 当前无 FTS5 审计检索；
- 当前无 `verify:gates` 风格的端到端门禁。

### 通过标准

P6 不负责亲自实现全部差距，但必须：

- 保留一份可展示的差距清单；
- 明确哪些由 P1–P5 补齐；
- 每项补齐后更新验收状态与证据。
