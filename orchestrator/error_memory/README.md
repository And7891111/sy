> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# error_memory 异常记忆模块

> 模块定位：捕获工作流各阶段异常、维护内存级执行快照、标准化错误输出。
>
> **不做磁盘持久化、不自动修改 Workflow 配置、不自动修复业务错误。**
>
> 生命周期：快照仅保存在服务内存，进程重启或销毁后全部丢失；长期规则由人工修改 Workflow JSON 配置后导入生效。

## 一、文件清单

| 文件                         | 说明                                                         |
| ---------------------------- | ------------------------------------------------------------ |
| `__init__.py`                | 包入口，统一导出核心类与全部业务异常，支持 `from orchestrator.error_memory import ...` |
| `exceptions.py`              | 全部业务自定义异常定义（E01~E07 及输入侧校验异常）           |
| `error_memory.py`            | 核心实现：`ExecutionSnapshot`、`SessionMemory`、`AttemptRecord`、`DecisionResult`、`WrappedError`、`ErrorMemoryHandler` |
| `list_rules.md`              | 异常判定、识别点、重试、上报人工的完整规则表，含与实现的错误码映射 |
| `memory_demo.md`             | 流转示例：临时快照 → 人工评审 → 更新 Workflow 配置           |
| `demo.py`                    | 联调演示脚本，包含 5 个场景：正常 + 告警 / E03 循环依赖 / E01 超时 / E05 高危漏洞 / 内部异常，`python -m orchestrator.error_memory.demo` 运行 |
| `tests/test_error_memory.py` | 单元测试，覆盖 handoff 的 7 条校验测试场景 + 结构体契约校验  |
| `README.md`                  | 本文件，模块接入说明                                         |

## 二、对外依赖

- 运行期：**仅 Python 标准库**（`dataclasses`、`typing`、`time`、`logging`），不依赖数据库、不依赖文件存储；
- 测试期：建议使用 `pytest`。

## 三、导入方式

```python
# 方式一：包级导入（推荐）
from orchestrator.error_memory import (
    ExecutionSnapshot,
    SessionMemory,
    WrappedError,
    ErrorMemoryHandler,
    global_session_memory,
    # 编排器上层构造数据使用
    AttemptRecord,
    DecisionResult,
    # 业务异常
    AgentTimeoutError,          # E01
    MissingDependencyError,     # E02
    CyclicDependencyError,      # E03
    AgentOutputFormatError,     # E04
    HighRiskSecurityError,      # E05
    WorkflowSchemaInvalidError, # E07 Schema 非法
    WorkflowReferenceError,     # E07 引用非法
    EmptySpecError,
    NoUsableFeatureError,
    PayloadTooLargeError,
)

# 方式二：按文件导入（等价）
from orchestrator.error_memory.error_memory import global_session_memory, ExecutionSnapshot, ErrorMemoryHandler
from orchestrator.error_memory.exceptions import AgentTimeoutError
```

> **导入前提**：仓库根目录需在 `sys.path` 中（例如在仓库根目录执行 `python -m workflow_engine`）。 
>
> 内部使用相对导入，因此**不能**直接 `python error_memory/error_memory.py` 单文件运行。

## 四、接口链路接入步骤（`POST /api/generate`）

1. 请求进来后，立刻创建 `ExecutionSnapshot`，存入原始 spec 与传入的 workflow 配置，交给全局对象 `global_session_memory`保存；

   > **snapshot_id 由上层接口层生成，本模块不会自动生成**。

2. 依次执行：SpecParser → PM Agent → Orchestrator；

3. 每一步成功后，回填半成品到快照：

   - spec 解析完成 → `snap.spec_parsed = parsed_spec`
   - 任务草稿生成完成 → `snap.tasks_partial = task_list`

4. 任务每次尝试结束，上层运行时向 `snap.attempts.append(AttemptRecord(...))` 写入尝试记录；

5. 普通告警（E06，代码风格类）**不要抛异常**，使用 `snap.warnings.append(...)` 追加告警字典；

6. 任意环节抛出本模块定义的异常，在最外层捕获，调用 `ErrorMemoryHandler.wrap_exception(e, snap)` 包装成标准错误 JSON 返回前端；

7. 成功走完所有流程，回填 `snap.result_full = final_result`，并把 `snap.warnings` 一并返回。

最小接入骨架：

```python
import uuid
from orchestrator.error_memory import ExecutionSnapshot, ErrorMemoryHandler, global_session_memory

def handle_generate(spec_raw: str, workflow_input: dict | None) -> tuple[dict, int]:
    # snapshot_id由上层接口层生成，示例使用uuid演示
    snap = ExecutionSnapshot(
        snapshot_id=str(uuid.uuid4()),
        spec_raw=spec_raw,
        workflow_input=workflow_input
    )
    global_session_memory.save_snapshot(snap)
    try:
        snap.spec_parsed = parse_spec(spec_raw)          # SpecParser
        snap.tasks_partial = build_tasks(snap.spec_parsed)  # PM Agent
        snap.result_full = orchestrate(snap.tasks_partial)  # Orchestrator
        return {"result": snap.result_full, "warnings": snap.warnings}, 200
    except Exception as exc:
        wrapped = ErrorMemoryHandler.wrap_exception(exc, snap)
        return wrapped.to_dict(), wrapped.http_status
```

## 五、标准返回结构

成功：原有 result 结构，附带 `warnings` 数组。

```
{
  "result": {},
  "warnings": []
}
```

失败：

```json
{
  "error": {
    "code": "CYCLIC_DEPENDENCY",
    "message": "发现循环依赖",
    "details": {
      "cycle_task_ids": ["t1", "t2"],
      "has_partial_spec": true,
      "has_partial_tasks": true
    }
  }
}
```

## 六、各模块抛异常约定

| 编号 | 模块              | 触发场景                               | 抛出异常                                           | `error.code`                  | HTTP         |
| ---- | ----------------- | -------------------------------------- | -------------------------------------------------- | ----------------------------- | ------------ |
| E01  | PM Agent / 调用方 | Agent 调用超时、网络抖动（重试耗尽后） | `AgentTimeoutError`                                | `AGENT_TIMEOUT`               | 422          |
| E02  | Orchestrator      | 找不到前置任务产物                     | `MissingDependencyError`                           | `MISSING_DEPENDENCY`          | 422          |
| E03  | Orchestrator      | 检测到循环依赖                         | `CyclicDependencyError(..., cycle_task_ids=[...])` | `CYCLIC_DEPENDENCY`           | 409          |
| E04  | PM Agent          | 返回 JSON 解析失败（重试 1 次后）      | `AgentOutputFormatError`                           | `AGENT_OUTPUT_FORMAT_INVALID` | 422          |
| E05  | 审查环节          | 检出高危安全漏洞                       | `HighRiskSecurityError`                            | `HIGH_RISK_SECURITY_ISSUE`    | 422          |
| E06  | 编排器 / 审查     | 代码风格、命名不规范                   | 不抛异常，写 `snap.warnings`                       | —                             | 保持成功状态 |
| E07  | Workflow 校验     | Schema 字段错误                        | `WorkflowSchemaInvalidError`                       | `WORKFLOW_SCHEMA_INVALID`     | 400          |
| E07  | Workflow 校验     | 阶段 / 角色 / 模板 / 产物引用无效      | `WorkflowReferenceError`                           | `WORKFLOW_REF_ERROR`          | 422          |
| —    | SpecParser        | 输入 spec 为空                         | `EmptySpecError`                                   | `EMPTY_SPEC`                  | 400          |
| —    | SpecParser        | 无法识别可用功能                       | `NoUsableFeatureError`                             | `NO_USABLE_FEATURE`           | 422          |
| —    | 入口校验          | 输入文本超过 128 KB                    | `PayloadTooLargeError`                             | `PAYLOAD_TOO_LARGE`           | 413          |
| —    | 任意              | 非业务异常（未知异常）                 | 无需抛出，`wrap_exception` 兜底                    | `INTERNAL_ERROR`              | 500          |

> 重要：重试逻辑、尝试编号计数、L01/L02 策略判定**不在本模块实现**，由上层编排器完成；重试耗尽仍然失败，再抛出异常交给 error_memory 捕获。
>
>  `AttemptRecord` 仅为数据载体，由上层 P4 运行时组装并 append 写入快照。

## 七、快照字段说明 `ExecutionSnapshot`

| 字段             | 类型                  | 说明                                                   |
| ---------------- | --------------------- | ------------------------------------------------------ |
| `snapshot_id`    | `str`                 | **必填**，上层接口层生成快照唯一标识，用于前端拉取现场 |
| `trace_id`       | `Optional[str]`       | 请求链路透传 ID，可选                                  |
| `spec_raw`       | `str`                 | 用户原始输入文本                                       |
| `workflow_input` | `Optional[Dict]`      | 用户传入的自定义 workflow，`None` 表示使用默认         |
| `spec_parsed`    | `Optional[Dict]`      | 解析后的 spec 半成品（报错时也保留）                   |
| `tasks_partial`  | `Optional[List]`      | 已经生成的部分任务                                     |
| `result_full`    | `Optional[Dict]`      | 最终完整结果（仅成功时存在）                           |
| `warnings`       | `List[Dict]`          | 非阻断型告警（E06），元素允许嵌套 `location` 等字段    |
| `attempts`       | `List[AttemptRecord]` | 多次任务尝试记录，由上层运行时 append 写入             |
| `timestamp`      | `float`               | 快照创建时间戳                                         |

## 八、告警（E06）追加示例

给编排器 / 审查模块同学直接复制：

```python
snap.warnings.append({
    "level": "warning",
    "code": "STYLE_HINT",
    "message": "函数命名不符合 snake_case 规范",
    "location": {"task_id": "T03", "file": "utils.py", "line": 42},
})
```

`level`、`code`、`message` 为约定键，`location` 等附加字段按需扩展；告警只进 `warnings`，不影响 HTTP 成功状态，不阻断后续任务。

## 九、限制与边界

1. ❌ 模块不会自动写入文件、数据库，快照只在内存；
2. ❌ 模块不会自动生成或修改 Workflow 规则；想要长期拦截同类问题，需人工编辑 Workflow JSON 并重新导入；
3. ❌ 模块不会自动修复任何业务错误，只做捕获、记录、标准化输出；
4. ❌ 内部未知异常（非业务异常）对外屏蔽堆栈，仅返回 `INTERNAL_ERROR` 与安全提示；堆栈需由接入方配置 `logging` 输出到服务端日志，本模块不内置日志处理器；
5. ✅ 前端本地持久化（输入缓存、刷新不丢输入）依靠浏览器 `localStorage`，与本服务端模块无关；
6. ⚠️ `global_session_memory` 为单槽位（只保留最近一次执行快照）。多请求并发时以最后保存者为准，**仅适合课程项目演示**；如需按请求隔离，应在接入层自行实例化多个 `SessionMemory`。
7. ⚠️ `INTERNAL_ERROR` 契约定义的 `incident_id` 字段**暂未实现，后续迭代补充**。

## 十、测试指引

运行演示脚本

```
python -m orchestrator.error_memory.demo
```

单元测试（仓库根目录执行）

```
python -m pytest orchestrator/error_memory/tests -q
```

覆盖场景：

| 测试场景         | 触发与处理过程                   | 预期结果                                            |
| ---------------- | -------------------------------- | --------------------------------------------------- |
| 普通告警 E06     | T02 代码命名不规范，不阻断       | 入 `warnings`，流程继续，前端展示告警列表           |
| 自动恢复 E01     | 派发 T02 首次超时，命中 L01 重试 | 每轮失败现场由调用方记录；耗尽重试额度抛出异常      |
| 循环依赖 E03     | T02 依赖 T04、T04 依赖 T02       | 409，`details.cycle_task_ids` 非空，保留半成品快照  |
| 输出格式非法 E04 | Agent 返回残缺 JSON              | `AGENT_OUTPUT_FORMAT_INVALID`，快照保留已完成 spec  |
| 配置非法 E07     | Workflow 配置字段 / 引用错误     | 400 / 422，details 标记错误位置，模块不自动修正配置 |
| 中途崩溃         | 解析成功，任务生成中途抛出异常   | 快照保留 `spec_parsed` / `tasks_partial` 半成品     |
| 内部异常         | 触发普通 RuntimeError            | 对外仅通用提示，堆栈仅输出服务端日志                |

快速验证示例：

```python
from orchestrator.error_memory import ExecutionSnapshot, ErrorMemoryHandler, CyclicDependencyError, global_session_memory
snap = ExecutionSnapshot(snapshot_id="snap‑demo‑001", spec_raw="测试 spec", workflow_input=None)
snap.spec_parsed = {"product_name": "课程任务管理"}
snap.tasks_partial = [{"id": "T01"}]
global_session_memory.save_snapshot(snap)
wrapped = ErrorMemoryHandler.wrap_exception(
    CyclicDependencyError("发现循环依赖", ["T02", "T04"]), snap
)
assert wrapped.http_status == 409
assert wrapped.to_dict()["error"]["details"]["has_partial_tasks"] is True
```

## 十一、交付检查清单

-  `exceptions.py` 每个业务异常绑定 `code` 与 `http_status`
-  `ExecutionSnapshot` 完整保存各阶段半成品，`snapshot_id` 必填
-  `AttemptRecord` / `DecisionResult` 结构体完整，对齐契约
-  `SessionMemory` 纯内存存储，无文件 IO、数据库操作
-  `ErrorMemoryHandler` 输出结构完全对齐 API 契约
-  内部异常对外屏蔽堆栈，堆栈交由 logging 输出
-  `__init__.py` 包导出完整，支持包级导入
-  单元测试全部可运行通过
-  demo.py 可直接运行演示完整链路

> 契约参考文档：`docs/error_memory_contract.md v1.0`
