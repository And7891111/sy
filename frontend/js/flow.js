/**
 * 前端任务上下文状态层
 *
 * 复用仓库现有素材：
 * - RunRecord 的 template_id / template_version / run_id 字段
 * - docs/project-flow.md 的 P1-P6 阶段链
 * - frontend/mock/data.js 的历史运行与任务节点样例
 * 任务对象、taskId 与流程模板选项为前端本地生成；后端当前没有 task 级接口。
 */
(function (global) {
  'use strict';

  var STORAGE_KEY = 'p5-task-flow-state-v2';
  var LEGACY_KEY = 'p5-flow-state-v1';
  var LEGACY_TASK_IDS = Object.freeze([
    'TASK-MX2V5AF0-1JZE',
    'TASK-MX2VMKNO-14V4',
    'TASK-MX2WTSNA-DHFQ',
    'TASK-MX2W5RIX-DHFQ',
    'TASK-MIGRATED-001'
  ]);
  var LEGACY_CREATED_BEFORE = '2026-12-01';
  var doc = global.document;
  var mock = global.P5Mock || (
    typeof require !== 'undefined' ? require('../mock/data.js') : null
  );
  var selectedNodeId = null;
  var selectedRunId = null;
  var externalNodeRecords = [];
  var externalRuns = [];
  var externalRunDetail = null;
  var externalRunDetailId = null;
  var eventSource = null;

  var TEMPLATES = [
    {
      templateId: 'TPL-SE-WORKFLOW', templateVersion: '3.0',
      label: '标准软件工程流程',
      description: '需求讨论 → Design Spec → 任务图 → 试运行锁定 → 编排执行 → 质量门禁 → 审计',
      source: 'docs/project-flow.md · orchestrator/decomposer/service.py'
    },
    {
      templateId: 'TPL-CHAT-WORKFLOW', templateVersion: '3.0',
      label: '聊天助手工作流',
      description: '标准流程 + 会话状态、安全复核与对话验收',
      source: 'orchestrator/decomposer/samples/spec-chat-001.json'
    },
    {
      templateId: 'TPL-CONTENT-COMMUNITY-WORKFLOW', templateVersion: '3.0',
      label: '内容社区工作流',
      description: '标准流程 + 素材校验、并行审核、发布与仲裁',
      source: 'orchestrator/decomposer/samples/spec-content-community-001.json'
    },
    {
      templateId: 'TPL-CAMPUS-REGISTRATION', templateVersion: '3.0',
      label: '校园报名容量验收', description: '容量、防重复和满员边界的功能测试',
      source: 'p6/acceptance_suite.py'
    }
  ];

  function emptyState() {
    return { version: 2, tasks: [], currentTaskId: null };
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function now() {
    return new Date().toISOString();
  }

  function hash(text) {
    var h = 2166136261;
    for (var i = 0; i < text.length; i++) {
      h ^= text.charCodeAt(i);
      h = (h * 16777619) >>> 0;
    }
    return h.toString(36).toUpperCase();
  }

  function readStorage(key) {
    try {
      if (global.localStorage) return global.localStorage.getItem(key);
    } catch (error) {
      return null;
    }
    return null;
  }

  function writeStorage(serialized) {
    try {
      if (global.localStorage) global.localStorage.setItem(STORAGE_KEY, serialized);
    } catch (error) {
      return;
    }
  }

  function parseTemplateVersion(value) {
    var text = String(value || '');
    var at = text.indexOf('@');
    if (at < 0) return { templateId: text || 'TPL-SE-WORKFLOW', templateVersion: '3.0' };
    return { templateId: text.slice(0, at), templateVersion: text.slice(at + 1) };
  }

  function seedTasks() {
    return [];
  }

  function isLegacyTask(task) {
    var id = String((task && task.taskId) || '');
    var createdAt = String((task && task.createdAt) || '');
    if (id.indexOf('TASK-SEED-') === 0 || LEGACY_TASK_IDS.indexOf(id) >= 0) return true;
    return !!createdAt && createdAt.slice(0, 10) < LEGACY_CREATED_BEFORE;
  }

  function migrateV1(old) {
    return emptyState();
  }

  function load() {
    var raw = readStorage(STORAGE_KEY);
    if (raw) {
      try {
        var parsed = JSON.parse(raw);
        if (parsed && parsed.version === 2 && Array.isArray(parsed.tasks)) {
          var kept = parsed.tasks.filter(function (task) {
            return !isLegacyTask(task);
          });
          if (kept.length !== parsed.tasks.length) {
            parsed.tasks = kept;
            if (!kept.some(function (task) { return task.taskId === parsed.currentTaskId; })) {
              parsed.currentTaskId = null;
            }
            writeStorage(JSON.stringify(parsed));
          }
          return parsed;
        }
      } catch (error) {
        return emptyState();
      }
    }
    var legacy = readStorage(LEGACY_KEY);
    if (legacy) {
      try {
        var old = JSON.parse(legacy);
        if (old && old.version === 1) return migrateV1(old);
      } catch (error) {
        return emptyState();
      }
    }
    var seeded = seedTasks();
    return { version: 2, tasks: seeded, currentTaskId: null };
  }

  var state = load();

  function save() {
    writeStorage(JSON.stringify(state));
  }

  function currentTask() {
    if (!state.currentTaskId) return null;
    return state.tasks.filter(function (task) { return task.taskId === state.currentTaskId; })[0] || null;
  }

  function currentRun() {
    var task = currentTask();
    if (!task || !task.currentRunId) return null;
    return task.runs.filter(function (run) { return run.run_id === task.currentRunId; })[0] || null;
  }

  function buildSpec(text, taskName) {
    var lines = String(text || '').split(/\r?\n/).map(function (line) { return line.trim(); })
      .filter(function (line) { return !!line; });
    var title = String(taskName || lines[0] || '未命名任务').slice(0, 48);
    var stages = lines.slice(1).length ? lines.slice(1) : [
      '需求录入', '规格确认', '任务分解', '执行验证', '质量门禁'
    ];
    return {
      spec_id: 'SPEC-FLOW-' + hash((taskName || '') + text).slice(0, 6),
      title: title,
      description: String(text || ''),
      stages: stages,
      context: {
        source: 'web-idea',
        feature_refs: lines.map(function (_, index) {
          return 'FEA-' + String(index + 1).padStart(3, '0');
        })
      }
    };
  }

  function makeEvent(run, sequence, eventType, taskId, payload, operationResult) {
    return {
      event_id: run.run_id + '-' + String(sequence).padStart(6, '0'),
      run_id: run.run_id,
      sequence: sequence,
      event_type: eventType,
      timestamp: now(),
      task_id: taskId || null,
      payload: payload || {},
      state: { status: run.status },
      evidence_refs: [],
      operator: null,
      operation_result: operationResult || null
    };
  }

  function buildRun(spec, task) {
    var graph = (mock && mock.TASK_GRAPH) || { tasks: [] };
    var tasks = graph.tasks || [];
    var runId = 'R-FLOW-' + Date.now().toString(36).toUpperCase() + '-' + hash(task.taskId + Math.random()).slice(0, 4);
    var run = {
      run_id: runId,
      graph_id: graph.graph_id || 'G-FLOW-001',
      graph_version: graph.version || '1.0',
      spec_id: spec.spec_id,
      template_id: task.templateId,
      template_version: task.templateVersion,
      task_id: task.taskId,
      status: 'RUNNING',
      source: 'demo',
      created_at: now(),
      finished_at: null,
      node_runs: [],
      attempts: [],
      events: []
    };

    tasks.forEach(function (node) {
      var failed = node.task_id === 'P5-EXEC-001';
      var completed = !failed && run.node_runs.length < 3;
      run.node_runs.push({
        run_id: runId,
        task_id: node.task_id,
        attempt_no: failed || completed ? 1 : 0,
        input_snapshot: { spec_id: spec.spec_id, title: node.title, task_id: task.taskId },
        started_at: failed || completed ? now() : null,
        outcome: failed ? 'FAILED' : (completed ? 'SUCCEEDED' : null),
        finished_at: failed || completed ? now() : null,
        result: completed ? { summary: '模拟执行成功' } : null,
        error: failed
          ? { code: 'AGENT_TIMEOUT', message: '执行代理在约定时限内未返回结果' }
          : null
      });
    });

    run.attempts.push({
      run_id: runId,
      task_id: 'P5-EXEC-001',
      attempt_no: 1,
      status: 'FAILED',
      phase: 'execute',
      started_at: now(),
      finished_at: now(),
      duration_ms: 1200,
      input_refs: ['spec://' + spec.spec_id, 'task://' + task.taskId],
      output_refs: [],
      log_refs: ['artifacts/runs/' + runId + '/P5-EXEC-001/attempt-1/logs/runtime.log'],
      report_ref: 'artifacts/runs/' + runId + '/P5-EXEC-001/attempt-1/reports/verification.md',
      verification_status: 'FAILED',
      error: { code: 'AGENT_TIMEOUT', message: '执行代理在约定时限内未返回结果' },
      ai_calls: 1,
      retry_of: null
    });

    run.events.push(makeEvent(run, 1, 'RUN_STARTED', null, {
      spec_id: spec.spec_id, task_id: task.taskId, template_id: task.templateId
    }, 'STARTED'));
    run.events.push(makeEvent(run, 2, 'NODE_STARTED', 'P5-EXEC-001', { attempt_no: 1 }, 'STARTED'));
    run.events.push(makeEvent(run, 3, 'NODE_FINISHED', 'P5-EXEC-001', {
      attempt_no: 1,
      outcome: 'FAILED',
      error: { code: 'AGENT_TIMEOUT', message: '执行代理在约定时限内未返回结果' }
    }, 'FAILED'));
    return run;
  }

  function syncAdapter(runId) {
    if (global.P5Adapter && typeof global.P5Adapter.setRunId === 'function') {
      global.P5Adapter.setRunId(runId || '');
    }
  }

  function noteAdapter(action, result, statusId) {
    if (!doc || !result) return;
    var message;
    if (result.ok && !result.local) {
      message = '后端已接收' + action;
    } else if (result.ok && result.local) {
      message = '适配层已记录' + action + '（mock 模式）';
    } else {
      message = '后端暂不支持' + action + '，已本地降级：' + (result.error || '未知错误');
    }
    var node = byId(statusId);
    if (!node) return;
    var previous = node.textContent ? node.textContent + ' · ' : '';
    node.textContent = previous + message;
  }

  function callAdapter(name, payload, action, statusId, onAccepted, secondArg) {
    var adapter = global.P5Adapter;
    if (!adapter || typeof adapter[name] !== 'function') return;
    var pending = secondArg === undefined
      ? adapter[name](payload)
      : adapter[name](payload, secondArg);
    Promise.resolve(pending).then(function (result) {
      if (result && result.ok && result.payload && onAccepted) {
        onAccepted(result.payload);
      }
      noteAdapter(action, result, statusId);
    }).catch(function () {
      noteAdapter(action, { ok: false, error: '适配层调用异常' }, statusId);
    });
  }

  function toAttemptFromRecord(record) {
    var attemptNo = Number(record.attempt_no || 1);
    var succeeded = record.outcome === 'SUCCEEDED';
    return {
      run_id: record.run_id,
      task_id: record.task_id,
      attempt_no: attemptNo,
      status: record.outcome || 'UNKNOWN',
      phase: 'execute',
      started_at: record.started_at,
      finished_at: record.finished_at,
      verification_status: succeeded ? 'PASSED' : 'FAILED',
      error: record.error || null,
      result: record.result || null,
      input_refs: [],
      output_refs: [],
      log_refs: [],
      report_ref: '',
      ai_calls: 0,
      retry_of: attemptNo > 1 ? attemptNo - 1 : null,
      source: 'backend-node-record'
    };
  }

  function mergedAttemptsFor(taskId, run) {
    var local = run.attempts.filter(function (attempt) { return attempt.task_id === taskId; });
    var seen = {};
    local.forEach(function (attempt) { seen[attempt.attempt_no] = true; });
    var external = externalNodeRecords.filter(function (record) {
      return record.task_id === taskId && !seen[record.attempt_no];
    }).map(toAttemptFromRecord);
    return local.concat(external).sort(function (a, b) { return a.attempt_no - b.attempt_no; });
  }

  function mergedNodeRecordsFor(taskId, run) {
    var local = run.node_runs.filter(function (node) { return node.task_id === taskId; });
    var localMax = local.reduce(function (max, node) {
      return Math.max(max, Number(node.attempt_no || 0));
    }, 0);
    var external = externalNodeRecords.filter(function (record) {
      return record.task_id === taskId && Number(record.attempt_no || 0) > localMax;
    });
    return local.concat(external);
  }

  function getFailedNodeSummaries(run) {
    var map = {};
    run.node_runs.forEach(function (node) {
      if (node.error || node.outcome === 'FAILED') {
        map[node.task_id] = { task_id: node.task_id, error: node.error || null, source: 'local' };
      }
    });
    externalNodeRecords.forEach(function (record) {
      if (!run.node_runs.some(function (node) { return node.task_id === record.task_id; })) return;
      if (!record.error && record.outcome !== 'FAILED') return;
      if (!map[record.task_id]) {
        map[record.task_id] = { task_id: record.task_id, error: record.error || null, source: 'backend' };
      } else if (!map[record.task_id].error && record.error) {
        map[record.task_id].error = record.error;
      }
    });
    return Object.keys(map).map(function (taskId) { return map[taskId]; });
  }

  function refreshNodeRecords() {
    var adapter = global.P5Adapter;
    var run = currentRun();
    if (!adapter || typeof adapter.getNodeRecords !== 'function' || !run) {
      externalNodeRecords = [];
      return Promise.resolve();
    }
    return Promise.resolve(adapter.getNodeRecords()).then(function (records) {
      externalNodeRecords = Array.isArray(records) ? records.filter(function (record) {
        return record && run.node_runs.some(function (node) { return node.task_id === record.task_id; });
      }) : [];
      render();
    }).catch(function () {
      externalNodeRecords = [];
    });
  }

  function runIdOf(item) {
    return String((item && (item.run_id || item.runId)) || '');
  }

  function refreshRunList() {
    var adapter = global.P5Adapter;
    if (!adapter || typeof adapter.getRuns !== 'function') return Promise.resolve();
    return Promise.resolve(adapter.getRuns()).then(function (runs) {
      externalRuns = Array.isArray(runs) ? runs : [];
      render();
    }).catch(function () {
      externalRuns = [];
    });
  }

  function normalizeRunDetail(payload) {
    var run = payload && payload.run ? payload.run : (payload || {});
    return {
      run_id: runIdOf(run),
      status: run.status || '-',
      created_at: run.created_at || run.startedAt || '-',
      finished_at: run.finished_at || run.finishedAt || '-',
      template_id: run.template_id || run.templateId || '-',
      template_version: run.template_version || run.templateVersion || '-',
      spec_id: run.spec_id || run.spec_version || run.specVersion || '-',
      graph_id: run.graph_id || run.graphId || '-',
      graph_version: run.graph_version || '-',
      nodes: (payload && payload.nodes) || [],
      events: (payload && payload.events) || [],
      artifacts: (payload && payload.artifacts) || [],
      evidence: (payload && payload.evidence) || [],
      interventions: (payload && payload.interventions) || [],
      summary: (payload && payload.summary) || null
    };
  }

  function refreshRunDetail(runId) {
    var adapter = global.P5Adapter;
    var target = runId || selectedRunId || (currentTask() && currentTask().currentRunId);
    selectedRunId = target || null;
    if (!adapter || typeof adapter.getRunDetail !== 'function' || !target ||
        (adapter.getMode && adapter.getMode() === 'mock')) {
      externalRunDetail = null;
      externalRunDetailId = null;
      render();
      return Promise.resolve(null);
    }
    return Promise.resolve(adapter.getRunDetail(target)).then(function (payload) {
      externalRunDetail = normalizeRunDetail(payload);
      externalRunDetailId = target;
    }).catch(function () {
      externalRunDetail = null;
      externalRunDetailId = null;
    }).then(function () {
      render();
      return externalRunDetail;
    });
  }

  function disconnectEventStream() {
    if (eventSource && typeof eventSource.close === 'function') eventSource.close();
    eventSource = null;
  }

  function reconnectEventStream() {
    disconnectEventStream();
    var adapter = global.P5Adapter;
    var run = currentRun();
    if (!adapter || typeof adapter.streamEvents !== 'function') return null;
    if (adapter.getMode && adapter.getMode() !== 'real') return null;
    if (!run || !run.run_id) return null;
    eventSource = adapter.streamEvents({
      stream: 1,
      run_id: run.run_id
    }, function (message) {
      var type = message && (message.event || (message.data && message.data.event_type)) || '';
      if (!type || type === 'connected') return;
      refreshNodeRecords();
      if (type.indexOf('RUN_') === 0 || type === 'NODE_RETRIED') {
        refreshRunDetail(run.run_id);
      }
    }, function () {
      disconnectEventStream();
    });
    return eventSource;
  }

  function createTask(name, templateId) {
    var taskName = String(name || '').trim();
    if (!taskName) throw new Error('请输入任务名称');
    var template = TEMPLATES.filter(function (item) { return item.templateId === templateId; })[0] || TEMPLATES[0];
    var task = {
      taskId: 'TASK-' + Date.now().toString(36).toUpperCase() + '-' + hash(taskName).slice(0, 4),
      taskName: taskName,
      templateId: template.templateId,
      templateVersion: template.templateVersion,
      createdAt: now(),
      updatedAt: now(),
      status: 'REQUIREMENT_INPUT',
      idea: null,
      spec: null,
      specConfirmed: false,
      runs: [],
      currentRunId: null
    };
    state.tasks.push(task);
    state.currentTaskId = task.taskId;
    selectedNodeId = null;
    selectedRunId = null;
    syncAdapter('');
    disconnectEventStream();
    save();
    render();
    return clone(task);
  }

  function selectTask(taskId) {
    var task = state.tasks.filter(function (item) { return item.taskId === taskId; })[0];
    if (!task) throw new Error('任务不存在：' + taskId);
    state.currentTaskId = task.taskId;
    selectedNodeId = null;
    selectedRunId = task.currentRunId || null;
    syncAdapter(task.currentRunId);
    save();
    render();
    refreshNodeRecords();
    reconnectEventStream();
    return clone(task);
  }

  function submitIdea(text, structured) {
    var task = currentTask();
    if (!task) throw new Error('请先选择任务');
    var value = String(text || '').trim();
    if (!value) throw new Error('请先输入想法');
    task.idea = { id: 'IDEA-' + hash(value).slice(0, 6), text: value, created_at: now(), task_id: task.taskId };
    task.spec = buildSpec(value, task.taskName);
    if (structured && Array.isArray(structured.requirements)) {
      task.spec.stages = Array.isArray(structured.stages) ? clone(structured.stages) : task.spec.stages;
      task.spec.context.source = 'structured-user-input';
      task.spec.context.feature_refs = structured.requirements.map(function (r) { return r.requirement_id; });
      task.spec.requirement_baseline = clone(structured);
      task.spec.requirement_baseline.baseline_status = 'DRAFT';
    }
    task.specConfirmed = false;
    task.currentRunId = null;
    task.status = 'SPEC_CONFIRMATION';
    task.updatedAt = now();
    save();
    render();
    callAdapter('createIdea', {
      idea_id: task.idea.id,
      task_id: task.taskId,
      text: value,
      created_at: task.idea.created_at,
      requirement_baseline: task.spec.requirement_baseline || null
    }, '想法录入', 'flow-idea-status', function (payload) {
      if (payload.idea_id) {
        task.idea.idea_id = payload.idea_id;
        save();
      }
    });
    return clone(task.spec);
  }

  function confirmSpec() {
    var task = currentTask();
    if (!task || !task.spec) throw new Error('请先提交想法生成规格草案');
    task.specConfirmed = true;
    task.spec.confirmed_at = now();
    if (task.spec.requirement_baseline) {
      task.spec.requirement_baseline.baseline_status = 'CONFIRMED';
      task.spec.requirement_baseline.confirmed_at = task.spec.confirmed_at;
    }
    task.status = 'SPEC_CONFIRMED';
    task.updatedAt = now();
    save();
    render();
    callAdapter('confirmSpec', {
      spec_id: task.spec.spec_id,
      task_id: task.taskId,
      confirmed_at: task.spec.confirmed_at,
      title: task.spec.title,
      stages: task.spec.stages,
      requirement_baseline: task.spec.requirement_baseline || null
    }, '规格确认', 'flow-spec-status', function (payload) {
      if (payload.confirmed_at) {
        task.spec.confirmed_at = payload.confirmed_at;
        save();
        render();
      }
    });
    return clone(task.spec);
  }

  function startDemoRun() {
    var task = currentTask();
    if (!task || !task.spec || !task.specConfirmed) throw new Error('请先在规格确认页确认规格');
    if (task.spec.requirement_baseline) throw new Error('结构化项目请使用真实模型评审，不运行旧版故障演示。');
    var run = buildRun(task.spec, task);
    task.runs.push(run);
    task.currentRunId = run.run_id;
    task.status = 'EXECUTING';
    task.updatedAt = now();
    selectedNodeId = null;
    selectedRunId = run.run_id;
    syncAdapter(run.run_id);
    save();
    render();
    return clone(run);
  }

  function startRun() {
    var task = currentTask();
    if (!task || !task.spec || !task.specConfirmed) throw new Error('请先在规格确认页确认规格');
    if (!global.TaskflowStudio || typeof global.TaskflowStudio.openProjectReview !== 'function') {
      throw new Error('真实模型评审界面未加载，请刷新新版网页。');
    }
    global.TaskflowStudio.openProjectReview(clone(task));
    return { task_id: task.taskId, status: 'REVIEW_READY', source: 'human-reviewed-model' };
  }

  function submitRequirement(text) {
    submitIdea(text);
    confirmSpec();
    return startDemoRun();
  }

  function submitTask(text, templateId) {
    var task = createTask(String(text || '').split(/\r?\n/)[0].trim() || '新建任务', templateId);
    submitIdea(text);
    confirmSpec();
    return startDemoRun();
  }

  function retryNode(taskId) {
    var task = currentTask();
    var run = currentRun();
    if (!task || !run) throw new Error('请先选择任务并启动故障演示');
    if (!isDemoRun(run)) throw new Error('此记录并非本地故障演示，请在真实评审中重新发起调用');
    var targetTaskId = taskId;
    if (!targetTaskId) {
      var failed = getFailedNodeSummaries(run)[0];
      targetTaskId = failed ? failed.task_id : null;
    }
    if (!targetTaskId) throw new Error('当前运行没有可重试的失败节点');
    var previous = mergedAttemptsFor(targetTaskId, run).slice(-1)[0] || null;
    var nextNo = previous ? previous.attempt_no + 1 : 1;
    var attempt = {
      run_id: run.run_id,
      task_id: targetTaskId,
      attempt_no: nextNo,
      status: 'SUCCEEDED',
      phase: 'execute',
      started_at: now(),
      finished_at: now(),
      duration_ms: 8000,
      input_refs: previous ? previous.input_refs.slice() : ['task://' + task.taskId],
      output_refs: ['artifacts/runs/' + run.run_id + '/' + targetTaskId + '/attempt-' + nextNo + '.md'],
      log_refs: ['artifacts/runs/' + run.run_id + '/' + targetTaskId + '/attempt-' + nextNo + '/logs/runtime.log'],
      report_ref: 'artifacts/runs/' + run.run_id + '/' + targetTaskId + '/attempt-' + nextNo + '/reports/verification.md',
      verification_status: 'PASSED',
      error: null,
      ai_calls: (previous ? previous.ai_calls || 0 : 0) + 1,
      retry_of: previous ? previous.attempt_no : null
    };
    run.attempts.push(attempt);
    run.node_runs.forEach(function (node) {
      if (node.task_id !== targetTaskId) return;
      node.attempt_no = nextNo;
      node.outcome = 'SUCCEEDED';
      node.finished_at = now();
      node.result = { summary: '重试后执行成功' };
    });
    var seq = run.events.length + 1;
    run.events.push(makeEvent(run, seq, 'NODE_RETRIED', targetTaskId, {
      attempt_no: nextNo,
      retry_of: attempt.retry_of,
      reason: previous && previous.error ? previous.error.code : 'MANUAL_RETRY'
    }, 'RETRIED'));
    run.events.push(makeEvent(run, seq + 1, 'CHECKPOINT_RESTORED', targetTaskId, {
      checkpoint_id: 'CP-' + run.run_id + '-' + targetTaskId,
      retry_of: attempt.retry_of
    }, 'RESTORED'));
    run.events.push(makeEvent(run, seq + 2, 'NODE_FINISHED', targetTaskId, {
      attempt_no: nextNo, outcome: 'SUCCEEDED'
    }, 'SUCCEEDED'));
    if (run.node_runs.length && run.node_runs.every(function (node) { return node.outcome === 'SUCCEEDED'; })) {
      run.status = 'COMPLETED';
      run.finished_at = now();
      task.status = 'COMPLETED';
    }
    task.updatedAt = now();
    save();
    render();
    return clone(attempt);
  }

  function getState() { return clone(state); }

  function getTasks() { return clone(state.tasks); }

  function getCurrentTask() {
    var task = currentTask();
    return task ? clone(task) : null;
  }

  function getHistory() {
    var task = currentTask();
    return task ? clone(task.runs).reverse() : [];
  }

  function getRunDetail(runId) {
    var task = currentTask();
    if (!task) return null;
    var target = runId || task.currentRunId;
    var run = task.runs.filter(function (item) { return item.run_id === target; })[0] || null;
    return run ? clone(run) : null;
  }

  function getNodeRecords(taskId, runId) {
    var run = getRunDetail(runId);
    if (!run || !taskId) return [];
    return mergedNodeRecordsFor(taskId, run);
  }

  function getNodeFailure(taskId, runId) {
    var run = getRunDetail(runId);
    if (!run || !taskId) return null;
    var localNode = run.node_runs.filter(function (item) { return item.task_id === taskId; })[0] || null;
    var externalFailed = externalNodeRecords.filter(function (record) {
      return record.task_id === taskId && (record.error || record.outcome === 'FAILED');
    })[0] || null;
    var error = (localNode && localNode.error) || (externalFailed && externalFailed.error) || null;
    if (!error) return null;
    return {
      run_id: run.run_id,
      task_id: taskId,
      error: clone(error),
      source: localNode && localNode.error ? 'local' : 'backend',
      attempts: mergedAttemptsFor(taskId, run)
    };
  }

  function reset() {
    state = emptyState();
    selectedNodeId = null;
    selectedRunId = null;
    externalNodeRecords = [];
    externalRuns = [];
    externalRunDetail = null;
    externalRunDetailId = null;
    syncAdapter('');
    disconnectEventStream();
    save();
    render();
    return getState();
  }

  function byId(id) { return doc && doc.getElementById(id); }

  function setText(id, text) {
    var node = byId(id);
    if (node) node.textContent = text;
  }

  function setJson(id, value) {
    setText(id, value ? JSON.stringify(value, null, 2) : '（暂无数据）');
  }

  function element(tag, cls, text) {
    var node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function line(parent, key, value) {
    var row = element('div', 'p5-wb-line');
    row.appendChild(element('span', 'p5-wb-key', key));
    row.appendChild(element('span', 'p5-wb-val', value === null || value === undefined || value === '' ? '-' : String(value)));
    parent.appendChild(row);
  }

  function card(parent, title) {
    var box = element('div', 'p5-wb-card');
    if (title) box.appendChild(element('h4', null, title));
    parent.appendChild(box);
    return box;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function actionButton(parent, label, action, attrs) {
    var btn = element('button', 'p5-wb-btn', label);
    btn.type = 'button';
    btn.setAttribute('data-flow-action', action);
    Object.keys(attrs || {}).forEach(function (key) { btn.setAttribute(key, attrs[key]); });
    parent.appendChild(btn);
    return btn;
  }

  function activatePage(pageId) {
    if (typeof global.P5ActivatePage === 'function') {
      global.P5ActivatePage(pageId);
      if (pageId === 'execution' && global.P5ExecutionView) global.P5ExecutionView.renderAll();
      if (pageId === 'workbench' && global.P5TemplateView) global.P5TemplateView.renderAll();
      return;
    }
    var button = doc.querySelector('.nav-btn[data-page="' + pageId + '"]');
    if (button) button.click();
  }

  function renderTemplates() {
    var select = byId('flow-task-template');
    if (!select) return;
    clear(select);
    TEMPLATES.forEach(function (template) {
      var option = element('option', null, template.label + '（' + template.templateId + '@' + template.templateVersion + '）');
      option.value = template.templateId;
      select.appendChild(option);
    });
    var task = currentTask();
    if (task) select.value = task.templateId;
  }

  function renderTaskBoard() {
    var box = byId('flow-task-board');
    if (!box) return;
    clear(box);
    if (!state.tasks.length) {
      box.appendChild(element('div', 'p5-hint', '暂无任务。请先在“新建任务”页创建任务。'));
      return;
    }
    state.tasks.slice().reverse().forEach(function (task) {
      var c = card(box, task.taskId + ' · ' + task.taskName);
      if (task.taskId === state.currentTaskId) c.className += ' selected';
      line(c, '流程模板', task.templateId + '@' + task.templateVersion);
      line(c, '状态', task.status);
      line(c, '运行次数', task.runs.length);
      line(c, '创建时间', task.createdAt);
      actionButton(c, task.taskId === state.currentTaskId ? '当前任务' : '切换为该任务', 'select-task', {
        'data-flow-task-id': task.taskId
      });
    });
  }

  function renderNavState() {
    if (!doc) return;
    var hasTask = !!currentTask();
    var nodes = doc.querySelectorAll('[data-task-scoped="true"]');
    for (var i = 0; i < nodes.length; i++) {
      nodes[i].classList.toggle('disabled', !hasTask);
      nodes[i].setAttribute('aria-disabled', hasTask ? 'false' : 'true');
      nodes[i].title = hasTask ? '' : '请先新建或选择任务';
    }
  }

  function renderMeta() {
    var task = currentTask();
    var run = currentRun();
    var values = {
      taskId: task ? task.taskId : '—',
      taskName: task ? task.taskName : '—',
      runId: run ? run.run_id : '—',
      templateVersion: task ? task.templateId + '@' + task.templateVersion : '—',
      specVersion: task && task.spec ? task.spec.spec_id : (run ? run.spec_id : '—'),
      nodeId: run && run.node_runs.length ? run.node_runs[0].task_id : '—',
      attemptNo: run && run.attempts.length ? run.attempts.length : '—',
      operator: '—',
      operateTime: task ? task.updatedAt : '—'
    };
    Object.keys(values).forEach(function (key) {
      var cell = doc.querySelector('[data-meta="' + key + '"]');
      if (cell) cell.textContent = String(values[key]);
    });
  }

  function renderIdea() {
    var task = currentTask();
    setJson('flow-spec-preview', task && task.spec);
    setText('flow-idea-status', !task
      ? '请先新建或选择任务'
      : (task.idea ? '已录入想法：' + task.idea.id + ' · ' + task.idea.created_at : '尚未录入想法'));
    setText('flow-task-context-requirement', task ? '当前任务：' + task.taskId + ' · ' + task.taskName : '尚未选择任务');
  }

  function isDemoRun(run) { return !!run && (run.source === 'demo' || String(run.run_id || '').indexOf('R-FLOW-') === 0); }

  function renderSpec() {
    var task = currentTask();
    setJson('flow-spec-confirm-preview', task && task.spec);
    setText('flow-spec-status', !task
      ? '请先新建或选择任务'
      : (task.specConfirmed
        ? '规格已确认：' + (task.spec && task.spec.confirmed_at || '-')
        : '规格未确认，请点击“确认规格并冻结”'));
    setText('flow-task-context-spec', task ? '当前任务：' + task.taskId + ' · ' + task.taskName : '尚未选择任务');
    var start = byId('flow-start-run');
    if (start) {
      var structured = !!(task && task.spec && task.spec.requirement_baseline);
      start.disabled = !(task && task.specConfirmed);
      start.title = '进入真实模型评审，不生成模拟执行结果';
      start.textContent = '进入真实模型评审';
      var demo = byId('flow-start-demo');
      if (demo) demo.disabled = !task || !task.specConfirmed || structured;
    }
  }

  function renderRunSummary() {
    var box = byId('flow-run-summary');
    if (!box) return;
    var task = currentTask();
    var run = currentRun();
    clear(box);
    if (!task) {
      box.appendChild(element('div', 'p5-hint', '尚未选择任务。请先在任务看板选择任务，或新建任务。'));
      return;
    }
    if (!run) {
      box.appendChild(element('div', 'p5-hint', '任务 ' + task.taskId + ' 尚未启动执行。请在需求录入页提交想法。'));
      return;
    }
    var c = card(box, task.taskId + ' · ' + run.run_id + ' · ' + run.status);
    if (isDemoRun(run)) line(c, '运行模式', '故障重试演示（模拟，不代表 API 失败）');
    line(c, '任务名称', task.taskName);
    line(c, '流程模板', task.templateId + '@' + task.templateVersion);
    line(c, '规格编号', run.spec_id || '-');
    line(c, '创建时间', run.created_at);
    line(c, '尝试总数', run.attempts.length);
    var failed = getFailedNodeSummaries(run);
    line(c, '失败节点', failed.length ? failed.map(function (node) { return node.task_id; }).join(', ') : '无');
    failed.forEach(function (node) {
      actionButton(c, '查看 ' + node.task_id + ' 失败原因', 'show-node-reason', {
        'data-flow-node-id': node.task_id
      });
    });
    if (failed.length) {
      actionButton(c, '模拟重试失败节点', 'retry', { 'data-flow-node-id': failed[0].task_id });
    }
    setText('flow-task-context-exec', '当前任务：' + task.taskId + ' · ' + task.taskName);
  }

  function renderReason() {
    var box = byId('flow-node-reason');
    if (!box) return;
    clear(box);
    if (!currentTask()) {
      box.appendChild(element('div', 'p5-hint', '尚未选择任务。'));
      return;
    }
    if (!selectedNodeId) {
      box.appendChild(element('div', 'p5-hint', '点击失败节点或“查看失败原因”后，这里展示结构化错误与尝试记录。'));
      return;
    }
    var failure = getNodeFailure(selectedNodeId);
    var records = getNodeRecords(selectedNodeId);
    var c = card(box, selectedNodeId + ' · 失败原因');
    if (!failure) {
      line(c, '状态', records.length ? records[0].outcome || 'WAITING' : '无执行记录');
      line(c, '当前尝试编号', records.length ? records[0].attempt_no || '-' : '-');
      var run = getRunDetail();
      if (run) {
        mergedAttemptsFor(selectedNodeId, run).forEach(function (attempt) {
          var item = card(c, 'attempt_no=' + attempt.attempt_no + ' · ' + attempt.status);
          line(item, '开始时间', attempt.started_at);
          line(item, '重试来源', attempt.retry_of || '-');
          line(item, '验证状态', attempt.verification_status);
        });
      }
      return;
    }
    line(c, '运行编号', failure.run_id);
    line(c, '数据来源', isDemoRun(currentRun()) ? '模拟故障演示（非真实 API）' : (failure.source === 'backend' ? '后端节点记录' : '本地运行记录'));
    line(c, '错误码', failure.error.code);
    line(c, '错误说明', isDemoRun(currentRun()) ? '预设故障，仅用于课堂重试演示；并未调用模型。' : failure.error.message);
    failure.attempts.forEach(function (attempt) {
      var item = card(c, 'attempt_no=' + attempt.attempt_no + ' · ' + attempt.status);
      line(item, '开始时间', attempt.started_at);
      line(item, '结束时间', attempt.finished_at);
      line(item, '重试来源', attempt.retry_of || '-');
      line(item, '日志引用', (attempt.log_refs || []).join(', ') || '-');
    });
    actionButton(c, '模拟重试该节点', 'retry', { 'data-flow-node-id': selectedNodeId });
  }

  function renderHistory() {
    var box = byId('flow-history');
    if (!box) return;
    clear(box);
    var runs = getHistory();
    var seen = {};
    runs.forEach(function (run) { seen[run.run_id] = true; });
    externalRuns.forEach(function (item) {
      var runId = runIdOf(item);
      if (!runId || seen[runId]) return;
      seen[runId] = true;
      runs.push({
        run_id: runId,
        status: item.status || '-',
        spec_id: item.spec_version || item.specVersion || '-',
        created_at: item.created_at || item.startedAt || '-',
        attempts: [],
        source: 'backend'
      });
    });
    if (!runs.length) {
      box.appendChild(element('div', 'p5-hint', '当前任务还没有运行记录。启动执行后，同一运行会在这里出现。'));
      return;
    }
    runs.forEach(function (run) {
      var c = card(box, run.run_id + ' · ' + run.status);
      line(c, '规格编号', run.spec_id || '-');
      line(c, '创建时间', run.created_at || '-');
      line(c, '尝试总数', run.attempts.length || '-');
      line(c, '数据来源', isDemoRun(run) ? '本地故障演示（模拟）' : (run.source === 'backend' ? '后端运行列表' : '本地会话'));
      actionButton(c, '回查此运行', 'show-run-detail', { 'data-flow-run-id': run.run_id });
    });
  }

  function renderAggregatedRunDetail(box, detail) {
    var c = card(box, '回查运行 ' + detail.run_id + ' · 后端聚合');
    line(c, '状态', detail.status);
    line(c, '模板版本', detail.template_id + '@' + detail.template_version);
    line(c, '规格编号', detail.spec_id);
    line(c, '图编号 / 版本', detail.graph_id + ' @ ' + detail.graph_version);
    line(c, '创建时间', detail.created_at);
    line(c, '结束时间', detail.finished_at);

    var nodes = card(c, '节点记录（' + detail.nodes.length + '）');
    detail.nodes.forEach(function (node) {
      var item = card(nodes, (node.task_id || '-') + ' · attempt_no=' + (node.attempt_no || '-'));
      line(item, '结果', node.outcome || '-');
      if (node.error) {
        line(item, '错误码', node.error.code || '-');
        line(item, '错误说明', node.error.message || '-');
      }
      if (node.result) line(item, '结果摘要', node.result.summary || JSON.stringify(node.result));
    });

    var events = card(c, '事件时间线（' + detail.events.length + '）');
    detail.events.forEach(function (event) {
      line(events, (event.sequence || '-') + ' ' + (event.event_type || '-'),
        (event.task_id || '-') + ' · ' + (event.operation_result || '-') + ' · ' + (event.timestamp || '-'));
    });
    if (!detail.events.length) line(events, '说明', '该运行暂无事件记录');

    var artifacts = card(c, '产物引用（' + detail.artifacts.length + '）');
    detail.artifacts.forEach(function (artifact) {
      line(artifacts, artifact.node_id || artifact.task_id || '-',
        (artifact.reference || '-') + ' · attempt_no=' + (artifact.attempt_no || '-'));
    });
    if (!detail.artifacts.length) line(artifacts, '说明', '该运行暂无产物引用');

    var evidence = card(c, '证据（' + detail.evidence.length + '）');
    detail.evidence.forEach(function (item) {
      line(evidence, item.evidence_type || '-', (item.reference || '-') + ' · ' + (item.summary || '-'));
    });
    if (!detail.evidence.length) line(evidence, '说明', '该运行暂无证据');

    var interventions = card(c, '人工干预（' + detail.interventions.length + '）');
    detail.interventions.forEach(function (item) {
      line(interventions, item.intervention_id || '-',
        (item.kind || '-') + ' · ' + (item.decision || '-') + ' · ' + (item.task_id || '-'));
    });
    if (!detail.interventions.length) line(interventions, '说明', '该运行暂无人工干预');

    if (detail.summary) {
      var text = JSON.stringify(detail.summary);
      line(c, '摘要', text.length > 600 ? text.slice(0, 600) + '…' : text);
    }
  }

  function renderRunDetail() {
    var box = byId('flow-run-detail');
    if (!box) return;
    clear(box);
    var target = selectedRunId || (currentTask() && currentTask().currentRunId);
    if (externalRunDetail && externalRunDetailId === target) {
      renderAggregatedRunDetail(box, externalRunDetail);
      return;
    }
    var run = getRunDetail(target);
    if (!run) {
      box.appendChild(element('div', 'p5-hint', '选择一次运行后，这里显示同一运行的节点记录和尝试记录。'));
      return;
    }
    var c = card(box, '回查运行 ' + run.run_id + ' · 本地会话');
    line(c, '状态', run.status);
    line(c, '模板版本', run.template_id + '@' + run.template_version);
    line(c, '图编号 / 版本', run.graph_id + ' @ ' + run.graph_version);
    line(c, '结束时间', run.finished_at || '-');
    run.node_runs.forEach(function (node) {
      var item = card(c, node.task_id + ' · attempt_no=' + node.attempt_no);
      line(item, '结果', node.outcome || 'WAITING');
      if (node.error) {
        line(item, '错误码', node.error.code);
        line(item, '错误说明', node.error.message);
      }
      if (node.result) line(item, '结果摘要', node.result.summary || '-');
    });
    run.attempts.forEach(function (attempt) {
      var item = card(c, '尝试 ' + attempt.attempt_no + ' · ' + attempt.task_id + ' · ' + attempt.status);
      line(item, 'phase', attempt.phase);
      line(item, 'retry_of', attempt.retry_of || '-');
      line(item, 'verification_status', attempt.verification_status);
      line(item, 'report_ref', attempt.report_ref || '-');
    });
    var events = card(c, '事件时间线（' + (run.events || []).length + '）');
    (run.events || []).forEach(function (event) {
      line(events, event.sequence + ' ' + event.event_type,
        (event.task_id || '-') + ' · ' + (event.operation_result || '-') + ' · ' + event.timestamp);
    });
    if (!run.events || !run.events.length) line(events, '说明', '该运行暂无事件记录');
  }

  function renderTaskLogs() {
    var box = byId('flow-task-logs');
    if (!box) return;
    clear(box);
    var task = currentTask();
    var run = currentRun();
    if (!task || !run) {
      box.appendChild(element('div', 'p5-hint', '尚未选择任务或启动运行。'));
      return;
    }
    var c = card(box, task.taskId + ' · ' + run.run_id + ' · 事件时间线');
    run.events.forEach(function (event) {
      line(c, event.sequence + ' ' + event.event_type,
        event.task_id + ' · ' + event.operation_result + ' · ' + event.timestamp);
    });
    if (!run.events.length) line(c, '说明', '该运行暂无事件记录');
  }

  function render() {
    if (!doc) return;
    renderTemplates();
    renderTaskBoard();
    renderNavState();
    renderMeta();
    renderIdea();
    renderSpec();
    renderRunSummary();
    renderReason();
    renderHistory();
    renderRunDetail();
    renderTaskLogs();
  }

  function findAction(node) {
    while (node && node !== doc) {
      if (node.getAttribute && node.getAttribute('data-flow-action')) return node;
      node = node.parentNode;
    }
    return null;
  }

  function bindDom() {
    if (!doc) return;
    doc.addEventListener('click', function (event) {
      var button = findAction(event.target);
      if (!button) return;
      var action = button.getAttribute('data-flow-action');
      try {
        if (action === 'create-task') {
          var nameInput = byId('flow-task-name');
          var templateInput = byId('flow-task-template');
          var task = createTask(nameInput ? nameInput.value : '', templateInput ? templateInput.value : '');
          setText('flow-task-status', '任务已创建：' + task.taskId + '，正在进入需求录入');
          activatePage('requirement');
        } else if (action === 'select-task') {
          var selected = selectTask(button.getAttribute('data-flow-task-id'));
          setText('flow-task-status', '已切换任务：' + selected.taskId);
        } else if (action === 'submit-task') {
          var taskInput = byId('flow-task-input');
          var text = taskInput ? taskInput.value : '';
          createTask(String(text).split(/\r?\n/)[0].trim() || '新建任务');
          submitIdea(text);
          activatePage('spec');
        } else if (action === 'submit-requirement') {
          var input = byId('flow-idea');
          var spec = submitIdea(input ? input.value : '');
          setText('flow-idea-status', '想法已提交，规格草案已生成，请在规格确认页冻结');
          activatePage('spec');
        } else if (action === 'submit-idea') {
          var ideaInput = byId('flow-idea');
          submitIdea(ideaInput ? ideaInput.value : '');
          setText('flow-idea-status', '想法已提交，规格草案已生成');
        } else if (action === 'confirm-spec') {
          confirmSpec();
          setText('flow-spec-status', '规格已确认，可进入真实模型评审');
        } else if (action === 'start-run') {
          startRun();
        } else if (action === 'start-demo-run') {
          var demoRun = startDemoRun();
          setText('flow-spec-status', '已启动故障重试演示（模拟）：' + demoRun.run_id);
          activatePage('console');
        } else if (action === 'retry') {
          var taskId = button.getAttribute('data-flow-node-id') || null;
          var attempt = retryNode(taskId);
          setText('flow-idea-status', '新增尝试 attempt_no=' + attempt.attempt_no + '（' + attempt.status + '）');
        } else if (action === 'show-node-reason') {
          selectedNodeId = button.getAttribute('data-flow-node-id');
          activatePage('console');
          render();
          refreshNodeRecords();
        } else if (action === 'show-run-detail') {
          selectedRunId = button.getAttribute('data-flow-run-id');
          activatePage('audit');
          render();
          refreshRunDetail(selectedRunId);
        }
      } catch (error) {
        var message = error && error.message ? error.message : String(error);
        var statusId = action === 'create-task' || action === 'select-task'
          ? 'flow-task-status'
          : (action === 'confirm-spec' || action === 'start-run' ? 'flow-spec-status' : 'flow-idea-status');
        setText(statusId, message);
      }
    });
    render();
    refreshRunList();
  }

  var api = Object.freeze({
    TEMPLATES: TEMPLATES,
    getState: getState,
    getTasks: getTasks,
    getCurrentTask: getCurrentTask,
    getHistory: getHistory,
    getRunDetail: getRunDetail,
    getNodeRecords: getNodeRecords,
    getNodeFailure: getNodeFailure,
    createTask: createTask,
    selectTask: selectTask,
    submitIdea: submitIdea,
    submitRequirement: submitRequirement,
    submitTask: submitTask,
    confirmSpec: confirmSpec,
    startRun: startRun,
    startDemoRun: startDemoRun,
    retryNode: retryNode,
    reset: reset,
    render: render,
    refreshNodeRecords: refreshNodeRecords,
    refreshRunList: refreshRunList,
    refreshRunDetail: refreshRunDetail,
    reconnectEventStream: reconnectEventStream,
    showNodeReason: function (taskId) {
      selectedNodeId = taskId;
      activatePage('console');
      render();
      refreshNodeRecords();
    }
  });

  global.P5Flow = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;

  if (doc) {
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', bindDom);
    else bindDom();
  }
})(typeof window !== 'undefined' ? window : globalThis);
