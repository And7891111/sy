> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# error_memory 模块单元测试自测报告
> 归属：5号角色（异常处理/记忆机制模块）交付归档材料
测试对象：orchestrator.error_memory 异常记忆模块
测试文件：orchestrator/error_memory/tests/test_error_memory.py
测试日期：2026‑11‑20

## 执行命令（仓库根目录执行）
```bash
python -m pytest orchestrator/error_memory/tests/test_error_memory.py -q
```

## 测试运行输出摘要

```
...............
15 passed in 0.06s
```

## 覆盖测试场景清单

1. 快照存储与半成品回填
2. 内存存储，无文件 / 数据库 IO
3. 标准化错误输出契约校验
4. E06 普通告警（不阻断流程）
5. E01 Agent 超时异常包装
6. E03 循环依赖，携带 cycle_task_ids
7. E04 Agent 输出格式非法保留半成品
8. E07 Workflow 配置非法，模块不自动修复配置
9. 中途程序崩溃，快照保留中间现场
10. 未知内部异常对外屏蔽堆栈，日志输出堆栈
11. 各类输入侧异常（EMPTY_SPEC / PAYLOAD_TOO_LARGE 等）
12. 异常 details 字典不会污染调用方原始字典
13. AttemptRecord 结构体追加、只读历史记录
14. DecisionResult 结构体字段完整性校验
15. 链路 trace_id 字段可选注入校验

## 自测结论

- 全部 15 个测试用例执行通过
- 结构体、错误码、HTTP 状态与 `docs/error_memory_contract.md` 契约对齐
- SessionMemory 仅内存存储，无磁盘写入逻辑
- 内部异常不会向外泄露 Python 堆栈信息

> 备注：`INTERNAL_ERROR` 的 `incident_id` 字段契约已定义，**暂未实现，后续迭代补充**。 本模块仅底层数据记录，L01/L02 重试判定、重试计数由上层 orchestrator 编排器实现，不在本测试覆盖范围。
