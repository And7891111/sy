# P6 答辩演示脚本框架

目标：用一条主线展示“真实数据 → 编排 → 执行 → 人工控制 → 证据回查”。  
当前版本：P6 skeleton v0.1.0。  
演示数据时请明确说明：`R-A3-DEMO` 来自 P1 真实 demo 摘要，前端 real 模式仍需 P5 联调。

## 0. 角色分工（待填）

| 角色 | 姓名 | 负责内容 |
| --- | --- | --- |
| 主讲 | 待填 | 讲背景、价值、结论 |
| 操作员 | 待填 | 执行命令、操作页面 |
| 证据官 | 待填 | 截图、记录 run_id、切证据页 |
| 备用 | 待填 | 处理浏览器/网络异常 |

## 1. 开场（30 秒）

主讲：

> 我们这个项目把已确认规格转成任务图，经过质量门禁和执行控制，并把每次运行的事件、产物和人工决定记录下来。今天重点演示四件事：能否按规格生成任务、能否控制执行、失败后能否复盘、历史证据能否回查。

证据官准备：打开 `docs/p6-acceptance-cases.md`。

## 2. 场景一：一键启动（1 分钟）

操作员：

```powershell
scripts\start-demo.bat
```

浏览器打开：

```text
http://127.0.0.1:3000/
```

主讲：

> 这是 P6 的一键启动入口，一个命令同时启动 API 和前端，不依赖 npm 依赖安装。

证据官：截图 `screenshots/P6-TC-01-home.png`。

## 3. 场景二：真实数据摄入（1 分钟）

操作员：

```powershell
python -m p6 verify --db data/p6-verify.sqlite3
```

展示输出中的：

```text
run_id = R-A3-DEMO
runs / nodes / events / artifacts / snapshots
report_path
```

主讲：

> 数据不是前端手写 mock。P6 通过摄入 P1 demo 的真实摘要，把运行、节点、事件、产物和版本快照写入 SQLite。

证据官：保存 `evidence/P6-TC-02-verify.json`。

## 4. 场景三：运行列表与详情（1.5 分钟）

访问：

```text
GET /api/runs
GET /api/runs/R-A3-DEMO
```

主讲：

> 运行详情把 run、node、event、artifact、evidence 和 summary 绑定在同一个运行编号下。这是后续审计和回查的基础。

证据官：截图运行详情页面或保存 JSON。

## 5. 场景四：任务图与 Mermaid（1 分钟）

访问：

```text
GET /api/task-graph?run_id=R-A3-DEMO
GET /api/mermaid-source?run_id=R-A3-DEMO
```

主讲：

> 任务图来自 P1 的 TaskGraph，不是前端重新拼边。Mermaid 源码也是同一份图导出。

证据官：保存 `evidence/P6-TC-04-graph.mmd`。

## 6. 场景五：人工控制（1.5 分钟）

展示摘要中的：

```text
paused_dispatch_count = 0
control_events = ["RUN_PAUSED", "RUN_RESUMED", ...]
```

访问事件：

```text
GET /api/events?run_id=R-A3-DEMO
```

主讲：

> 暂停期间没有新节点派发，继续后调度恢复。人工操作的事件里带操作人和操作结果，能够回答“谁在什么时候做了什么”。

证据官：截图 `screenshots/P6-TC-06-control-events.png`。

## 7. 场景六：质量门禁与证据回查（1.5 分钟）

访问：

```text
GET /api/quality-result?run_id=R-A3-DEMO
GET /api/quality-trace-matrix?run_id=R-A3-DEMO
GET /api/evidence/search?q=R-A3-DEMO
```

主讲：

> 质量结论、产物引用和证据搜索都挂到同一运行编号。答辩时如果老师追问“证据在哪”，可以直接从搜索结果跳回运行。

证据官：保存 `evidence/P6-TC-07-search.json`。

## 8. 场景七：重启后历史仍在（1 分钟）

操作：

1. 停止服务；
2. 再次执行 `scripts\start-demo.bat`；
3. 再次访问 `/api/runs`。

主讲：

> P6 用 SQLite 保存运行记录，所以服务重启后仍能查到同一次运行。

证据官：保存重启前后两份 runs JSON。

## 9. 场景八：发布包（1 分钟）

操作员：

```powershell
python -m p6 package
```

展示：

```text
release/agentcode-multiagent-P6-v0.1.0.zip
README-DEMO.txt
scripts/start-demo.bat
```

主讲：

> 发布包里带演示说明和一键启动脚本，换机器也能复现主要流程。

## 10. 收尾（30 秒）

主讲：

> 当前已经完成 P6 的底座：一键启动、API、持久化、发布包、验收用例、证据模板和演示脚本。下一步是在 P1–P5 提供完整 HAMA/Twin-Graph 能力后，按同样证据口径完成四个答辩场景的独立验收。

## 11. 备选话术

### 如果前端仍在 mock

> 前端页面已经具备展示结构，当前默认 mock；P6 已经提供 real 数据源，P5 只需把 adapter 切到 real 并接入接口即可。

### 如果被问 HAMA/Twin-Graph

> 这是对标示例项目后的主要差距。P6 已经把差距固化进验收用例，后续由需求工程和工作流模块补齐，P6 负责复验。

### 如果被问真实 AI 调用

> 当前 demo 使用确定性摘要，避免答辩现场依赖外部 API。真实模型调用证据需要配置密钥后单独跑一次并保存输出对比。
