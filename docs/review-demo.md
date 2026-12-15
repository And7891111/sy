# Taskflow 期末验收

双击 `Start_Taskflow.bat`。在同一界面完成需求讨论、Design Spec 评审、PM 编排、版本冻结、执行与交付。

## 课堂演示

1. 在「项目入口」选择「预算账本」，用本地规则发起五角色讨论。在「Agent 讨论」查看提案和质疑，
   点击「查看需求基线」。确认基线将进入「技术设计」，确认 Design Spec 后把规格交给 PM 编排。
2. 在任务图中查看数据建模、接口、开发、测试和人工验收。拖动节点调整布局，点「校验 / 试运行」，再冻结版本。
3. 选择「REVIEW 混合缺陷与逐条核销」并执行。进入 REVIEW 后，先尝试提前签收。系统应阻止交付。
4. 分别修补金额边界校验、草稿编辑请求方法和复验命令。每条修补有自己的证据与差异。核对实测后在「操作说明」填结论，点击对应卡片上的「核销」。
5. 三项均核销后填写最终审批意见。进入交付中心下载 ZIP。解压后可双击 `Start_Ledger.bat` 打开看板，运行 `python app.py --verify` 独立复验。

## 可核对的证据

| 缺陷 | 验收证据 | 修改文件 |
| --- | --- | --- |
| 零金额被保存 | 同一 API 用例，修复前 HTTP 201，修复后 HTTP 422 | `rules.py` |
| 草稿编辑使用错误方法 | 页面编辑请求由 PUT 改为设计定义的 PATCH | `index.html` |
| 文档复验命令与实现不符 | `--check` 改为服务提供的 `--verify` | `DESIGN.md` |

交付包的 `REVIEW.md` 是可读核销记录，`review-defects.json` 包含每项的初始证据、复验结果及哈希，
`review-repairs.diff` 保存补丁，`runtime-events.json` 保存时间线。
`examples/verified/ledger-review.zip` 是实际跑出的示例交付。

## 其他项目与实现边界

人工评审可以登记附有复现证据和责任人的缺陷。负责人提交修复证据，评审人可以核销或退回该项。
在线 AI 分析只读取被选中的缺陷及该项证据。自动修补覆盖账本中三种已验证的缺陷类型。
其他项目的可执行交付由当前工程契约模板支持范围决定。正式执行器按已冻结的依赖顺序派发，Worker 名称表示责任归属。

缺陷、任务尝试、工件散列与审计事件的关联参考了 [AWS AgentCore 可观测性文档](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/observability-telemetry.html)。
逐条核销采用课堂给出的设计方向。
