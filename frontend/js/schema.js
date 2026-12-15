/**
 * P5-01 冻结展示字段清单
 *
 * 来源（只读引用，未修改）：
 *   orchestrator/contracts/data-contracts.md
 *   orchestrator/contracts/interface-contracts.md
 *   orchestrator/contracts/state-machine.md
 *   orchestrator/contracts/task-graph.md
 *   orchestrator/contracts/error-codes.md
 *   orchestrator/core/{task_graph,events,run_records}.py
 *   orchestrator/core/task_graph.py（TaskNode.skip_condition）
 *   orchestrator/decomposer/planning.py（WbsNode / TraceRow / HandoffSignoff）
 *   orchestrator/decomposer/requirement.py（Critique）
 *   orchestrator/decomposer/decomposer.py（DecompositionResult / TaskPlanningMetadata）
 *   orchestrator/quality/{gate,review}.py（Assessment / ArtifactReview）
 *   P3_Quality_Gate_Assignment3_Latest/orchestrator/quality/agent.py（propose_acceptances）
 *   orchestrator/sandbox/verifier.py（VerificationReport / CheckResult / TestCaseResult）
 *
 * 约定：
 *   CONTRACT_FIELDS 与 ENUMS 严格来自上方所列后端契约，不新增契约外字段。
 *   DISPLAY 仅是本层展示约定（颜色/中文标签），不写入任何契约数据对象。
 *   后续 P5-02~P5-07 的页面与模拟数据必须以此文件为唯一字段来源。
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

  var CONTRACT_FIELDS = {
    TaskNode: [
      { name: 'task_id', type: 'string', required: true, note: '全局唯一稳定编号' },
      { name: 'title', type: 'string', required: true, note: '任务标题' },
      { name: 'role', type: 'string', required: true, note: '责任角色' },
      { name: 'status', type: 'TaskStatus', required: true, note: '当前状态' },
      { name: 'dependencies', type: 'string[]', required: true, note: '前置任务编号，默认空数组' },
      { name: 'priority', type: 'int', required: true, note: '数值越小越优先，默认 100' },
      { name: 'deliverable', type: 'string', required: false, note: '预期产物' },
      { name: 'skip_condition', type: 'string', required: false, note: '可选机器条件键，由执行控制器 skip_evaluator 判定' }
    ],
    TaskGraph: [
      { name: 'graph_id', type: 'string', required: true, note: '任务图稳定编号' },
      { name: 'version', type: 'string', required: true, note: '契约/图版本' },
      { name: 'tasks', type: 'TaskNode[]', required: true, note: '任务数组，允许为空数组' }
    ],
    ValidationIssue: [
      { name: 'code', type: 'string', required: true, note: '机器可读问题码' },
      { name: 'message', type: 'string', required: true, note: '可读原因' },
      { name: 'task_id', type: 'string|null', required: false, note: '关联任务' },
      { name: 'details', type: 'object', required: true, note: '附加细节' }
    ],
    ValidationResult: [
      { name: 'valid', type: 'bool', required: true, note: '是否通过' },
      { name: 'issues', type: 'ValidationIssue[]', required: true, note: '结构化问题列表' }
    ],
    ScheduleResult: [
      { name: 'ordered_task_ids', type: 'string[]', required: true, note: '稳定拓扑顺序' },
      { name: 'runnable_task_ids', type: 'string[]', required: true, note: '已按优先级与稳定顺序排序' },
      { name: 'blocked_reasons', type: 'object', required: true, note: 'task_id -> 阻塞原因码数组' }
    ],
    RuntimeEvent: [
      { name: 'event_id', type: 'string', required: true, note: '{run_id}-{sequence:06d}' },
      { name: 'run_id', type: 'string', required: true, note: '所属运行' },
      { name: 'sequence', type: 'int', required: true, note: '运行内从 1 开始连续递增' },
      { name: 'event_type', type: 'EventType', required: true, note: '事件类型' },
      { name: 'timestamp', type: 'ISO 8601 string', required: true, note: 'UTC 时间' },
      { name: 'task_id', type: 'string|null', required: true, note: '关联任务，可为空' },
      { name: 'payload', type: 'object', required: true, note: '事件附加数据' },
      { name: 'state', type: 'object', required: false, note: '事件时状态快照' },
      { name: 'evidence_refs', type: 'string[]', required: false, note: '证据引用' },
      { name: 'operator', type: 'string|null', required: false, note: '人工操作者' },
      { name: 'operation_result', type: 'string|null', required: false, note: '人工操作结果' }
    ],
    RunRecord: [
      { name: 'run_id', type: 'string', required: true, note: '运行编号' },
      { name: 'graph_id', type: 'string', required: true, note: '图编号' },
      { name: 'graph_version', type: 'string', required: true, note: '图版本' },
      { name: 'status', type: 'RunOutcome', required: true, note: '运行状态' },
      { name: 'created_at', type: 'ISO 8601 string', required: true, note: '创建时间' },
      { name: 'finished_at', type: 'ISO 8601 string|null', required: true, note: '结束时间' },
      { name: 'node_runs', type: 'NodeRunRecord[]', required: true, note: '不可变节点尝试快照' }
    ],
    NodeRunRecord: [
      { name: 'run_id', type: 'string', required: true, note: '所属运行' },
      { name: 'task_id', type: 'string', required: true, note: '任务' },
      { name: 'attempt_no', type: 'int', required: true, note: '同任务内从 1 开始' },
      { name: 'input_snapshot', type: 'object', required: true, note: '启动时输入快照' },
      { name: 'started_at', type: 'ISO 8601 string', required: true, note: '开始时间' },
      { name: 'outcome', type: 'NodeOutcome|null', required: true, note: '未结束为 null' },
      { name: 'finished_at', type: 'ISO 8601 string|null', required: true, note: '结束时间' },
      { name: 'result', type: 'object|null', required: true, note: '成功结果摘要' },
      { name: 'error', type: 'object|null', required: true, note: '失败结构化原因' }
      ],
    HandoffSignoff: [
      { name: 'handoff_id', type: 'string', required: true, note: 'P2 PM 签收编号' },
      { name: 'design_id', type: 'string', required: true, note: 'Design Spec 编号' },
      { name: 'design_version', type: 'string', required: true, note: '设计版本' },
      { name: 'acknowledged_by', type: 'string', required: true, note: '签收方' },
      { name: 'requirement_ids', type: 'string[]', required: true, note: '原需求编号' },
      { name: 'acceptance_ids', type: 'string[]', required: true, note: '原验收编号' },
      { name: 'comment', type: 'string', required: false, note: '签收说明' }
    ],
    WbsNode: [
      { name: 'wbs_id', type: 'string', required: true, note: '分层 WBS 编号' },
      { name: 'title', type: 'string', required: true, note: '节点标题' },
      { name: 'level', type: 'int', required: true, note: '层级' },
      { name: 'node_type', type: 'string', required: true, note: '阶段/工作包/任务' },
      { name: 'parent_id', type: 'string', required: true, note: '父节点编号' },
      { name: 'owner_role', type: 'string', required: true, note: '负责角色' },
      { name: 'deliverable', type: 'string', required: true, note: '交付物' },
      { name: 'task_id', type: 'string', required: true, note: '关联任务编号' },
      { name: 'requirement_ids', type: 'string[]', required: true, note: '需求编号' },
      { name: 'acceptance_ids', type: 'string[]', required: true, note: '验收编号' },
      { name: 'test_ids', type: 'string[]', required: true, note: '测试编号' },
      { name: 'acceptance_criteria', type: 'string[]', required: true, note: '验收条件' },
      { name: 'source_refs', type: 'string[]', required: true, note: '来源引用' }
    ],
    TraceRow: [
      { name: 'requirement_id', type: 'string', required: true, note: '需求编号' },
      { name: 'title', type: 'string', required: true, note: '需求标题' },
      { name: 'task_ids', type: 'string[]', required: true, note: '关联任务编号' },
      { name: 'acceptance_ids', type: 'string[]', required: true, note: '验收编号' },
      { name: 'test_ids', type: 'string[]', required: true, note: '测试编号' },
      { name: 'source_refs', type: 'string[]', required: true, note: '来源引用' }
    ],
    Assessment: [
      { name: 'decision', type: 'string', required: true, note: 'PASS / RETURN_TO_P2 / RETURN_TO_P4 / MANUAL_REVIEW' },
      { name: 'score', type: 'int', required: true, note: '总分' },
      { name: 'scores', type: 'object', required: true, note: '结构/交付物/验收条件/追踪或产物/验收/测试分项' },
      { name: 'issues', type: 'ValidationIssue[]', required: true, note: '结构化问题' },
      { name: 'trace', type: 'object[]', required: true, note: '需求→任务→测试追踪行' },
      { name: 'passed', type: 'bool', required: true, note: 'decision === PASS' }
    ],
    ArtifactReview: [
      { name: 'task', type: 'TaskNode', required: true, note: '被评审任务' },
      { name: 'assessment', type: 'Assessment', required: true, note: '产物评审结论' },
      { name: 'transition', type: 'string|null', required: true, note: 'APPROVE / REQUEST_CHANGES / null' }
    ],
    CheckResult: [
      { name: 'check_id', type: 'string', required: true, note: '检查编号' },
      { name: 'name', type: 'string', required: true, note: '检查名称' },
      { name: 'kind', type: 'string', required: true, note: 'compile / command / test' },
      { name: 'status', type: 'string', required: true, note: 'PASSED / FAILED / SKIPPED' },
      { name: 'exit_code', type: 'int', required: true, note: '退出码' },
      { name: 'duration_ms', type: 'int', required: true, note: '耗时毫秒' },
      { name: 'log_ref', type: 'string', required: true, note: '日志引用' },
      { name: 'summary', type: 'string', required: true, note: '结论摘要' },
      { name: 'details', type: 'object', required: true, note: '附加细节' }
    ],
    TestCaseResult: [
      { name: 'test_id', type: 'string', required: true, note: '测试编号' },
      { name: 'name', type: 'string', required: true, note: '用例名称' },
      { name: 'status', type: 'string', required: true, note: 'PASSED / FAILED / ERROR / SKIPPED' },
      { name: 'duration_ms', type: 'int', required: true, note: '耗时毫秒' },
      { name: 'message', type: 'string', required: true, note: '失败信息' },
      { name: 'file', type: 'string', required: true, note: '测试文件' }
    ],
    VerificationReport: [
      { name: 'report_id', type: 'string', required: true, note: '验证报告编号' },
      { name: 'run_id', type: 'string', required: true, note: '所属运行' },
      { name: 'task_id', type: 'string', required: true, note: '任务编号' },
      { name: 'attempt_no', type: 'int', required: true, note: '尝试编号' },
      { name: 'status', type: 'string', required: true, note: 'PASSED / FAILED' },
      { name: 'started_at', type: 'ISO 8601 string', required: true, note: '开始时间' },
      { name: 'finished_at', type: 'ISO 8601 string', required: true, note: '结束时间' },
      { name: 'duration_ms', type: 'int', required: true, note: '耗时毫秒' },
      { name: 'checks', type: 'CheckResult[]', required: true, note: '检查结论' },
      { name: 'tests', type: 'TestCaseResult[]', required: true, note: '用例结果' },
      { name: 'declared_test_ids', type: 'object', required: true, note: '测试编号→文件映射' },
      { name: 'json_ref', type: 'string', required: true, note: '机器可读报告引用' },
      { name: 'markdown_ref', type: 'string', required: true, note: '人读报告引用' },
      { name: 'junit_ref', type: 'string|null', required: true, note: 'JUnit XML 引用' },
      { name: 'workspace_ref', type: 'string', required: true, note: '隔离工作区引用' }
    ],
    Critique: [
      { name: 'critique_id', type: 'string', required: true, note: '交叉质疑编号' },
      { name: 'author_role', type: 'string', required: true, note: '提出质疑的角色' },
      { name: 'target_role', type: 'string', required: true, note: '被质疑的角色' },
      { name: 'severity', type: 'string', required: true, note: 'HIGH / MEDIUM / LOW' },
      { name: 'concern', type: 'string', required: true, note: '关注点' },
      { name: 'reason', type: 'string', required: true, note: '质疑原因' },
      { name: 'suggested_fix', type: 'string', required: true, note: '建议修复' },
      { name: 'source_refs', type: 'string[]', required: true, note: '来源引用' }
    ],
    TaskPlanningMetadata: [
      { name: 'acceptance_criteria', type: 'string[]', required: true, note: '验收条件' },
      { name: 'requirement_ids', type: 'string[]', required: true, note: '需求编号' },
      { name: 'acceptance_ids', type: 'string[]', required: true, note: '验收编号' },
      { name: 'test_ids', type: 'string[]', required: true, note: '测试编号' },
      { name: 'source_refs', type: 'string[]', required: true, note: '来源引用' },
      { name: 'wbs_id', type: 'string', required: true, note: '关联 WBS 编号' },
      { name: 'source_stage_id', type: 'string', required: true, note: '来源规格阶段编号' }
    ],
    DecompositionResult: [
      { name: 'spec_id', type: 'string', required: true, note: '规格编号' },
      { name: 'mode', type: 'string', required: true, note: '模型网关路由模式：mock / real' },
      { name: 'graph_id', type: 'string', required: true, note: '任务图编号' },
      { name: 'graph_version', type: 'string', required: true, note: '任务图版本' },
      { name: 'ordered_task_ids', type: 'string[]', required: true, note: '稳定拓扑顺序' },
      { name: 'tasks', type: 'object[]', required: true, note: '序列化任务列表，含 planning 元数据' },
      { name: 'task_metadata', type: 'object', required: true, note: 'task_id -> TaskPlanningMetadata' },
      { name: 'validation', type: 'ValidationResult', required: true, note: '任务图校验结果' }
    ],
    AcceptanceProposal: [
      { name: 'requirement_id', type: 'string', required: true, note: '需求编号' },
      { name: 'normal_case', type: 'string', required: true, note: '正常路径验收建议' },
      { name: 'boundary_case', type: 'string', required: true, note: '边界情况验收建议' },
      { name: 'failure_case', type: 'string', required: true, note: '异常情况验收建议' }
    ],
    AcceptanceProposalResult: [
      { name: 'status', type: 'string', required: true, note: 'propose_acceptances 返回状态，固定 PROPOSED' },
      { name: 'reviewer', type: 'string', required: true, note: '提案角色，固定 p3-quality' },
      { name: 'proposals', type: 'AcceptanceProposal[]', required: true, note: '验收条件候选清单' },
      { name: 'questions', type: 'string[]', required: true, note: '待澄清问题' }
    ]
  };

  var ENUMS = {
    TASK_STATUS: [
      'PLANNED', 'WAITING', 'READY', 'RUNNING', 'REVIEW',
      'COMPLETED', 'FAILED', 'PAUSED', 'CANCELLED'
    ],
    NORMAL_STATUS_ORDER: [
      'PLANNED', 'WAITING', 'READY', 'RUNNING', 'REVIEW', 'COMPLETED'
    ],
    TERMINAL_STATUS: ['COMPLETED', 'CANCELLED'],
    TRANSITION_EVENTS: [
      'QUEUE', 'MARK_READY', 'START', 'SUBMIT_REVIEW', 'APPROVE',
      'FAIL', 'RETRY', 'REQUEST_CHANGES', 'PAUSE', 'RESUME', 'CANCEL'
    ],
    TRANSITIONS: [
      { from: 'PLANNED', event: 'QUEUE', to: 'WAITING' },
      { from: 'WAITING', event: 'MARK_READY', to: 'READY' },
      { from: 'READY', event: 'START', to: 'RUNNING' },
      { from: 'RUNNING', event: 'SUBMIT_REVIEW', to: 'REVIEW' },
      { from: 'REVIEW', event: 'APPROVE', to: 'COMPLETED' },
      { from: 'RUNNING', event: 'FAIL', to: 'FAILED' },
      { from: 'FAILED', event: 'RETRY', to: 'READY' },
      { from: 'REVIEW', event: 'REQUEST_CHANGES', to: 'READY' },
      { from: 'WAITING', event: 'PAUSE', to: 'PAUSED' },
      { from: 'READY', event: 'PAUSE', to: 'PAUSED' },
      { from: 'RUNNING', event: 'PAUSE', to: 'PAUSED' },
      { from: 'PAUSED', event: 'RESUME', to: 'READY' },
      { from: 'PLANNED', event: 'CANCEL', to: 'CANCELLED' },
      { from: 'WAITING', event: 'CANCEL', to: 'CANCELLED' },
      { from: 'READY', event: 'CANCEL', to: 'CANCELLED' },
      { from: 'RUNNING', event: 'CANCEL', to: 'CANCELLED' },
      { from: 'REVIEW', event: 'CANCEL', to: 'CANCELLED' },
      { from: 'FAILED', event: 'CANCEL', to: 'CANCELLED' },
      { from: 'PAUSED', event: 'CANCEL', to: 'CANCELLED' }
    ],
    EVENT_TYPES: [
      'RUN_STARTED', 'RUN_COMPLETED', 'RUN_FAILED', 'RUN_CANCELLED',
      'NODE_STARTED', 'NODE_FINISHED', 'TASK_TRANSITION',
      'REVIEW_STARTED', 'REVIEW_OPINION', 'REVIEW_CONSENSUS',
      'CHECKPOINT_RESTORED', 'HUMAN_APPROVAL_RECORDED'
    ],
    RUN_OUTCOMES: ['RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED'],
    NODE_OUTCOMES: ['SUCCEEDED', 'FAILED', 'CANCELLED'],
    BLOCKED_REASONS: ['STATUS_NOT_READY', 'DEPENDENCY_NOT_COMPLETED'],
    ERROR_CODES: [
      'TASK_GRAPH_INVALID', 'INVALID_TASK_TRANSITION', 'DUPLICATE_TASK_ID',
      'UNKNOWN_DEPENDENCY', 'SELF_DEPENDENCY', 'CYCLIC_DEPENDENCY',
      'EMPTY_TASK_ID', 'EMPTY_TASK_TITLE', 'EMPTY_TASK_ROLE',
      'DUPLICATE_RUN_ID', 'RUN_NOT_FOUND', 'RUN_ALREADY_FINISHED',
      'RUN_HAS_ACTIVE_NODES', 'NODE_RUN_NOT_FOUND', 'NODE_ALREADY_FINISHED'
    ]
  };

  var DISPLAY = {
    TASK_STATUS_LABELS: {
      PLANNED: '待规划', WAITING: '待就绪', READY: '就绪', RUNNING: '执行中',
      REVIEW: '待审核', COMPLETED: '已完成', FAILED: '失败',
      PAUSED: '已暂停', CANCELLED: '已取消'
    },
    TASK_STATUS_COLORS: {
      PLANNED: '#94a3b8', WAITING: '#64748b', READY: '#38bdf8', RUNNING: '#f59e0b',
      REVIEW: '#a78bfa', COMPLETED: '#22c55e', FAILED: '#ef4444',
      PAUSED: '#eab308', CANCELLED: '#6b7280'
    },
    EVENT_TYPE_LABELS: {
      RUN_STARTED: '运行开始', RUN_COMPLETED: '运行完成', RUN_FAILED: '运行失败',
      RUN_CANCELLED: '运行取消', NODE_STARTED: '节点开始', NODE_FINISHED: '节点结束',
      TASK_TRANSITION: '任务迁移', REVIEW_STARTED: '评审开始',
      REVIEW_OPINION: '评审意见', REVIEW_CONSENSUS: '评审共识',
      CHECKPOINT_RESTORED: '检查点恢复', HUMAN_APPROVAL_RECORDED: '人工审批记录'
    },
    BLOCKED_REASON_LABELS: {
      STATUS_NOT_READY: '状态未就绪',
      DEPENDENCY_NOT_COMPLETED: '依赖未完成'
    },
    ERROR_CODE_LABELS: {
      TASK_GRAPH_INVALID: '任务图非法',
      INVALID_TASK_TRANSITION: '状态迁移非法',
      DUPLICATE_TASK_ID: '任务编号重复',
      UNKNOWN_DEPENDENCY: '依赖不存在',
      SELF_DEPENDENCY: '自依赖',
      CYCLIC_DEPENDENCY: '依赖成环',
      EMPTY_TASK_ID: '任务编号为空',
      EMPTY_TASK_TITLE: '任务标题为空',
      EMPTY_TASK_ROLE: '责任角色为空',
      DUPLICATE_RUN_ID: '运行编号重复',
      RUN_NOT_FOUND: '运行不存在',
      RUN_ALREADY_FINISHED: '运行已结束',
      RUN_HAS_ACTIVE_NODES: '仍有活跃节点',
      NODE_RUN_NOT_FOUND: '节点记录不存在',
      NODE_ALREADY_FINISHED: '节点已结束'
    },
    ERROR_CODE_ICONS: {
      TASK_GRAPH_INVALID: '#',
      INVALID_TASK_TRANSITION: '↻',
      DUPLICATE_TASK_ID: '=',
      UNKNOWN_DEPENDENCY: '?',
      SELF_DEPENDENCY: '↺',
      CYCLIC_DEPENDENCY: '∞',
      EMPTY_TASK_ID: '!',
      EMPTY_TASK_TITLE: '!',
      EMPTY_TASK_ROLE: '!',
      DUPLICATE_RUN_ID: '=',
      RUN_NOT_FOUND: '?',
      RUN_ALREADY_FINISHED: '✓',
      RUN_HAS_ACTIVE_NODES: '!',
      NODE_RUN_NOT_FOUND: '?',
      NODE_ALREADY_FINISHED: '✓'
    },
    ERROR_DETAIL_WHITELIST: [
      'cycle_task_ids', 'task_id', 'missing_dependency_id',
      'has_partial_spec', 'has_partial_tasks', 'first_failure_log'
    ],
    SNAPSHOT_HIDDEN_KEYS: ['spec_raw', 'workflow_input', 'timestamp', 'stack', 'traceback']
  };

  var schema = deepFreeze({
    version: 'v1.0',
    source: {
      fields: 'orchestrator/contracts/data-contracts.md',
      interfaces: 'orchestrator/contracts/interface-contracts.md',
      states: 'orchestrator/contracts/state-machine.md',
      graph: 'orchestrator/contracts/task-graph.md',
      errors: 'orchestrator/contracts/error-codes.md'
    },
    CONTRACT_FIELDS: CONTRACT_FIELDS,
    ENUMS: ENUMS,
    DISPLAY: DISPLAY
  });

  global.P5Schema = schema;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = schema;
  }
})(typeof window !== 'undefined' ? window : globalThis);
