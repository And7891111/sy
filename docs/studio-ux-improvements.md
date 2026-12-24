# Taskflow Studio — 流程与交互改进变更说明

本文档记录本轮对「流程设计工作台」的全部改动，供验收与后续维护参考。

## 一、改动概览

本轮共改动 5 个文件，完成 1 个 bug 修复和四大块改进：

| 文件 | 主要改动 |
|---|---|
| `frontend/js/studio.js` | 阶段进度条、错误提示、待澄清逐项确认、各流程状态修正 |
| `frontend/css/studio.css` | 阶段芯片、待澄清卡片、错误提示条、预检提示等样式 |
| `p6/idea_discussion.py` | 共识新增 `recommendations` 字段及 AI prompt |
| `p6/final_workflow.py` | Spec 新增 `clarifications` 字段 |
| `p6/api.py` | 修复「确认 Design Spec」空响应（bug 修复） |

设计原则：**不删除任何页签、按钮、输入框**，只做增补与规范化。除特别说明外，所有改动对原有功能向后兼容。

## 二、Bug 修复：确认 Design Spec 按钮无响应

**现象**：点击「确认 Design Spec」后无反应，控制台报 `ERR_EMPTY_RESPONSE`。

**原因**：
1. 前端请求未携带 `accept_partial`，后端 `confirm_design` 在契约未覆盖全部需求时抛 `ValueError`；
2. 该异常未被捕获，请求处理线程崩溃，连接被关闭，浏览器收到空响应。

**改动**：
- `frontend/js/studio.js:2143`：请求体增加 `accept_partial: true`；
- `p6/api.py:556-560`：为 `confirm_design` 调用增加 `try/except ValueError`，返回结构化 422 错误。

## 三、流程与导航规范化

### 3.1 阶段进度条

- `frontend/js/studio.js:206-231`：新增统一阶段定义 `STAGE_FLOW`，重构 `stageStates()`；
- `frontend/js/studio.js:233-263`：`renderStageProgress()` 从单行文字改为完整阶段序列，各阶段可点击跳转，配色区分状态，并显示"下一步"引导。

**状态数据源修正**：
- `discuss` 页签归入"规格确认"阶段（原来错归"项目输入"）；
- `history` 归入"运行工作台"，`models` 归入"项目输入"，任何页面都能看到阶段进度；
- 真实评审阶段改用真实评审记录 `liveRecords` 判断；
- `discuss` 页冻结的规格也计入"规格确认已完成"，两条规格链路状态互通；
- `frontend/js/studio.js:2151-2158`：「载入规格到流程画布」时补写 `brief_id`，使画布阶段能正确标记完成。

### 3.2 样式

- `frontend/css/studio.css:57-64`：阶段芯片的状态配色（已完成/进行中/未开始/已失效）。

### 3.3 启动页与新建项目

- 启动后默认停留在「项目输入」页（`frontend/js/studio.js:80` 的 `tab='intake'`，`header()` 首次 `renderBody()`）；
- `frontend/js/studio.js:319-325`：顶部「项目输入」按钮改名为「新建项目」，点击后重置需求草稿为 `intake.initial()`、清空规划预览与需求基线、写入空白草稿并跳转回项目输入页，不保留上一次任务的表单内容。

## 四、交互与反馈改进

### 4.1 待澄清区域强调

- `frontend/js/studio.js:2032-2070`：`openQuestionsCard()` 用橙色强调卡片展示待澄清问题，带"需你确认 N 项"徽标与确认计数；
- `frontend/css/studio.css`：`st-open-questions` 系列样式。

### 4.2 错误提示醒目化与文案友好化

- `frontend/js/studio.js:163-186`：`mark()` 对错误自动弹出页面顶部红色提示条 `showToast()`；`friendlyError()` 将 `Unexpected token`、`HTTP 500`、`ERR_EMPTY_RESPONSE` 等底层文案转为中文可读说明；
- `frontend/css/studio.css`：`st-toast` 样式。

### 4.3 版本冲突可操作

- `frontend/js/studio.js:1141-1150`：需求与冻结规格不一致时，提供「清除旧规格，按当前需求重新生成」与「返回项目输入」两个按钮，内部 ID 移入次要说明。

### 4.4 一键跑通人工门禁后续跑

- `frontend/js/studio.js:1301`：新增会话标记 `autoRunActive`；
- `frontend/js/studio.js:1677-1706`：抽出 `runAutoToEnd()`，停在人工门禁时保留会话，点击「通过人工门禁」后自动续跑到完成并生成交付物。

### 4.5 评审次数概念澄清

- `frontend/js/studio.js:1188-1192`：区分"4 个角色各评一遍 = 同一次评审"与"轮次收敛判断"，弱化"至少需要两轮"的强制措辞。

### 4.6 交付前置条件预检

- `frontend/js/studio.js:1339`：`loadRuntimeMode()` 读取 `/api/studio/runtime-mode`；
- `frontend/js/studio.js:1761-1792`：进入运行工作台时预检，真实开发 Agent 未启用时，在「生成源码与交付」按钮旁显示橙色提示和设置指引；
- `frontend/css/studio.css`：`st-precheck-warn` 样式。

### 4.7 历史任务页空状态补充

- `frontend/js/studio.js:2172-2195`：`renderDeliveries()` 在未选中任务时不再只显示一句提示，而是列出全部历史任务；置顶优先、按更新时间排序，并标注归档状态；
- `frontend/js/studio.js:2191`：每个任务提供「查看交付」按钮，效果与左侧下拉框选择一致；
- `frontend/js/studio.js:2203-2208`：进入交付详情后，按钮组新增「返回任务列表」，清空选中项并复位左侧下拉框标签，回到清单视图；
- `frontend/js/studio.js:2268`：清单异步加载完成后，若当前就在历史任务页则自动重绘，避免短暂空白；
- 无任务时显示「去运行工作台」引导；未删除左侧下拉框与「刷新清单」按钮。

### 4.8 项目输入顺序调整

- `frontend/js/studio.js:383-411`：「自由输入需求」从「导入需求 JSON」之后前移到「项目目标 / 自然语言需求」之前，位于「目标用户」「技术约束」「导入需求 JSON」之前；
- 仅调整渲染顺序，输入框、按钮和解析逻辑均未删改；提示语「解析结果会填入下方表单」现在与实际顺序一致。

## 五、待澄清问题逐项确认

### 5.1 前端交互

- `frontend/js/studio.js:86-105`：状态结构 `specClarifications`，含 `question / recommendation / status / answer`；辅助函数 `ensureClarifications()`、`clarificationLines()`、`clarificationText()`；
- `frontend/js/studio.js:2032-2070`：每个问题卡片底部三个操作——**采纳推荐方案 / 自定义回答 / 暂不处理**，并展示推荐方案全文；
- `frontend/js/studio.js:1044-1065`：页面底部批量操作——**全部确认并重新生成规格草案 / 跳过未确认项 / 返回修改需求**；
- 采纳与批量确认写入的是推荐方案内容，而非问题文本。

### 5.2 答案写入 Spec

- `frontend/js/studio.js:116-126`：`generateSpecDraft()` 把答案整理为结构化 `clarifications` 数组，并追加到 `brief.constraints`（供在线模型润色）；
- `frontend/js/studio.js:2128-2135`：`discuss` 页「确认基线并进入设计」将答案合并进 `clarification` 字段；
- `p6/final_workflow.py:136-151`：`generate_spec_from_brief()` 读取 `brief.clarifications`，原样写入 `spec.context.clarifications`，不依赖模型是否可用。

### 5.3 推荐方案生成

- `p6/idea_discussion.py:109-119`：`_consensus_fields()` 新增 `recommendations` 字段，与 `open_questions` 一一对应，缺失时自动补齐默认推荐；
- `p6/idea_discussion.py:446-464`：AI prompt 要求每条问题给出明确可执行的推荐答案，离线模式给出贴合的推荐；
- 推荐默认取一期最小范围、保守稳妥的决定。

## 六、验证结果

- **语法检查**：`node --check frontend/js/studio.js`、`python -m py_compile p6/*.py` 全部通过。
- **前端测试**：`node --test frontend/tests/` 8/8 通过。
- **后端测试**：`p6/tests/test_spec_confirmation.py`、`p6/tests/test_p6.py`、`p6/tests/test_studio_reviews.py` 全部通过。
- **针对性验证**：
  - 带 `accept_partial` 的 confirm-design 能走到 `APPROVED`；异常分支返回结构化 422 而非空响应；
  - 推荐方案与问题严格一一对应，缺项自动补齐；
  - 逐项确认结论稳定写入 `spec.context.clarifications`（在线/本地两种模式均成立）。

**已知无关失败**：`tests/health.test.js`、`tests/schema.test.js` 依赖 `better-sqlite3` native 模块，在**未改动的原始版本上同样失败**（退出码 `3221225477`），属预先存在的环境问题，与本轮改动无关。

## 七、使用注意

1. 后端有改动（`p6/api.py`、`p6/idea_discussion.py`、`p6/final_workflow.py`），需**重启后端**才能生效；前端为静态文件，强制刷新（`Ctrl+F5`）即可。
2. 推荐方案由讨论生成：旧讨论记录没有 `recommendations` 字段，前端会用默认推荐兜底；重新发起讨论或重议后可获得 AI 生成的推荐答案。
3. 逐项确认的结论写入 Spec 的 `context.clarifications`，并（在模型可用时）融入 `spec_summary`；如需追溯，以 `clarifications` 字段为准。
4. 生成交付物仍需在运行后端的终端设置 `P6_DEV_AGENT=1`，本轮只增加了提前提示，未改变该前置要求。
5. 本轮未删除任何页签或功能入口；"两套规格流程并存""两个想法入口""历史入口重复"等结构性问题仍未处理，留待后续。历史任务页在未选中任务时不再空白，已改为可点击的历史任务清单（无任务时给出去运行工作台的引导）。
