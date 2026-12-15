> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# 记忆更新示例：临时异常记录 → 人工确认 → Workflow 配置

> 场景：课程任务管理规格（任务编号 T01–T04）在任务分解环节多次出现「Agent 输出残缺 JSON」，
> 人工确认根因后，把约束固化进 Workflow JSON 的 `pre_checks`。
>
> 关键前提：本模块**不做自动持久化记忆**，可复用的长期约束一律通过人工修改 Workflow JSON 配置实现。

## 1、发生异常（E04：输出格式非法）

本次执行中，PM Agent 生成 T02（任务状态切换）草稿时返回的 JSON 缺少 `acceptance_criteria` 字段，解析失败；
按 L01 允许重试 1 次，重试后仍残缺，转人工。

- 异常编号：E04
- 对外错误码：`AGENT_OUTPUT_FORMAT_INVALID`（HTTP 422）
- 重试：由上层调度执行 1 次，本模块只记录现场、不计重试次数

## 2、写入临时记忆（内存会话快照，短期）

记忆模块捕获异常，把现场存入本次会话的 `ExecutionSnapshot`：

| 字段         | 内容                                                                 |
| ------------ | -------------------------------------------------------------------- |
| 异常编号     | E04 输出格式非法（JSON 解析失败）                                    |
| 对外错误码   | `AGENT_OUTPUT_FORMAT_INVALID`（422）                                 |
| 触发条件     | T02 对应功能条目在规格中缺少可验收描述                               |
| 出错对象     | T02，PM Agent 任务分解阶段                                           |
| 已完成的重试 | 重试 1 次，仍返回残缺 JSON                                           |
| 中间半成品   | `spec_parsed` 已完成整份 DesignSpec；`tasks_partial` 仅生成到 T01    |
| 对外输出     | 见下方 error JSON                                                    |
| 状态         | **临时记录**，仅当前服务进程内存可见，进程销毁即丢失，不写磁盘、不入库 |

对外返回结构（`details` 中的半成品标记由 `wrap_exception(exc, snap)` 自动补充）：

```json
{
  "error": {
    "code": "AGENT_OUTPUT_FORMAT_INVALID",
    "message": "Agent 输出 JSON 结构残缺",
    "details": {
      "attempt_no": 2,
      "retried": 1,
      "raw_output_excerpt": "{\"id\": \"T02\", \"title\": \"任务状态切换\", ...",
      "has_partial_spec": true,
      "has_partial_tasks": true
    }
  }
}
```

## 3、人工介入评审

负责人打开前端展示的错误现场（快照中的半成品 + 告警列表），确认结论：

> 该功能条目只写了“可以修改任务状态”，没有写验收标准与边界，Agent 输出结构不稳定；
> 这类规格应当在进入任务分解前就被拦截，而不是靠 Agent 重试。

## 4、人工更新 Workflow 配置（代替“自动写入长期记忆”）

负责人在 Workflow JSON 中新增一条前置校验规则（**由人工编辑，不是记忆模块生成**）：

```json
{
  "pre_checks": [
    {
      "id": "check-feature-acceptance",
      "stage": "parse",
      "rule": "feature_has_acceptance_criteria",
      "on_fail": {
        "code": "NO_USABLE_FEATURE",
        "action": "abort_before_parse",
        "level": "fatal"
      }
    }
  ]
}
```

> 约定：`on_fail.code` 必须复用 `exceptions.py` 中已登记的错误码（此处对应 `NoUsableFeatureError`）。
> 若填未登记的 code，`wrap_exception` 会归入 `INTERNAL_ERROR`（500），规则等于失效。

## 5、后续生效

下一次同类规格进来，系统加载这份更新后的 Workflow，在解析前先执行 `pre_checks`：

- 命中规则 → 抛 `NoUsableFeatureError`，对外 `NO_USABLE_FEATURE`（422），流程在校验阶段终止；
- 不再进入 Agent 分解环节，也不会再走「重试 1 次 → 上报人工」的长路径；
- 记忆模块此时仍只负责包装标准错误并记录快照，不解析、不修正规则。

## 6、核心逻辑

| 阶段             | 载体                                | 生命周期                       | 由谁产生                                         |
| ---------------- | ----------------------------------- | ------------------------------ | ------------------------------------------------ |
| 单次异常现场     | 内存会话快照（`ExecutionSnapshot`） | 进程内，重启即消失             | 记忆模块自动记录                                 |
| 页面刷新不丢输入 | 浏览器 `localStorage`               | 由用户浏览器控制               | 前端自行保存，服务端不参与                       |
| 长期可复用约束   | Workflow JSON 配置（`pre_checks`）  | 跟随配置文件版本               | **人工修改并重新导入**，非模块自动写盘           |

> 一句话总结：
> 单次异常 = 临时记忆快照（只存现场，用完即弃）；
> 人工确认 = 修改 Workflow 配置并重新导入 → 实现“长期复用”；
> 记忆模块本身**不会自动持久化任何规则**，也不会自动修复业务错误。
