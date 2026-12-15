# AI 团队编码编排平台

在 Windows 上双击 `Start_Taskflow.bat` 启动，或在项目根目录运行
`python -m p6 serve --port 3000 --open`。首页直接进入项目工作台。
项目入口、Agent 讨论、需求基线、技术设计和任务编排分页面操作。
从侧栏切换项目，可恢复讨论与已保存的编排草稿。需求基线、设计规格和任务编排在各自页面导出。
运行演示见 [验收与复盘](docs/review-demo.md)，与参考项目的实现范围见 [课程交付对照](docs/submission-scope.md)。

- **体验完整流程**：在「项目入口」选择「预算账本」，用本地规则完成五角色讨论。
  在「需求基线」确认需求，在「技术设计」确认 Design Spec，
  交给 PM 编排，校验并冻结任务图后启动执行。选择「REVIEW 混合缺陷与逐条核销」，可体验
  API、前端、交付文档三项缺陷独立修补、复验和人工核销。步骤见 [验收与复盘](docs/review-demo.md)。
- **复览交付**：交付中心列出有源码的运行，可查看文件和每次验收，完成审批后下载项目 ZIP。
  `examples/verified/ledger.zip` 是一份已验收的预算账本，解压后运行 `Start_Ledger.bat`。
- **已有需求文档**：高级入口可用 AI 提取功能与逐条验收条件。编辑确认后生成 Design Spec，
  与一句想法发起的讨论共用编排器。在线功能从项目根目录的 `.env` 读取配置，
  可从 `.env.example` 复制创建。本地预算账本演示无需模型密钥。

本项目是软件工程课程综合项目原型：输入已确认的设计规格，经过任务分解、质量门禁、任务编排、Agent 沙箱执行和可视化，形成可追踪的软件开发任务闭环。

## 核心流程

```text
Design Spec
→ P2 任务分解
→ P3 质量门禁
→ P1 DAG 编排
→ P4 单任务执行
→ P3 产物复核
→ 状态更新与重新调度
→ P5 可视化与报告
```

## 当前状态

| 模块 | 状态 |
| --- | --- |
| P1 编排内核 | 已完成：架构 Agent、Design Spec 交接、版本锁定、执行控制、条件编排、事件与运行记录、Mermaid |
| P2 分解 Agent | 已完成 |
| P3 质量门禁 | 已完成规则版；多 Agent 评审面板待扩展 |
| P4 沙箱执行 | 已完成：共用 AI 调用、开发 Agent（讨论评估 + 代码/补丁）、隔离工作区与依赖注入、验证执行器、尝试台账与检查点；已用真实模型跑通 |
| P5 前端与报告 | 已合并：七页控制台、SVG DAG、Mermaid、运行报告；默认 mock 数据 |
| P6 集成骨架 | Express/SQLite/CI 底座已完成；真实业务 API 联调待完成 |

## 快速运行

Python 主链路：

```powershell
D:\Anaconda\python.exe -m pytest -q
D:\Anaconda\python.exe -m orchestrator.p4_assignment3_demo
D:\Anaconda\python.exe -m orchestrator.assignment3_demo
D:\Anaconda\python.exe -m orchestrator.demo
```

`p4_assignment3_demo` 覆盖作业3 P4 的完整链路：五角色 + PM 共用调用 →
开发 Agent 讨论评估 → 隔离工作区（注入上游依赖产物）→ 验证执行器出报告 →
首次验证失败被 P3 退回 → 重试成功后两次尝试分别可查。
摘要写入 `artifacts/reports/p4-assignment3-summary.md`，
原始数据在 `artifacts/runs/R-P4-A3/`。配置 `LLM_API_KEY`（或写进 `.env`）
后同一命令切真实模型；2026-11-29 已用 `deepseek-chat` 跑通全链路
（T-01 首次失败 → 退回 → 重试通过，T-02/T-03 一次通过）。

demo 会生成代码、文档、测试和报告：

```text
artifacts/code/
artifacts/docs/
artifacts/tests/
artifacts/reports/report.md
artifacts/reports/flowchart.md
```

独立查看旧版静态前端时，可通过 Python 静态服务器访问 `index.html` 的 V7 模板区。
完整编排、执行和交付请使用上面的 P6 服务。

```powershell
cd frontend
D:\Anaconda\python.exe -m http.server 3000
```

访问 `http://127.0.0.1:3000`。

Node 骨架：

```powershell
npm install
npm test
npm start
```

## P6 集成骨架

新增的 P6 骨架不依赖 npm，使用 Python 标准库提供 API 与静态前端托管：

```powershell
# 初始化/自检
python -m p6 verify

# 一键启动 API + 前端
scripts\start-demo.bat

# 或手动启动
python -m p6 serve --port 3000 --open
```

发布包：

```powershell
python -m p6 package
```

常用接口：

```text
GET  /api/health
GET  /api/runs
GET  /api/runs/R-A3-DEMO
GET  /api/events?run_id=R-A3-DEMO
GET  /api/task-graph?run_id=R-A3-DEMO
GET  /api/mermaid-source?run_id=R-A3-DEMO
GET  /api/evidence/search?q=R-A3-DEMO
POST /api/runs/ingest
```

P6 验收用例见 `docs/p6-acceptance-cases.md`，证据模板见 `docs/p6-evidence-templates.md`，演示脚本框架见 `docs/p6-demo-script.md`。

## 目录

- `orchestrator/core/`：P1 编排内核
- `orchestrator/architecture/`：P1 架构 Agent 与 Design Spec 生命周期
- `orchestrator/decomposer/`：P2 任务分解
- `orchestrator/quality/`：P3 质量门禁
- `orchestrator/sandbox/`：P4 沙箱执行（`ai_client` / `dev_agent` / `workspace` / `verifier` / `attempts` / `dev_handler`）
- `frontend/`、`orchestrator/report/`：P5 前端与报告
- `app.js`、`src/`：P6 骨架
- `docs/`、`wbs/`、`engineering-log/`：设计与过程材料

## 已知限制

- P6 已提供 API 骨架与 SQLite 持久化；前端 `adapter.js` 仍默认 mock，`real` 模式需要 P5 配合切换和联调。
- P1 内核对象默认仍在内存；P6 目前通过 demo 摄入把真实运行摘要写入 SQLite，生产级事件桥接仍需后续接入。
- P3 当前为规则评分；多 Agent 交叉评审需要按 P1 已冻结的评审事件和会话契约扩展。
- P4 无密钥时为 mock 生成（确定性产物）；"真实 AI 调用"需配置 `LLM_API_KEY` 后重跑同一命令。

P1 作业3的接口、验收矩阵和演示说明见 `docs/p1-assignment3.md`；
P4 作业3的交付、验收映射与边界见 `docs/p4-assignment3.md`。
