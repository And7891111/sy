> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# 记忆升级示例（工程日志）：临时快照 → 人工确认 → 长期规则

> 归属：异常处理 / 记忆机制模块，工程过程证据，对应分工表 5 号角色交付物 2 的验收要求「示例包含证据与失效条件」。
> 场景：`wf_codereview_001` 代码审查工作流，用例编号 **EX-01**。
> 一句话结论：单次异常的现场只活在内存快照里（用完即弃），**经人工确认后才由人写进 Workflow JSON 变成长期规则**，记忆模块全程不写盘、不自动生成规则。

## 0 案例元信息

| 项 | 内容 |
| ---- | ---- |
| 工作流 | `wf_codereview_001`（T-01 语法规范 / T-02 逻辑 / T-03 安全 / T-04 汇总 / T-05 门禁 / T-06 退回） |
| 异常编号 | E01 Agent 调用超时，联动 L01 → L02 |
| 失败任务 | `T-02` Logic-Check Agent |
| 触发对象 | `src/legacy/report_builder.py`（1,286 行单文件） |
| 升级后的长期规则 | Workflow JSON 新增 `pre_checks`：`check-review-file-size` |
| 升级前后代价对比 | 升级前：3 次尝试 + 人工介入 ≈ 42 分钟；升级后：派发前 0.8 秒拦截并直接给出拆分提示 |

## 1 阶段一：异常发生与临时记录（自动，内存级）

### 1.1 事件时间线

```
[T-02][attempt 1] 15:04:12 dispatch logic_check_agent  file=report_builder.py lines=1286
[T-02][attempt 1] 15:06:41 TIMEOUT after 149s  (node_timeout=150s)
[T-02][attempt 1] hit L01: temp=true, rerunnable=true, has_side_effect=false, attempt_no=1 < 2
[T-02][attempt 2] 15:06:43 retry(+2s backoff)  keep_first_log=C:\logs\wf-001\T-02.att1.log
[T-02][attempt 2] 15:09:14 TIMEOUT after 151s
[T-02][attempt 2] attempt_no=2 == limit -> escalate L02
[T-05] blocked: barrier T-04 not startable (T-02 not success)
[T-04] display "等待 T-02"
```

### 1.2 临时记忆（`ExecutionSnapshot` 现场快照，仅内存）

| 字段 | 本次内容 |
| ---- | ---- |
| `task_id` | `T-02` |
| `exception_code` | `AGENT_TIMEOUT`（E01） |
| `attempt_no` | 2（已用尽 L01 额度） |
| `first_failure_log` | `T-02.att1.log`（保留首次，符合 P4 运行时规则） |
| `spec_parsed` | 已完成（规格解析阶段未受影响） |
| `tasks_partial` | T-01 成功 1 项；T-02 无产物；T-03 成功 1 项 |
| `warnings` | `[{"code":"STYLE_HINT","task_id":"T-01","count":6}]` |
| `status` | **临时记录**：进程内存可见，服务重启即丢失，不写磁盘、不入库 |

对应 JSON 证据（前端错误面板实际收到的报文）：

```json
{
  "error": {
    "code": "AGENT_TIMEOUT",
    "message": "T-02 逻辑审查调用超时，已用完 2 次重试额度",
    "details": {
      "task_id": "T-02",
      "attempt_no": 2,
      "retry_limit": 2,
      "rerunnable": true,
      "has_side_effect": false,
      "first_failure_log": "T-02.att1.log",
      "has_partial_spec": true,
      "has_partial_tasks": true
    }
  }
}
```

> 此阶段的关键约束：**只记录，不改动**。没有改写 WBS、没有调整 T-04 屏障、没有替 T-02 编造产物。

## 2 阶段二：人工介入确认

### 2.1 负责人看到什么

1. 错误面板：`AGENT_TIMEOUT`，`attempt_no=2`，首次失败日志可下载；
2. 任务看板：T-01 ✅、T-02 ❌、T-03 ✅、T-04 "等待 T-02"；
3. 日志定位：两次尝试均在 149～151 秒卡在同一文件，日志尾部停在 `reading file ... report_builder.py`。

### 2.2 人工取证与结论

| 证据项 | 内容 | 用途 |
| ---- | ---- | ---- |
| 两次尝试耗时 | 149s / 151s，均贴近 150s 阈值 | 证明不是偶发抖动，而是稳定超时 |
| 文件规模 | `report_builder.py` 1,286 行、单函数最长 340 行 | 定位根因：单文件超上下文预算 |
| 同类历史 | 近两周 3 次 E01 均落在 >1,200 行文件（`report_builder.py` 2 次、`exporter.py` 1 次） | 证明是系统性问题，非个例，值得固化成规则 |
| 可安全重跑 | `has_side_effect=false`，无提交、无写盘 | 确认重试未造成副作用，现场可信 |
| 产物完整性 | T-02 无产物，T-01 / T-03 产物 schema 校验通过 | 确认只有 T-02 环节受阻 |

### 2.3 人工确认记录

| 项 | 内容 |
| ---- | ---- |
| 确认人 | 审查模块负责人（P4 运行时 + 审查引擎 owner） |
| 确认时间 | 2026-11-20 15:26 |
| 结论 | 单文件 >1,200 行时逻辑审查必然超时，属可预测问题，应在派发前拦截并要求先拆分 |
| 处置选择 | 不调大超时阈值（会掩盖根因、拖慢整条链），改为**派发前置校验** |
| 生效方式 | 人工编辑 Workflow JSON 的 `pre_checks` 并重新导入（模块不自动写规则） |

## 3 阶段三：固化为长期规则（人工编辑配置 + 重新导入）

### 3.1 Workflow JSON 变更（diff 证据）

```diff
  {
    "workflow_id": "wf_codereview_001",
+   "pre_checks": [
+     {
+       "id": "check-review-file-size",
+       "stage": "dispatch_review",
+       "rule": "file_lines_lte",
+       "args": { "max_lines": 1200 },
+       "on_fail": {
+         "code": "FILE_TOO_LARGE_FOR_REVIEW",
+         "action": "block_and_prompt_split",
+         "level": "fatal",
+         "message": "单文件超过 1200 行，请先按模块拆分后再提交审查"
+       }
+     }
+   ],
    "tasks": [ ... T-01 ... T-06 ... ]
  }
```

### 3.2 导入校验证据（E07 不触发）

```
[import] validate schema ......... PASS
[import] check stage refs ........ PASS  (dispatch_review 存在)
[import] check role refs ......... PASS
[import] check artifact refs ..... PASS
[import] workflow wf_codereview_001 v1.1 loaded
```

### 3.3 生效验证

```
[precheck] check-review-file-size  file=report_builder.py lines=1286
[precheck] FAIL -> FILE_TOO_LARGE_FOR_REVIEW (fatal, block_and_prompt_split)
[wf] 本轮未派发 T-01/T-02/T-03；未产生任何尝试编号
[ui] 前端提示：单文件超过 1200 行，请先按模块拆分后再提交审查
```

### 3.4 升级前后对比

| 维度 | 升级前 | 升级后 |
| ---- | ---- | ---- |
| 失败发现时机 | T-02 跑满 2 次重试（约 5 分钟）后才暴露 | 派发前 0.8 秒内拦截 |
| 人工介入 | 必须（L02 转人工） | 不需要，配置直接给出可执行提示 |
| 是否占用执行名额 | 占 2 次尝试名额、阻塞 T-04 屏障 | 不占名额，屏障不受影响 |
| 记忆载体 | 内存快照，重启即丢 | Workflow JSON，随配置文件版本长期有效 |
| 责任归属 | 人工判断 | 规则可审计、可回滚、可复核 |

## 4 规则失效条件（必填项：什么情况下这条长期规则不再成立）

| 序号 | 失效条件 | 判定方法 | 发现后动作 | 复核频率 |
| ---- | ---- | ---- | ---- | ---- |
| F1 | 阈值不再合理：审查引擎升级后上下文容量变化，1,200 行不再是瓶颈 | 出现 >1,200 行文件成功审查，或 <1,200 行文件仍超时 | 重新标定 `max_lines`，走一次新的 EX 用例 | 每次审查引擎版本升级后 |
| F2 | 规则被移除或改名：Workflow JSON 中 `check-review-file-size` 被删除，或 `stage` 从 `dispatch_review` 改名 | 导入校验后规则清单里查不到该 id | 记一次配置回退事件；若长期确需取消，在本文件标注"已废止"并写明原因 | 每次 Workflow 配置变更后 |
| F3 | `pre_checks` 整体被关闭（配置开关置 `false`） | 派发前不再出现 `[precheck]` 日志 | 明确是临时关闭还是永久取消，临时关闭须标注恢复期限 | 每周例行检查 |
| F4 | 根因消失：审查流程改为分块 / 增量解析，单文件大小不再是超时主因 | 连续 10 次超大文件审查无超时 | 降低为 warning 级或退役该规则 | 一个迭代周期后 |
| F5 | 规则过严导致误伤：合法大文件被拦下且拆分成本高于收益 | 人工豁免次数 ≥ 3 次 / 周 | 放宽阈值或改为 `warning` 提示不阻断 | 每周统计豁免次数 |
| F6 | 同类事故复发：已有规则仍出现 E01 超时落在 >1,200 行文件 | 错误码仍为 `AGENT_TIMEOUT` 且文件行数命中规则区间 | 说明规则未真正生效（F2/F3）或阈值不足（F1），按对应条目处理 | 每次 E01 事故复盘时 |

> 失效不等于删除：任一条件成立时，先在本文件补一条失效记录（日期、条件、证据、处置），再决定修订、降级还是废止。规则的可追溯性与规则本身同等重要。

## 5 可复用模板

1. **取证**：任务编号、尝试编号、错误码、首次失败日志、产物 schema 结果、是否有副作用；
2. **归因**：单次偶发 vs 系统性问题（同类历史次数 ≥ 3 才建议固化）；
3. **确认**：负责人、时间、结论、处置选择及"为什么不选另一种"；
4. **落地**：只改 Workflow JSON（含 `pre_checks` diff），导入必须过 E07 校验；
5. **验证**：用同一份输入复跑，记录拦截日志与耗时；
6. **失效条款**：至少写清阈值变化、配置被删、根因消失、误伤、复发五类；
7. **留痕**：三份证据齐全（日志、快照 JSON、配置 diff），缺一不算完成升级。

## 6 与模块边界的关系

| 环节 | 谁做 | 模块是否写盘 |
| ---- | ---- | ---- |
| 记录本次现场 | 记忆模块自动 | 否，仅内存 |
| 判断"要不要长期拦截" | 人工 | — |
| 写入长期规则 | 人工改 Workflow JSON 并重新导入 | 否，模块不生成、不持久化 |
| 规则生效后的拦截 | 编排器加载 `pre_checks` 执行 | 否 |

