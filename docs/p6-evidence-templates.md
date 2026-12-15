# P6 证据模板

所有 P6 验收记录必须能回答四个问题：

1. 跑的是哪个版本？
2. 跑的是哪次运行？
3. 看到的是哪个页面/接口？
4. 证据在哪里，谁能复现？

## 1. 命名规范

```text
screenshots/P6-TC-<编号>-<场景>.png
evidence/P6-TC-<编号>-<类型>.json
evidence/P6-TC-<编号>-<类型>.md
evidence/reports/acceptance-report.md
evidence/reviews/issue-<编号>.md
evidence/reviews/recheck-<编号>.md
```

示例：

```text
screenshots/P6-TC-07-runs.png
evidence/P6-TC-07-run-detail.json
evidence/reviews/issue-001.md
evidence/reviews/recheck-001.md
```

## 2. 运行证据记录模板

```text
运行编号：
验收用例编号：
执行时间：
执行人：
版本信息：
  - 模板版本：
  - 规格版本：
  - 任务图版本：
  - 发布包版本：
环境：
  - 本机 / 线上：
  - 地址：
  - Python 版本：
  - Node 版本：
命令：
  - 步骤 1：
  - 步骤 2：
接口证据：
  - /api/health：
  - /api/runs：
  - /api/runs/<run_id>：
  - /api/events?run_id=<run_id>：
截图：
  - screenshots/...
产物引用：
  - artifacts/...
结论：
  - 通过 / 不通过 / 待复验
备注：
```

## 3. 问题反馈单模板

```text
问题编号：ISSUE-001
发现时间：
发现人：
对应验收用例：
严重级别：阻塞 / 严重 / 一般 / 建议
运行编号：
复现步骤：
  1.
  2.
  3.
期望结果：
实际结果：
证据：
  - 截图：
  - API 响应：
  - 事件编号：
  - 产物路径：
责任人：
预计修复时间：
状态：待修复 / 修复中 / 待复验 / 已关闭
```

## 4. 复验记录模板

```text
复验编号：RECHECK-001
对应问题：ISSUE-001
复验时间：
复验人：
新运行编号：
修复版本：
复现步骤：
  1.
  2.
  3.
复验结果：
  - 通过 / 不通过
证据：
  - 截图：
  - API 响应：
  - 事件编号：
  - 产物路径：
备注：
```

## 5. 人工操作记录模板

```text
操作编号：
运行编号：
节点编号：
操作类型：暂停 / 继续 / 重试 / 审批 / 拒绝 / 检查点恢复
操作人：
操作时间：
操作前状态：
操作后状态：
事件编号：
操作结果：
证据：
```

## 6. 证据索引表模板

| 类型 | 编号 | 运行编号 | 文件路径 | 说明 |
| --- | --- | --- | --- | --- |
| 截图 | SCR-001 | R-A3-DEMO | screenshots/P6-TC-01-home.png | 首页 |
| API | API-001 | R-A3-DEMO | evidence/P6-TC-07-runs.json | 运行列表 |
| 产物 | ART-001 | R-A3-DEMO | artifacts/reports/p1-assignment3-summary.md | demo 报告 |
| 事件 | EVT-001 | R-A3-DEMO | evidence/P6-TC-06-control-events.json | 人工控制事件 |
| 问题 | ISSUE-001 | R-A3-DEMO | evidence/reviews/issue-001.md | 问题描述 |
| 复验 | RECHECK-001 | R-A3-DEMO | evidence/reviews/recheck-001.md | 复验结果 |

## 7. 验收报告结构模板

```text
# P6 独立验收报告

## 1. 验收范围
## 2. 环境与版本
## 3. 验收用例执行汇总
| 用例编号 | 场景 | 结果 | 证据 |
## 4. 发现问题
## 5. 复验记录
## 6. 未覆盖项与风险
## 7. 结论
## 8. 附录：运行编号与证据索引
```

## 8. 环境配置记录模板

```text
日期：
机器：
操作系统：
Python 版本：
Node 版本：
Git 版本：
数据库路径：
API 地址：
是否设置 P6_API_TOKEN：
发布包版本：
备注：
```
