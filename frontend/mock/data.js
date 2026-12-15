/**
 * P5-03 模拟数据层
 *
 * 字段与枚举严格来自 frontend/js/schema.js（P5-01 冻结清单），
 * 对应 P1 契约：TaskGraph / TaskNode / ScheduleResult / ValidationResult /
 * RunRecord / NodeRunRecord / RuntimeEvent。
 * 不新增任何契约外字段；object 类型字段（payload / input_snapshot / result /
 * error / details）内部内容仅为演示文本，不属于数据对象字段。
 *
 * 页面取数映射（供 P5-04~P5-07 使用，不在数据对象内新增字段）：
 *   项目页       -> TASK_GRAPH.graph_id / version / tasks.length
 *   需求录入页   -> TASK_GRAPH.tasks[0]（title / deliverable）
 *   规格确认页   -> TASK_GRAPH.tasks[1]（title / deliverable）
 *   任务看板页   -> TASK_GRAPH.tasks[].status + SCHEDULE_RESULT
 *   任务图页     -> TASK_GRAPH.tasks[].task_id / dependencies / status
 *   日志页       -> RUNTIME_EVENTS + RUN_RECORD.node_runs
 *   测试与追踪页 -> VALIDATION_RESULT + RUN_RECORD.node_runs[].result / error
 *   全局公共信息条 -> runMetaMock（P5-35，仅 mock 模式，不接后端）
 *   需求与规格页   -> requirementSpecMock（P5-32，仅 mock 模式，按钮只做 UI 回调）
 *   全局角色总览   -> agentRoleOverviewMock（P5-35，仅 mock 模式，只展示简短分工）
 *   评审编排页     -> designReviewMock（P5-33，仅 mock 模式，按钮只做 UI 回调）
 *   执行台页       -> executionConsoleMock（P5-34，仅 mock 模式，按钮只做 UI 回调）
 *   版本审计页     -> versionAuditMock（P5-34，仅 mock 模式，按钮只做 UI 回调）
 */
(function (global) {
  'use strict';

  function deepFreeze(obj) {
    if (obj && typeof obj === 'object' && !Object.isFrozen(obj)) {
      Object.freeze(obj);
      Object.keys(obj).forEach(function (key) { deepFreeze(obj[key]); });
    }
    return obj;
  }

  var taskGraph = {
    graph_id: 'G-P5-DEMO-001',
    version: '1.0',
    tasks: [
      {
        task_id: 'P5-REQ-001',
        title: '录入用户需求',
        role: 'requirement',
        status: 'COMPLETED',
        dependencies: [],
        priority: 10,
        deliverable: '需求描述',
        skip_condition: ''
      },
      {
        task_id: 'P5-SPEC-001',
        title: '确认规格',
        role: 'reviewer',
        status: 'COMPLETED',
        dependencies: ['P5-REQ-001'],
        priority: 20,
        deliverable: '已确认规格',
        skip_condition: ''
      },
      {
        task_id: 'P5-DECOMP-001',
        title: '分解任务图',
        role: 'decomposer',
        status: 'COMPLETED',
        dependencies: ['P5-SPEC-001'],
        priority: 10,
        deliverable: 'TaskGraph',
        skip_condition: ''
      },
      {
        task_id: 'P5-EXEC-001',
        title: '模拟执行节点',
        role: 'sandbox',
        status: 'READY',
        dependencies: ['P5-DECOMP-001'],
        priority: 10,
        deliverable: '执行产物',
        skip_condition: ''
      },
      {
        task_id: 'P5-LOG-001',
        title: '采集运行日志',
        role: 'observer',
        status: 'WAITING',
        dependencies: ['P5-EXEC-001'],
        priority: 30,
        deliverable: 'RuntimeEvent 时间线',
        skip_condition: ''
      },
      {
        task_id: 'P5-TRACE-001',
        title: '测试与追踪核对',
        role: 'qa',
        status: 'PLANNED',
        dependencies: ['P5-LOG-001'],
        priority: 40,
        deliverable: '追踪矩阵',
        skip_condition: 'feature.social=false'
      }
    ]
  };

  var scheduleResult = {
    ordered_task_ids: [
      'P5-REQ-001', 'P5-SPEC-001', 'P5-DECOMP-001',
      'P5-EXEC-001', 'P5-LOG-001', 'P5-TRACE-001'
    ],
    runnable_task_ids: ['P5-EXEC-001'],
    blocked_reasons: {
      'P5-LOG-001': ['DEPENDENCY_NOT_COMPLETED:P5-EXEC-001'],
      'P5-TRACE-001': [
        'STATUS_NOT_READY',
        'DEPENDENCY_NOT_COMPLETED:P5-LOG-001'
      ]
    }
  };

  var validationResult = {
    valid: true,
    issues: []
  };

  var runRecord = {
    run_id: 'R-P5-DEMO-001',
    graph_id: 'G-P5-DEMO-001',
    graph_version: '1.0',
    status: 'RUNNING',
    created_at: '2026-11-22T09:00:00.000Z',
    finished_at: null,
    node_runs: [
      {
        run_id: 'R-P5-DEMO-001',
        task_id: 'P5-REQ-001',
        attempt_no: 1,
        input_snapshot: { spec_raw: '录入需求：实现任务图可视化控制台' },
        started_at: '2026-11-22T09:00:01.000Z',
        outcome: 'SUCCEEDED',
        finished_at: '2026-11-22T09:00:03.000Z',
        result: { summary: '需求已录入：实现任务图可视化控制台' },
        error: null
      },
      {
        run_id: 'R-P5-DEMO-001',
        task_id: 'P5-SPEC-001',
        attempt_no: 1,
        input_snapshot: { spec_raw: '需求描述' },
        started_at: '2026-11-22T09:00:04.000Z',
        outcome: 'SUCCEEDED',
        finished_at: '2026-11-22T09:00:06.000Z',
        result: { summary: '规格已确认，进入任务分解' },
        error: null
      },
      {
        run_id: 'R-P5-DEMO-001',
        task_id: 'P5-DECOMP-001',
        attempt_no: 1,
        input_snapshot: { spec_raw: '已确认规格' },
        started_at: '2026-11-22T09:00:07.000Z',
        outcome: 'SUCCEEDED',
        finished_at: '2026-11-22T09:00:10.000Z',
        result: { summary: '任务图已生成，含 6 个节点' },
        error: null
      }
    ]
  };

  var runtimeEvents = [
    {
      event_id: 'R-P5-DEMO-001-000001',
      run_id: 'R-P5-DEMO-001',
      sequence: 1,
      event_type: 'RUN_STARTED',
      timestamp: '2026-11-22T09:00:00.000Z',
      task_id: null,
      payload: { graph_id: 'G-P5-DEMO-001', graph_version: '1.0' }
    },
    {
      event_id: 'R-P5-DEMO-001-000002',
      run_id: 'R-P5-DEMO-001',
      sequence: 2,
      event_type: 'TASK_TRANSITION',
      timestamp: '2026-11-22T09:00:01.000Z',
      task_id: 'P5-REQ-001',
      payload: { from: 'WAITING', event: 'MARK_READY', to: 'READY' }
    },
    {
      event_id: 'R-P5-DEMO-001-000003',
      run_id: 'R-P5-DEMO-001',
      sequence: 3,
      event_type: 'NODE_STARTED',
      timestamp: '2026-11-22T09:00:01.500Z',
      task_id: 'P5-REQ-001',
      payload: { attempt_no: 1 }
    },
    {
      event_id: 'R-P5-DEMO-001-000004',
      run_id: 'R-P5-DEMO-001',
      sequence: 4,
      event_type: 'NODE_FINISHED',
      timestamp: '2026-11-22T09:00:03.000Z',
      task_id: 'P5-REQ-001',
      payload: { attempt_no: 1, outcome: 'SUCCEEDED' }
    },
    {
      event_id: 'R-P5-DEMO-001-000005',
      run_id: 'R-P5-DEMO-001',
      sequence: 5,
      event_type: 'TASK_TRANSITION',
      timestamp: '2026-11-22T09:00:04.000Z',
      task_id: 'P5-SPEC-001',
      payload: { from: 'WAITING', event: 'MARK_READY', to: 'READY' }
    },
    {
      event_id: 'R-P5-DEMO-001-000006',
      run_id: 'R-P5-DEMO-001',
      sequence: 6,
      event_type: 'NODE_STARTED',
      timestamp: '2026-11-22T09:00:04.500Z',
      task_id: 'P5-SPEC-001',
      payload: { attempt_no: 1 }
    },
    {
      event_id: 'R-P5-DEMO-001-000007',
      run_id: 'R-P5-DEMO-001',
      sequence: 7,
      event_type: 'NODE_FINISHED',
      timestamp: '2026-11-22T09:00:06.000Z',
      task_id: 'P5-SPEC-001',
      payload: { attempt_no: 1, outcome: 'SUCCEEDED' }
    },
    {
      event_id: 'R-P5-DEMO-001-000008',
      run_id: 'R-P5-DEMO-001',
      sequence: 8,
      event_type: 'TASK_TRANSITION',
      timestamp: '2026-11-22T09:00:07.000Z',
      task_id: 'P5-DECOMP-001',
      payload: { from: 'WAITING', event: 'MARK_READY', to: 'READY' }
    },
    {
      event_id: 'R-P5-DEMO-001-000009',
      run_id: 'R-P5-DEMO-001',
      sequence: 9,
      event_type: 'NODE_STARTED',
      timestamp: '2026-11-22T09:00:07.500Z',
      task_id: 'P5-DECOMP-001',
      payload: { attempt_no: 1 }
    },
    {
      event_id: 'R-P5-DEMO-001-000010',
      run_id: 'R-P5-DEMO-001',
      sequence: 10,
      event_type: 'NODE_FINISHED',
      timestamp: '2026-11-22T09:00:10.000Z',
      task_id: 'P5-DECOMP-001',
      payload: { attempt_no: 1, outcome: 'SUCCEEDED' }
    },
    {
      event_id: 'R-P5-DEMO-001-000011',
      run_id: 'R-P5-DEMO-001',
      sequence: 11,
      event_type: 'TASK_TRANSITION',
      timestamp: '2026-11-22T09:00:11.000Z',
      task_id: 'P5-EXEC-001',
      payload: { from: 'WAITING', event: 'MARK_READY', to: 'READY' }
    }
  ];

  var mermaidSource = [
    '%% graph: G-P5-DEMO-001@1.0',
    'flowchart LR',
    '    N0["P5-REQ-001<br/>录入用户需求<br/>COMPLETED"]',
    '    N1["P5-SPEC-001<br/>确认规格<br/>COMPLETED"]',
    '    N2["P5-DECOMP-001<br/>分解任务图<br/>COMPLETED"]',
    '    N3["P5-EXEC-001<br/>模拟执行节点<br/>READY"]',
    '    N4["P5-LOG-001<br/>采集运行日志<br/>WAITING"]',
    '    N5["P5-TRACE-001<br/>测试与追踪核对<br/>PLANNED"]',
    '    N0 --> N1',
    '    N1 --> N2',
    '    N2 --> N3',
    '    N3 --> N4',
    '    N4 --> N5',
    ''
  ].join('\n');

  var qualityResult = {
    plan: {
      decision: 'PASS',
      score: 92,
      scores: {
        structure: 40,
        deliverables: 25,
        acceptance_criteria: 20,
        traceability: 7
      },
      issues: [],
      trace: [
        { requirement_id: 'F-10', task_id: 'P5-SPEC-001', test_ids: ['test_quality_gate.py', 'test_report.py'] },
        { requirement_id: 'F-05', task_id: 'P5-TRACE-001', test_ids: ['test_missing_fields_and_test_links_are_rejected'] }
      ],
      passed: true,
      checked_at: '2026-11-22T09:01:00.000Z'
    },
    artifact: {
      task: {
        task_id: 'P5-EXEC-001',
        title: '模拟执行节点',
        role: 'sandbox',
        status: 'COMPLETED',
        dependencies: ['P5-DECOMP-001'],
        priority: 10,
        deliverable: '执行产物与验证结论'
      },
      assessment: {
        decision: 'PASS',
        score: 90,
        scores: {
          artifact: 20,
          acceptance_criteria: 45,
          tests: 25
        },
        issues: [],
        trace: [],
        passed: true
      },
      transition: 'APPROVE'
    }
  };

  var errorSnapshot = {
    code: 'CYCLIC_DEPENDENCY',
    message: '任务依赖存在环，后继节点已阻塞',
    details: {
      cycle_task_ids: ['P5-EXEC-001', 'P5-LOG-001'],
      task_id: 'P5-LOG-001',
      missing_dependency_id: 'P5-EXEC-001',
      has_partial_spec: true,
      has_partial_tasks: true,
      first_failure_log: 'LOG-P5-000011'
    },
    attempt_no: 2,
    retry_limit: 2,
    warnings: [
      '依赖任务 P5-EXEC-001 尚未完成',
      '规格仅部分确认，产物可能不完整'
    ]
  };

  var qualityTraceMatrix = [
    {
      requirement_id: 'F-10',
      title: '展示与导出质量结果',
      task_ids: ['P5-SPEC-001', 'P5-TRACE-001'],
      acceptance_ids: ['AC-F10-01'],
      test_ids: ['test_quality_gate.py', 'test_report.py'],
      source_refs: ['F-10 需求基线']
    },
    {
      requirement_id: 'F-05',
      title: '检查验收条件与追踪覆盖',
      task_ids: ['P5-SPEC-001', 'P5-DECOMP-001'],
      acceptance_ids: ['AC-F05-01'],
      test_ids: ['test_missing_fields_and_test_links_are_rejected'],
      source_refs: ['F-05 需求基线']
    },
    {
      requirement_id: 'F-01',
      title: '输入需求可被分解为带依赖的任务图',
      task_ids: ['P5-REQ-001', 'P5-DECOMP-001'],
      acceptance_ids: ['AC-F01-01'],
      test_ids: ['test_task_graph.py'],
      source_refs: ['F-01 需求基线']
    }
  ];

  var runMetaMock = {
    runId: 'R-P5-DEMO-001',
    templateVersion: 'TPL-SE-WORKFLOW@3.0',
    specVersion: 'DS-PRD-CODE-REVIEW@1.0-r1',
    nodeId: 'P5-EXEC-001',
    attemptNo: 1,
    operator: '演示操作员',
    operateTime: '2026-11-22T09:00:11.000Z'
  };

  var agentRoleOverviewMock = [
    {
      roleName: '架构Agent（P1）',
      shortDesc: '编排引擎、接口对齐、主仓集成与合并后联调'
    },
    {
      roleName: '产品Agent（P2）',
      shortDesc: '需求讨论、规格确认、PM 规划与任务图'
    },
    {
      roleName: '测试质量Agent（P3）',
      shortDesc: '质量门禁、观测字段与需求证据追溯'
    },
    {
      roleName: '开发Agent（P4）',
      shortDesc: '共用 AI API、任务执行与验证工具'
    },
    {
      roleName: '体验设计Agent（P5）',
      shortDesc: '在线工作台、监控界面与前后端接入'
    },
    {
      roleName: '在线发布（P6）',
      shortDesc: '在线发布、独立验收与答辩'
    }
  ];

  var requirementSpecMock = {
    mockNotice: '【Mock模拟数据｜等待后端接口】',
    importSources: [
      {
        id: 'SRC-01',
        label: '导入已有规格（Markdown 示例）',
        format: 'Markdown',
        note: '点击仅演示 UI 回调，规格导入接口待后端提供'
      },
      {
        id: 'SRC-02',
        label: '导入 PRD 草稿（JSON 示例）',
        format: 'JSON',
        note: '点击仅演示 UI 回调，规格导入接口待后端提供'
      }
    ],
    roleProposals: [
      {
        role: '产品',
        agent: '产品 Agent',
        headline: '目标用户与功能范围',
        decision: 'SUBMITTED',
        proposalText: '本轮提案聚焦目标用户与功能范围：先明确体验设计负责人和答辩演示员两类主要使用者，再列出需求录入、规格确认、编排编辑、执行与复盘五个核心场景，并给出优先级与待澄清问题。分歧点集中在首版是否保留历史回查入口，建议由人工确认后冻结需求基线。',
        points: ['明确目标用户与使用场景', '列出功能范围与优先级', '整理待澄清问题']
      },
      {
        role: '架构',
        agent: '架构 Agent',
        headline: '模块边界与接口约定',
        decision: 'SUBMITTED',
        proposalText: '本轮提案从已确认 PRD 出发形成可评审的 Design Spec：按编排内核、分解、质量门禁、沙箱执行、前端工作台划分模块，补齐接口、依赖与文件范围，并保留原需求与验收编号的映射。评审与签收完成后再交给 PM，签收记录需写明操作人与时间。',
        points: ['补齐模块、接口与文件范围', '保留需求与验收编号映射', '给出可评审的 Design Spec']
      },
      {
        role: '开发',
        agent: '开发 Agent',
        headline: '实现难点与依赖评估',
        decision: 'SUBMITTED',
        proposalText: '本轮提案评估实现难点与依赖：五角色与 PM 节点共用同一套 AI 调用参数、超时与错误映射，产物按运行隔离的工作区执行，并保留日志、退出结果与机器可读测试报告。建议把重试失败的上一轮摘要写回输入快照，避免重复生成同样的实现。',
        points: ['评估实现难点与依赖', '说明可复用组件', '标注待澄清技术点']
      },
      {
        role: '测试质量',
        agent: '测试质量 Agent',
        headline: '验收条件与边界用例',
        decision: 'SUBMITTED',
        proposalText: '本轮提案给出可验证的验收条件与边界用例：调度前检查图结构、交付物、验收条件与需求追踪，执行后核对产物引用、验收结果与测试结果；达到及格线且无阻断项才放行，并保存首次失败与复检结果供复盘。',
        points: ['提出可验证的验收条件', '补充边界与异常用例', '区分规划覆盖与实际验证']
      },
      {
        role: '体验设计',
        agent: '体验设计 Agent',
        headline: '用户路径与交互反馈',
        decision: 'SUBMITTED',
        proposalText: '本轮提案输出用户路径与页面状态：从需求录入、规格确认、编排编辑到执行与复盘回查，逐页定义空闲、加载中、执行中、失败、人工审批等待与已锁定版本六态；同时给出规格导入入口、五角色提案与分歧展示、人工确认面板，以及错误码对应的页面反馈。',
        points: ['输出用户路径与页面状态', '给出交互反馈规则', '给出异常处理建议']
      }
    ],
    disagreements: [
      {
        id: 'D-01',
        topic: '功能范围：首版是否包含历史回查',
        roles: ['产品', '体验设计'],
        positions: ['产品：首版聚焦主链路', '体验设计：需保留回查入口'],
        discussions: [
          { speaker: '产品 Agent', time: '2026-11-22T08:41:00.000Z', text: '首版先聚焦主链路，历史回查放到基础链路通过之后，避免演示时依赖尚未持久化的运行数据。' },
          { speaker: '体验设计 Agent', time: '2026-11-22T08:43:00.000Z', text: '版本审计页需要保留回查入口，否则复盘场景无法从证据跳回原运行，建议至少提供只读的历史视图。' },
          { speaker: '架构 Agent', time: '2026-11-22T08:46:00.000Z', text: 'P6 已有按运行编号查询的证据接口，只读回查可以在不改状态机的前提下提供。' }
        ],
        status: '待人工确认'
      },
      {
        id: 'D-02',
        topic: '接口边界：规格导入由谁触发校验',
        roles: ['架构', '测试质量'],
        positions: ['架构：入口侧先做结构校验', '测试质量：需再给出验收条件校验'],
        discussions: [
          { speaker: '架构 Agent', time: '2026-11-22T08:50:00.000Z', text: '入口侧先做结构校验，拦截非法 JSON 与字段类型错误，校验通过再进入评审。' },
          { speaker: '测试质量 Agent', time: '2026-11-22T08:53:00.000Z', text: '结构校验之外还要检查验收条件与测试链接，不能把缺项留到编排阶段才发现。' },
          { speaker: '产品 Agent', time: '2026-11-22T08:55:00.000Z', text: '同意分两层校验，但界面上要一次给出可理解的提示，不要让用户看到堆栈或路径。' }
        ],
        status: '待人工确认'
      },
      {
        id: 'D-03',
        topic: '页面状态：失败态是否允许直接重试',
        roles: ['开发', '测试质量'],
        positions: ['开发：允许在额度内重试', '测试质量：需先展示首次失败原因'],
        discussions: [
          { speaker: '开发 Agent', time: '2026-11-22T09:01:00.000Z', text: '在重试额度内允许直接重试，失败原因要随输入快照回传给下一轮执行。' },
          { speaker: '测试质量 Agent', time: '2026-11-22T09:03:00.000Z', text: '必须先展示首次失败与复检结果，再允许重试，否则复盘时看不到证据链。' },
          { speaker: '体验设计 Agent', time: '2026-11-22T09:05:00.000Z', text: '折中方案：失败态先展示原因与证据，再启用重试按钮，按钮旁标出剩余额度。' }
        ],
        status: '待人工确认'
      },
      {
        id: 'D-04',
        topic: '人工确认：驳回与退回补充的语义区分',
        roles: ['测试质量', '产品', '架构'],
        positions: ['测试质量：驳回应记为 REJECTED', '产品：批准/驳回两个动作即可', '架构：结果写入事件，不改六状态主链'],
        discussions: [
          { speaker: '测试质量 Agent', time: '2026-11-22T09:08:00.000Z', text: '驳回应明确记为 REJECTED，与返工用的 CHANGES_REQUESTED 区分开，便于复盘统计。' },
          { speaker: '产品 Agent', time: '2026-11-22T09:10:00.000Z', text: '面板只保留批准与驳回两个动作，结果回写到需求基线，不再另设中间态。' },
          { speaker: '架构 Agent', time: '2026-11-22T09:12:00.000Z', text: '人工决定仍需记录操作人与结果，六状态主链保持不变。' }
        ],
        status: '待人工确认'
      }
    ],
    humanConfirmation: {
      status: 'PENDING',
      reviewer: '用户',
      decision: '待批准',
      result: 'PENDING',
      comment: '五角色独立提案与分歧讨论已汇总，等待人工确认批准或驳回后冻结需求基线。',
      operateTime: '2026-11-22T09:00:06.000Z'
    }
  };

  var designReviewMock = {
    mockNotice: '【Mock模拟数据｜等待后端接口】',
    prd_id: 'PRD-CODE-REVIEW@1.0-r1',
    design_id: 'DS-PRD-CODE-REVIEW@1.0-r1',
    template_id: 'TPL-SE-WORKFLOW@3.0',
    signoff: {
      handoff_id: 'HO-P2-001',
      design_id: 'DS-PRD-CODE-REVIEW@1.0-r1',
      design_version: '1.0-r1',
      acknowledged_by: 'PM 节点',
      requirement_ids: ['F-01', 'F-05', 'F-10'],
      acceptance_ids: ['AC-F01-01', 'AC-F05-01', 'AC-F10-01'],
      comment: '保留原需求与验收编号，签收后交给 PM 节点生成 WBS 与任务图'
    },
    wbs: [
      { wbs_id: 'W1', title: '需求与规格', level: 1, node_type: 'phase', parent_id: '', owner_role: 'product', deliverable: '已确认规格', task_id: '', requirement_ids: ['F-01', 'F-05'], acceptance_ids: ['AC-F01-01'], test_ids: ['test_quality_gate.py'], acceptance_criteria: ['需求编号可追溯'], source_refs: ['PRD-CODE-REVIEW@1.0-r1'] },
      { wbs_id: 'W1.1', title: '录入需求', level: 2, node_type: 'task', parent_id: 'W1', owner_role: 'product', deliverable: '需求描述', task_id: 'P5-REQ-001', requirement_ids: ['F-01'], acceptance_ids: ['AC-F01-01'], test_ids: ['test_task_graph.py'], acceptance_criteria: ['输入需求可被分解为任务图'], source_refs: ['F-01 需求基线'] },
      { wbs_id: 'W1.2', title: '确认规格', level: 2, node_type: 'task', parent_id: 'W1', owner_role: 'reviewer', deliverable: 'ConfirmedSpec', task_id: 'P5-SPEC-001', requirement_ids: ['F-05'], acceptance_ids: ['AC-F05-01'], test_ids: ['test_missing_fields_and_test_links_are_rejected'], acceptance_criteria: ['缺少追踪字段时返回结构化原因'], source_refs: ['F-05 需求基线'] },
      { wbs_id: 'W2', title: '任务编排', level: 1, node_type: 'phase', parent_id: '', owner_role: 'architect', deliverable: 'TaskGraph', task_id: '', requirement_ids: ['F-01'], acceptance_ids: ['AC-F01-01'], test_ids: ['test_task_graph.py'], acceptance_criteria: ['依赖图无环'], source_refs: ['Design Spec 1.0-r1'] },
      { wbs_id: 'W2.1', title: '分解任务图', level: 2, node_type: 'task', parent_id: 'W2', owner_role: 'pm', deliverable: '6 个节点', task_id: 'P5-DECOMP-001', requirement_ids: ['F-01', 'F-10'], acceptance_ids: ['AC-F01-01'], test_ids: ['test_task_graph.py'], acceptance_criteria: ['节点编号唯一'], source_refs: ['Design Spec 1.0-r1'] },
      { wbs_id: 'W3', title: '执行与验证', level: 1, node_type: 'phase', parent_id: '', owner_role: 'developer', deliverable: '执行产物与验证结论', task_id: '', requirement_ids: ['F-06'], acceptance_ids: [], test_ids: ['test_sandbox_executor.py'], acceptance_criteria: ['超限转人工并保留现场'], source_refs: ['F-06 需求基线'] },
      { wbs_id: 'W3.1', title: '模拟执行节点', level: 2, node_type: 'task', parent_id: 'W3', owner_role: 'developer', deliverable: '执行产物', task_id: 'P5-EXEC-001', requirement_ids: ['F-06'], acceptance_ids: [], test_ids: ['test_sandbox_executor.py'], acceptance_criteria: ['执行超时可重试'], source_refs: ['F-06 需求基线'] },
      { wbs_id: 'W3.2', title: '采集运行日志', level: 2, node_type: 'task', parent_id: 'W3', owner_role: 'observer', deliverable: '事件时间线', task_id: 'P5-LOG-001', requirement_ids: ['F-10'], acceptance_ids: ['AC-F10-01'], test_ids: ['test_report.py'], acceptance_criteria: ['事件按 sequence 连续'], source_refs: ['F-10 需求基线'] }
    ],
    traceability: qualityTraceMatrix,
    nodes: [
      { taskId: 'P5-REQ-001', title: '录入用户需求', dependencies: [], status: 'COMPLETED', editable: false },
      { taskId: 'P5-SPEC-001', title: '确认规格', dependencies: ['P5-REQ-001'], status: 'COMPLETED', editable: false },
      { taskId: 'P5-DECOMP-001', title: '分解任务图', dependencies: ['P5-SPEC-001'], status: 'COMPLETED', editable: false },
      { taskId: 'P5-EXEC-001', title: '模拟执行节点', dependencies: ['P5-DECOMP-001'], status: 'READY', editable: true },
      { taskId: 'P5-LOG-001', title: '采集运行日志', dependencies: ['P5-EXEC-001'], status: 'WAITING', editable: true },
      { taskId: 'P5-TRACE-001', title: '测试与追踪核对', dependencies: ['P5-LOG-001'], status: 'PLANNED', editable: true }
    ],
    impact: {
      selectedNode: 'P5-EXEC-001',
      downstream: ['P5-LOG-001', 'P5-TRACE-001'],
      summary: '修改 P5-EXEC-001 会影响 2 个下游节点；依赖校验通过，可试运行'
    },
    validation: {
      status: 'PASSED',
      checks: [
        { name: '图结构校验', result: 'PASSED', detail: '无环，节点编号唯一' },
        { name: '依赖引用校验', result: 'PASSED', detail: '所有依赖均指向已存在节点' },
        { name: '验收条件校验', result: 'PASSED', detail: '每个节点均有可验证产物' },
        { name: '需求追踪校验', result: 'PASSED', detail: '需求与验收编号映射完整' }
      ]
    },
    trialRun: {
      status: 'READY',
      note: '试运行在隔离工作区执行，不改动正式运行数据',
      results: [
        { taskId: 'P5-EXEC-001', outcome: 'SUCCEEDED', detail: '模拟执行通过' },
        { taskId: 'P5-LOG-001', outcome: 'SUCCEEDED', detail: '日志采集通过' }
      ]
    },
    versionLock: {
      status: 'LOCKED',
      templateVersion: 'TPL-SE-WORKFLOW@3.0',
      specVersion: 'DS-PRD-CODE-REVIEW@1.0-r1',
      graphVersion: '1.0',
      lockedBy: '演示操作员',
      lockedAt: '2026-11-22T09:30:00.000Z'
    }
  };

  var executionConsoleMock = {
    mockNotice: '【Mock模拟数据｜等待后端接口】',
    runId: 'R-P5-DEMO-001',
    status: 'RUNNING',
    progress: { total: 6, completed: 3, failed: 1, percent: 50 },
    nodeStates: [
      { taskId: 'P5-REQ-001', title: '录入用户需求', status: 'COMPLETED', attemptNo: 1, artifact: 'artifacts/nodes/P5-REQ-001/attempt-1.md', reason: null },
      { taskId: 'P5-SPEC-001', title: '确认规格', status: 'COMPLETED', attemptNo: 1, artifact: 'artifacts/nodes/P5-SPEC-001/attempt-1.md', reason: null },
      { taskId: 'P5-DECOMP-001', title: '分解任务图', status: 'COMPLETED', attemptNo: 1, artifact: 'artifacts/nodes/P5-DECOMP-001/attempt-1.md', reason: null },
      { taskId: 'P5-EXEC-001', title: '模拟执行节点', status: 'FAILED', attemptNo: 1, artifact: 'artifacts/nodes/P5-EXEC-001/attempt-1.md', reason: 'AGENT_TIMEOUT：执行代理在约定时限内未返回结果' },
      { taskId: 'P5-LOG-001', title: '采集运行日志', status: 'WAITING', attemptNo: 0, artifact: null, reason: null },
      { taskId: 'P5-TRACE-001', title: '测试与追踪核对', status: 'PLANNED', attemptNo: 0, artifact: null, reason: null }
    ],
    logs: [
      { time: '2026-11-22T09:00:01.000Z', level: 'INFO', message: '节点 P5-REQ-001 执行成功' },
      { time: '2026-11-22T09:00:04.000Z', level: 'INFO', message: '节点 P5-SPEC-001 执行成功' },
      { time: '2026-11-22T09:00:07.000Z', level: 'INFO', message: '节点 P5-DECOMP-001 执行成功' },
      { time: '2026-11-22T09:00:12.000Z', level: 'ERROR', message: '节点 P5-EXEC-001 失败：AGENT_TIMEOUT' }
    ],
    artifacts: [
      { taskId: 'P5-REQ-001', attemptNo: 1, path: 'artifacts/nodes/P5-REQ-001/attempt-1.md', summary: '需求描述' },
      { taskId: 'P5-SPEC-001', attemptNo: 1, path: 'artifacts/nodes/P5-SPEC-001/attempt-1.md', summary: '已确认规格' },
      { taskId: 'P5-DECOMP-001', attemptNo: 1, path: 'artifacts/nodes/P5-DECOMP-001/attempt-1.md', summary: '任务图，6 个节点' },
      { taskId: 'P5-EXEC-001', attemptNo: 1, path: 'artifacts/nodes/P5-EXEC-001/attempt-1.md', summary: '失败产物，含错误摘要' }
    ],
    controls: [
      { id: 'pause', label: '暂停', hint: '暂停后不派发新节点' },
      { id: 'resume', label: '继续', hint: '继续后恢复调度' },
      { id: 'retry', label: '重试', hint: '在重试额度内重新执行失败节点' },
      { id: 'approve', label: '审批', hint: '人工审批待确认节点' },
      { id: 'rollback', label: '回退', hint: '回退到上一个检查点' }
    ],
    evidenceIndex: [
      { id: 'E-01', nodeId: 'P5-EXEC-001', attemptNo: 1, summary: '首次失败的错误摘要', ref: 'artifacts/evidence/E-01.json' },
      { id: 'E-02', nodeId: 'P5-EXEC-001', attemptNo: 2, summary: '重试成功产物', ref: 'artifacts/evidence/E-02.json' },
      { id: 'E-03', nodeId: 'P5-TRACE-001', attemptNo: 1, summary: '验证结论', ref: 'artifacts/evidence/E-03.json' }
    ],
    verificationReports: [
      {
        report_id: 'VR-P5-DEMO-001-EXEC-001-1',
        run_id: 'R-P5-DEMO-001',
        task_id: 'P5-EXEC-001',
        attempt_no: 1,
        status: 'FAILED',
        started_at: '2026-11-22T09:00:11.000Z',
        finished_at: '2026-11-22T09:00:12.000Z',
        duration_ms: 1000,
        checks: [
          {
            check_id: 'CHK-SYNTAX-1',
            name: '语法检查',
            kind: 'compile',
            status: 'PASSED',
            exit_code: 0,
            duration_ms: 320,
            log_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/logs/compile.log',
            summary: '语法检查通过',
            details: { command: 'python -m compileall' }
          },
          {
            check_id: 'CHK-RUNTIME-1',
            name: '执行检查',
            kind: 'command',
            status: 'FAILED',
            exit_code: 124,
            duration_ms: 600,
            log_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/logs/runtime.log',
            summary: '执行超时，未返回结果',
            details: { error_code: 'AGENT_TIMEOUT' }
          }
        ],
        tests: [
          {
            test_id: 'F-06',
            name: '超时后允许重试并保留现场',
            status: 'FAILED',
            duration_ms: 180,
            message: '执行代理超时',
            file: 'orchestrator/tests/test_sandbox_executor.py'
          }
        ],
        declared_test_ids: {
          'F-06': 'orchestrator/tests/test_sandbox_executor.py'
        },
        json_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/reports/verification.json',
        markdown_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/reports/verification.md',
        junit_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/reports/junit.xml',
        workspace_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1'
      },
      {
        report_id: 'VR-P5-DEMO-001-EXEC-001-2',
        run_id: 'R-P5-DEMO-001',
        task_id: 'P5-EXEC-001',
        attempt_no: 2,
        status: 'PASSED',
        started_at: '2026-11-22T09:05:00.000Z',
        finished_at: '2026-11-22T09:05:08.000Z',
        duration_ms: 8000,
        checks: [
          {
            check_id: 'CHK-SYNTAX-2',
            name: '语法检查',
            kind: 'compile',
            status: 'PASSED',
            exit_code: 0,
            duration_ms: 310,
            log_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/logs/compile.log',
            summary: '语法检查通过',
            details: { command: 'python -m compileall' }
          },
          {
            check_id: 'CHK-RUNTIME-2',
            name: '执行检查',
            kind: 'command',
            status: 'PASSED',
            exit_code: 0,
            duration_ms: 7600,
            log_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/logs/runtime.log',
            summary: '人工处理后重试成功',
            details: {}
          }
        ],
        tests: [
          {
            test_id: 'F-06',
            name: '超时后允许重试并保留现场',
            status: 'PASSED',
            duration_ms: 200,
            message: '',
            file: 'orchestrator/tests/test_sandbox_executor.py'
          },
          {
            test_id: 'F-10',
            name: '展示与导出质量结果',
            status: 'PASSED',
            duration_ms: 150,
            message: '',
            file: 'orchestrator/tests/test_report.py'
          }
        ],
        declared_test_ids: {
          'F-06': 'orchestrator/tests/test_sandbox_executor.py',
          'F-10': 'orchestrator/tests/test_report.py'
        },
        json_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/reports/verification.json',
        markdown_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/reports/verification.md',
        junit_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/reports/junit.xml',
        workspace_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2'
      }
    ]
  };

  var versionAuditMock = {
    mockNotice: '【Mock模拟数据｜等待后端接口】',
    runs: [
      { runId: 'R-P5-DEMO-001', templateVersion: 'TPL-SE-WORKFLOW@3.0', specVersion: 'DS-PRD-CODE-REVIEW@1.0-r1', status: 'RUNNING', startedAt: '2026-11-22T09:00:00.000Z', note: '当前运行' },
      { runId: 'R-P5-DEMO-000', templateVersion: 'TPL-SE-WORKFLOW@3.0', specVersion: 'DS-PRD-CODE-REVIEW@1.0-r0', status: 'COMPLETED', startedAt: '2026-11-20T10:00:00.000Z', note: '历史运行：聊天规格' },
      { runId: 'R-P5-DEMO-002', templateVersion: 'TPL-SE-WORKFLOW@3.0', specVersion: 'DS-PRD-CONTENT-COMMUNITY@1.0-r0', status: 'COMPLETED', startedAt: '2026-11-21T11:00:00.000Z', note: '历史运行：内容社区规格' }
    ],
    selectedRunId: 'R-P5-DEMO-001',
    attempts: [
      {
        attemptNo: 1,
        outcome: 'FAILED',
        startedAt: '2026-11-22T09:00:11.000Z',
        finishedAt: '2026-11-22T09:00:12.000Z',
        error: { code: 'AGENT_TIMEOUT', message: '执行代理超时，未返回结果' },
        result: null,
        evidenceRefs: ['E-01'],
        note: '首次失败：打开依赖图、日志与证据查看原因'
      },
      {
        attemptNo: 2,
        outcome: 'SUCCEEDED',
        startedAt: '2026-11-22T09:05:00.000Z',
        finishedAt: '2026-11-22T09:05:08.000Z',
        error: null,
        result: { summary: '人工处理后重试成功，生成执行产物' },
        evidenceRefs: ['E-02'],
        note: '重试新增尝试：可在追踪页按尝试编号查看'
      }
    ],
    gate: {
      decision: 'PASS',
      score: 92,
      checkedAt: '2026-11-22T09:10:00.000Z',
      note: '最终门禁结论：首次失败 + 重试成功 + 验证通过'
    },
    evidenceSearch: {
      query: 'AGENT_TIMEOUT',
      hits: [
        { id: 'E-01', runId: 'R-P5-DEMO-001', nodeId: 'P5-EXEC-001', attemptNo: 1, summary: '首次失败的错误摘要' },
        { id: 'LOG-04', runId: 'R-P5-DEMO-001', nodeId: 'P5-EXEC-001', attemptNo: 1, summary: '错误日志：AGENT_TIMEOUT' }
      ]
    }
  };

  var reviewEvents = [
    {
      event_id: 'R-P5-DEMO-001-000012', run_id: 'R-P5-DEMO-001', sequence: 12,
      event_type: 'REVIEW_STARTED', timestamp: '2026-11-22T09:10:00.000Z',
      task_id: 'P5-EXEC-001',
      payload: { session_id: 'RS-001', reviewer_ids: ['reviewer-qa', 'reviewer-arch', 'reviewer-pm'], attempt_no: 1 },
      state: { status: 'REVIEW' }, evidence_refs: [], operator: '系统', operation_result: 'STARTED'
    },
    {
      event_id: 'R-P5-DEMO-001-000013', run_id: 'R-P5-DEMO-001', sequence: 13,
      event_type: 'REVIEW_OPINION', timestamp: '2026-11-22T09:11:00.000Z',
      task_id: 'P5-EXEC-001',
      payload: {
        session_id: 'RS-001', reviewer_id: 'reviewer-qa',
        opinion: { decision: 'PASS', severity: 'INFO', reason: '证据齐全', confidence: 0.92, evidence_refs: ['E-02'], suggested_fix: '' }
      },
      state: { status: 'REVIEW' }, evidence_refs: ['E-02'], operator: 'reviewer-qa', operation_result: 'PASS'
    },
    {
      event_id: 'R-P5-DEMO-001-000014', run_id: 'R-P5-DEMO-001', sequence: 14,
      event_type: 'REVIEW_CONSENSUS', timestamp: '2026-11-22T09:12:00.000Z',
      task_id: 'P5-EXEC-001',
      payload: {
        session_id: 'RS-001',
        consensus: { decision: 'APPROVE', score: 92, votes: 3, dissent: [] }
      },
      state: { status: 'COMPLETED' }, evidence_refs: ['E-02'], operator: '系统', operation_result: 'APPROVED'
    },
    {
      event_id: 'R-P5-DEMO-001-000015', run_id: 'R-P5-DEMO-001', sequence: 15,
      event_type: 'CHECKPOINT_RESTORED', timestamp: '2026-11-22T09:13:00.000Z',
      task_id: 'P5-EXEC-001',
      payload: { checkpoint_id: 'CP-001', seed: 'restore-after-timeout' },
      state: { status: 'READY' }, evidence_refs: ['E-01'], operator: '演示操作员', operation_result: 'RESTORED'
    },
    {
      event_id: 'R-P5-DEMO-001-000016', run_id: 'R-P5-DEMO-001', sequence: 16,
      event_type: 'HUMAN_APPROVAL_RECORDED', timestamp: '2026-11-22T09:14:00.000Z',
      task_id: 'P5-EXEC-001',
      payload: { approval_id: 'HA-001', decision: 'APPROVE' },
      state: { status: 'COMPLETED' }, evidence_refs: [], operator: '演示操作员', operation_result: 'APPROVED'
    }
  ];

  var loopRounds = [
    {
      round_no: 1,
      runnable_task_ids: ['P5-REQ-001'],
      executed_task_ids: ['P5-REQ-001'],
      reviewed_task_ids: [],
      blocked_reasons: {}
    },
    {
      round_no: 2,
      runnable_task_ids: ['P5-SPEC-001'],
      executed_task_ids: ['P5-SPEC-001'],
      reviewed_task_ids: ['P5-SPEC-001'],
      blocked_reasons: {}
    },
    {
      round_no: 3,
      runnable_task_ids: ['P5-DECOMP-001'],
      executed_task_ids: ['P5-DECOMP-001'],
      reviewed_task_ids: [],
      blocked_reasons: {}
    },
    {
      round_no: 4,
      runnable_task_ids: ['P5-EXEC-001'],
      executed_task_ids: ['P5-EXEC-001', 'P5-EXEC-001'],
      reviewed_task_ids: ['P5-EXEC-001'],
      blocked_reasons: { 'P5-LOG-001': ['DEPENDENCY_NOT_COMPLETED:P5-EXEC-001'] }
    }
  ];

  var versionSnapshot = {
    run_id: 'R-P5-DEMO-001',
    template: { template_id: 'TPL-SE-WORKFLOW@3.0', version: '3.0', source_ref: 'docs/skeleton.md' },
    spec: { spec_id: 'DS-PRD-CODE-REVIEW@1.0-r1', version: '1.0-r1', source_ref: 'PRD-CODE-REVIEW@1.0-r1' },
    graph: { graph_id: 'G-P5-DEMO-001', version: '1.0', source_ref: 'P2 PM 节点' },
    artifacts: [
      { artifact_id: 'E-01', reference: 'artifacts/evidence/E-01.json', sha256: 'mock-sha-001' },
      { artifact_id: 'E-02', reference: 'artifacts/evidence/E-02.json', sha256: 'mock-sha-002' }
    ],
    captured_at: '2026-11-22T09:30:00.000Z'
  };

  var qualityHistory = [
    {
      sequence: 1, stage: 'plan', task_id: '', attempt_no: 0,
      created_at: '2026-11-22T08:50:00.000Z',
      assessment: { decision: 'PASS', score: 92, scores: { structure: 40, deliverables: 25, acceptance_criteria: 20, traceability: 7 }, issues: [], trace: [], passed: true },
      artifact_paths: [], criterion_results: {}, test_results: {}, verifier: '', generator: ''
    },
    {
      sequence: 2, stage: 'artifact', task_id: 'P5-EXEC-001', attempt_no: 1,
      created_at: '2026-11-22T09:00:12.000Z',
      assessment: { decision: 'RETURN_TO_P4', score: 62, scores: { artifact: 20, acceptance_criteria: 20, tests: 22 }, issues: [{ code: 'TEST_FAILED', message: '执行超时，测试未通过', task_id: 'P5-EXEC-001', details: {} }], trace: [], passed: false },
      artifact_paths: ['artifacts/nodes/P5-EXEC-001/attempt-1.md'],
      criterion_results: { '执行超时可重试': false },
      test_results: { 'F-06': false },
      verifier: 'reviewer-qa', generator: 'P4'
    },
    {
      sequence: 3, stage: 'artifact', task_id: 'P5-EXEC-001', attempt_no: 2,
      created_at: '2026-11-22T09:05:08.000Z',
      assessment: { decision: 'PASS', score: 90, scores: { artifact: 20, acceptance_criteria: 45, tests: 25 }, issues: [], trace: [], passed: true },
      artifact_paths: ['artifacts/nodes/P5-EXEC-001/attempt-2.md'],
      criterion_results: { '执行超时可重试': true },
      test_results: { 'F-06': true, 'F-10': true },
      verifier: 'reviewer-qa', generator: 'P4'
    }
  ];

  var attemptLedger = {
    schema: 'p4-attempts/v1',
    run_id: 'R-P5-DEMO-001',
    attempts: [
      {
        run_id: 'R-P5-DEMO-001', task_id: 'P5-EXEC-001', attempt_no: 1,
        status: 'FAILED', phase: 'execute', started_at: '2026-11-22T09:00:11.000Z',
        finished_at: '2026-11-22T09:00:12.000Z', duration_ms: 1000,
        input_refs: ['spec://DS-PRD-CODE-REVIEW@1.0-r1'],
        output_refs: ['artifacts/nodes/P5-EXEC-001/attempt-1.md'],
        log_refs: ['artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/logs/runtime.log'],
        report_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-1/reports/verification.md',
        verification_status: 'FAILED',
        error: { code: 'AGENT_TIMEOUT', message: '执行代理超时' },
        ai_calls: 1, retry_of: null
      },
      {
        run_id: 'R-P5-DEMO-001', task_id: 'P5-EXEC-001', attempt_no: 2,
        status: 'SUCCEEDED', phase: 'execute', started_at: '2026-11-22T09:05:00.000Z',
        finished_at: '2026-11-22T09:05:08.000Z', duration_ms: 8000,
        input_refs: ['spec://DS-PRD-CODE-REVIEW@1.0-r1', 'checkpoint://CP-001'],
        output_refs: ['artifacts/nodes/P5-EXEC-001/attempt-2.md'],
        log_refs: ['artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/logs/runtime.log'],
        report_ref: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/reports/verification.md',
        verification_status: 'PASSED',
        error: null,
        ai_calls: 2, retry_of: 1
      }
    ],
    tasks: {
      'P5-EXEC-001': {
        attempts: [1, 2], first_status: 'FAILED', final_status: 'SUCCEEDED', retried: true
      }
    },
    ai_calls: 3
  };

  var checkpoints = [
    {
      checkpoint_id: 'CP-001', run_id: 'R-P5-DEMO-001', task_id: 'P5-EXEC-001',
      created_at: '2026-11-22T09:04:00.000Z',
      seed_sources: [{ seed_id: 'S-001', source: '人工处理意见：缩短超时窗口并重试' }],
      note: '检查点恢复后重新执行'
    }
  ];

  var p6Artifacts = [
    { artifact_id: 'A-01', run_id: 'R-P5-DEMO-001', node_id: 'P5-EXEC-001', attempt_no: 1, reference: 'artifacts/nodes/P5-EXEC-001/attempt-1.md', kind: 'output', summary: '失败产物' },
    { artifact_id: 'A-02', run_id: 'R-P5-DEMO-001', node_id: 'P5-EXEC-001', attempt_no: 2, reference: 'artifacts/nodes/P5-EXEC-001/attempt-2.md', kind: 'output', summary: '重试成功产物' },
    { artifact_id: 'A-03', run_id: 'R-P5-DEMO-001', node_id: 'P5-EXEC-001', attempt_no: 2, reference: 'artifacts/runs/R-P5-DEMO-001/P5-EXEC-001/attempt-2/reports/verification.md', kind: 'verification', summary: '验证报告' }
  ];

  var p6Evidence = [
    { id: 'E-01', run_id: 'R-P5-DEMO-001', reference: 'artifacts/evidence/E-01.json', evidence_type: 'failure', summary: '首次失败的错误摘要' },
    { id: 'E-02', run_id: 'R-P5-DEMO-001', reference: 'artifacts/evidence/E-02.json', evidence_type: 'artifact', summary: '重试成功产物' },
    { id: 'LOG-04', run_id: 'R-P5-DEMO-001', reference: 'artifacts/runs/R-P5-DEMO-001/logs/run.log#4', evidence_type: 'log', summary: '错误日志：AGENT_TIMEOUT' }
  ];

  var proposalReviews = [
    {
      session_id: 'RS-001', reviewer_id: 'reviewer-qa',
      opinion: { decision: 'PASS', severity: 'INFO', reason: '验收条件完整', confidence: 0.9, evidence_refs: ['E-02'], suggested_fix: '' }
    },
    {
      session_id: 'RS-001', reviewer_id: 'reviewer-arch',
      opinion: { decision: 'PASS', severity: 'INFO', reason: '接口边界清晰', confidence: 0.88, evidence_refs: [], suggested_fix: '' }
    },
    {
      session_id: 'RS-001', reviewer_id: 'reviewer-pm',
      opinion: { decision: 'PASS', severity: 'INFO', reason: '任务图可调度', confidence: 0.94, evidence_refs: ['E-02'], suggested_fix: '' }
    }
  ];

  var critiques = [
    {
      critique_id: 'C-01-01', author_role: 'architect', target_role: 'pm', severity: 'HIGH',
      concern: '范围与模块边界未对齐', reason: '缺少明确的模块边界会让后续设计无法验收',
      suggested_fix: '补充模块边界与输入输出契约', source_refs: ['proposal:pm', 'proposal:architect']
    },
    {
      critique_id: 'C-01-02', author_role: 'tester', target_role: 'pm', severity: 'HIGH',
      concern: '验收条件不可验证', reason: '范围描述缺少可判定的验收条件',
      suggested_fix: '为每条范围补充可验证的验收条件', source_refs: ['proposal:pm', 'proposal:tester']
    },
    {
      critique_id: 'C-01-03', author_role: 'developer', target_role: 'architect', severity: 'MEDIUM',
      concern: '实现依赖未明确', reason: '接口依赖与执行顺序尚未写清',
      suggested_fix: '明确依赖顺序与失败时的回退路径', source_refs: ['proposal:architect', 'proposal:developer']
    },
    {
      critique_id: 'C-01-04', author_role: 'ux', target_role: 'developer', severity: 'MEDIUM',
      concern: '异常状态不可见', reason: '缺少暂停、失败和审批时的页面反馈',
      suggested_fix: '补充异常状态与人工操作反馈', source_refs: ['proposal:developer', 'proposal:ux']
    },
    {
      critique_id: 'C-01-05', author_role: 'pm', target_role: 'tester', severity: 'LOW',
      concern: '边界用例缺少优先级', reason: '边界用例较多时需要先排序',
      suggested_fix: '按核心路径优先排序边界用例', source_refs: ['proposal:tester', 'proposal:pm']
    }
  ];

  var taskMetadata = {
    'P5-REQ-001': {
      acceptance_criteria: ['需求编号可追溯'], requirement_ids: ['F-01'], acceptance_ids: ['AC-F01-01'],
      test_ids: ['test_task_graph.py'], source_refs: ['F-01 需求基线'], wbs_id: 'W1.1', source_stage_id: 'STAGE-REQ'
    },
    'P5-SPEC-001': {
      acceptance_criteria: ['缺少追踪字段时返回结构化原因'], requirement_ids: ['F-05'], acceptance_ids: ['AC-F05-01'],
      test_ids: ['test_missing_fields_and_test_links_are_rejected'], source_refs: ['F-05 需求基线'], wbs_id: 'W1.2', source_stage_id: 'STAGE-SPEC'
    },
    'P5-DECOMP-001': {
      acceptance_criteria: ['节点编号唯一', '依赖图无环'], requirement_ids: ['F-01', 'F-10'], acceptance_ids: ['AC-F01-01'],
      test_ids: ['test_task_graph.py'], source_refs: ['Design Spec 1.0-r1'], wbs_id: 'W2.1', source_stage_id: 'STAGE-DECOMP'
    },
    'P5-EXEC-001': {
      acceptance_criteria: ['执行超时可重试'], requirement_ids: ['F-06'], acceptance_ids: [],
      test_ids: ['test_sandbox_executor.py'], source_refs: ['F-06 需求基线'], wbs_id: 'W3.1', source_stage_id: 'STAGE-EXEC'
    },
    'P5-LOG-001': {
      acceptance_criteria: ['事件按 sequence 连续'], requirement_ids: ['F-10'], acceptance_ids: ['AC-F10-01'],
      test_ids: ['test_report.py'], source_refs: ['F-10 需求基线'], wbs_id: 'W3.2', source_stage_id: 'STAGE-LOG'
    },
    'P5-TRACE-001': {
      acceptance_criteria: ['需求、任务、测试双向可追踪'], requirement_ids: ['F-10'], acceptance_ids: ['AC-F10-01'],
      test_ids: ['test_quality_gate.py'], source_refs: ['F-10 需求基线'], wbs_id: 'W3.3', source_stage_id: 'STAGE-TRACE'
    }
  };

  var decompositionResult = {
    spec_id: 'DS-PRD-CODE-REVIEW@1.0-r1',
    mode: 'mock',
    graph_id: taskGraph.graph_id,
    graph_version: taskGraph.version,
    ordered_task_ids: scheduleResult.ordered_task_ids,
    tasks: taskGraph.tasks.map(function (task) {
      return {
        task_id: task.task_id,
        title: task.title,
        role: task.role,
        status: task.status,
        dependencies: task.dependencies,
        priority: task.priority,
        deliverable: task.deliverable,
        skip_condition: task.skip_condition,
        planning: taskMetadata[task.task_id]
      };
    }),
    task_metadata: taskMetadata,
    validation: validationResult
  };

  var acceptanceProposalResult = {
    status: 'PROPOSED',
    reviewer: 'p3-quality',
    proposals: [
      {
        requirement_id: 'F-01',
        normal_case: '输入合法需求后生成稳定 graph_id 与 version',
        boundary_case: '任务数组为空时仍返回合法 TaskGraph',
        failure_case: '重复 task_id 时返回 TASK_GRAPH_INVALID'
      },
      {
        requirement_id: 'F-05',
        normal_case: '规格包含全部追踪字段时通过确认',
        boundary_case: '可选字段为空时使用契约默认值',
        failure_case: '缺少 requirement_ids 时返回结构化问题'
      },
      {
        requirement_id: 'F-06',
        normal_case: '执行代理在时限内返回可验证产物',
        boundary_case: '空产物时返回 SKIPPED 或人工处理入口',
        failure_case: '超时返回 AGENT_TIMEOUT 并保留现场'
      },
      {
        requirement_id: 'F-10',
        normal_case: '事件 sequence 连续且可按 run_id 回查',
        boundary_case: '无事件时返回空时间线',
        failure_case: 'sequence 跳号时返回追踪不一致问题'
      }
    ],
    questions: ['是否需要对 feature.social=false 的跳过任务补充审批记录？']
  };

  var mock = deepFreeze({
    TASK_GRAPH: taskGraph,
    SCHEDULE_RESULT: scheduleResult,
    VALIDATION_RESULT: validationResult,
    RUN_RECORD: runRecord,
    RUNTIME_EVENTS: runtimeEvents,
    MERMAID_SOURCE: mermaidSource,
    QUALITY_RESULT: qualityResult,
    QUALITY_TRACE_MATRIX: qualityTraceMatrix,
    ERROR_SNAPSHOT: errorSnapshot,
    runMetaMock: runMetaMock,
    agentRoleOverviewMock: agentRoleOverviewMock,
    requirementSpecMock: requirementSpecMock,
    designReviewMock: designReviewMock,
    executionConsoleMock: executionConsoleMock,
    versionAuditMock: versionAuditMock,
    REVIEW_EVENTS: reviewEvents,
    LOOP_ROUNDS: loopRounds,
    VERSION_SNAPSHOT: versionSnapshot,
    QUALITY_HISTORY: qualityHistory,
    ATTEMPT_LEDGER: attemptLedger,
    CHECKPOINTS: checkpoints,
    P6_ARTIFACTS: p6Artifacts,
    P6_EVIDENCE: p6Evidence,
    PROPOSAL_REVIEWS: proposalReviews,
    CRITIQUES: critiques,
    DECOMPOSITION_RESULT: decompositionResult,
    ACCEPTANCE_PROPOSAL_RESULT: acceptanceProposalResult
  });

  global.P5Mock = mock;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = mock;
  }
})(typeof window !== 'undefined' ? window : globalThis);
