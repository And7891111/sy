/**
 * 后端内容总览渲染
 *
 * 通过 P5Adapter 读取 P1/P2/P3/P4/P6 契约字段并呈现。
 * mock 模式读取按后端契约构造的样例；real 模式通过 /api/* 路由读取。
 */
(function (global) {
  'use strict';

  var doc = global.document;
  if (!doc) return;
  var adapter = global.P5Adapter;
  if (!adapter) return;

  function el(tag, cls, text) {
    var node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function host(id) { return doc.getElementById(id); }

  function card(parent, title) {
    var box = el('div', 'p5-wb-card');
    if (title) box.appendChild(el('h4', null, title));
    parent.appendChild(box);
    return box;
  }

  function line(parent, key, value) {
    var row = el('div', 'p5-wb-line');
    row.appendChild(el('span', 'p5-wb-key', key));
    row.appendChild(el('span', 'p5-wb-val', value === null || value === undefined || value === '' ? '-' : String(value)));
    parent.appendChild(row);
  }

  function badge(text, kind) {
    return el('span', 'p5-wb-badge' + (kind ? ' ' + kind : ''), text);
  }

  function kind(value) {
    var v = String(value || '').toUpperCase();
    if (v === 'PASS' || v === 'SUCCEEDED' || v === 'APPROVED' || v === 'COMPLETED' || v === 'PASSED' || v === 'OK') return 'ok';
    if (v.indexOf('FAIL') >= 0 || v === 'REJECTED' || v === 'ERROR') return 'fail';
    if (v || v === 'RUNNING') return 'warn';
    return '';
  }

  function renderHealth() {
    var box = host('be-health');
    if (!box) return Promise.resolve();
    return Promise.all([adapter.getHealth(), adapter.getRuns()]).then(function (data) {
      clear(box);
      var c = card(box, '接口状态');
      c.appendChild(badge(data[0] && data[0].ok ? 'OK' : 'UNKNOWN', data[0] && data[0].ok ? 'ok' : 'fail'));
      line(c, 'service', data[0] && data[0].service);
      line(c, 'db', data[0] && data[0].db);
      line(c, 'counts', JSON.stringify((data[0] && data[0].counts) || {}));
      line(c, 'runs 数量', Array.isArray(data[1]) ? data[1].length : '-');
    });
  }

  function renderRounds() {
    var box = host('be-rounds');
    if (!box || !adapter.getLoopRounds) return Promise.resolve();
    return adapter.getLoopRounds().then(function (rounds) {
      clear(box);
      (rounds || []).forEach(function (r) {
        var c = card(box, 'round_no ' + r.round_no);
        line(c, 'runnable_task_ids', (r.runnable_task_ids || []).join(', ') || '-');
        line(c, 'executed_task_ids', (r.executed_task_ids || []).join(', ') || '-');
        line(c, 'reviewed_task_ids', (r.reviewed_task_ids || []).join(', ') || '-');
        line(c, 'blocked_reasons', JSON.stringify(r.blocked_reasons || {}));
      });
    });
  }

  function renderSnapshot() {
    var box = host('be-snapshot');
    if (!box || !adapter.getVersionSnapshot) return Promise.resolve();
    return adapter.getVersionSnapshot().then(function (s) {
      clear(box);
      var c = card(box, 'run_id ' + s.run_id);
      line(c, 'template', JSON.stringify(s.template || {}));
      line(c, 'spec', JSON.stringify(s.spec || {}));
      line(c, 'graph', JSON.stringify(s.graph || {}));
      line(c, 'captured_at', s.captured_at);
      (s.artifacts || []).forEach(function (a) {
        line(c, a.artifact_id, a.reference + ' · sha256=' + a.sha256);
      });
    });
  }

  function renderOpinions() {
    var box = host('be-opinions');
    if (!box || !adapter.getProposalReviews) return Promise.resolve();
    return adapter.getProposalReviews().then(function (items) {
      clear(box);
      (items || []).forEach(function (item) {
        var c = card(box, item.reviewer_id);
        var o = item.opinion || {};
        c.appendChild(badge(o.decision, kind(o.decision)));
        line(c, 'session_id', item.session_id);
        line(c, 'severity', o.severity);
        line(c, 'reason', o.reason);
        line(c, 'confidence', o.confidence);
        line(c, 'evidence_refs', (o.evidence_refs || []).join(', ') || '-');
        line(c, 'suggested_fix', o.suggested_fix || '-');
      });
    });
  }

  function renderQualityHistory() {
    var box = host('be-quality-history');
    if (!box || !adapter.getQualityHistory) return Promise.resolve();
    return adapter.getQualityHistory().then(function (items) {
      clear(box);
      (items || []).forEach(function (h) {
        var a = h.assessment || {};
        var c = card(box, '#' + h.sequence + ' · ' + h.stage + ' · ' + (h.task_id || '-'));
        c.appendChild(badge(a.decision, kind(a.decision)));
        line(c, 'score', a.score);
        line(c, 'scores', JSON.stringify(a.scores || {}));
        line(c, 'passed', String(a.passed));
        line(c, 'created_at', h.created_at);
        line(c, 'attempt_no', h.attempt_no);
        line(c, 'artifact_paths', (h.artifact_paths || []).join(', ') || '-');
        line(c, 'criterion_results', JSON.stringify(h.criterion_results || {}));
        line(c, 'test_results', JSON.stringify(h.test_results || {}));
        line(c, 'verifier', h.verifier || '-');
        line(c, 'generator', h.generator || '-');
        (a.issues || []).forEach(function (issue) {
          line(c, issue.code, issue.message);
        });
      });
    });
  }

  function renderLedger() {
    var box = host('be-ledger');
    if (!box || !adapter.getAttemptLedger) return Promise.resolve();
    return adapter.getAttemptLedger().then(function (ledger) {
      clear(box);
      var c = card(box, ledger.schema + ' · ' + ledger.run_id);
      line(c, 'ai_calls', ledger.ai_calls);
      (ledger.attempts || []).forEach(function (a) {
        var item = card(c, a.task_id + ' #' + a.attempt_no);
        item.appendChild(badge(a.status, kind(a.status)));
        line(item, 'phase', a.phase);
        line(item, 'duration_ms', a.duration_ms);
        line(item, 'verification_status', a.verification_status);
        line(item, 'input_refs', (a.input_refs || []).join(', ') || '-');
        line(item, 'output_refs', (a.output_refs || []).join(', ') || '-');
        line(item, 'log_refs', (a.log_refs || []).join(', ') || '-');
        line(item, 'report_ref', a.report_ref || '-');
        line(item, 'ai_calls', a.ai_calls);
        line(item, 'retry_of', a.retry_of === null || a.retry_of === undefined ? '-' : a.retry_of);
      });
      var tasks = ledger.tasks || {};
      Object.keys(tasks).forEach(function (taskId) {
        var t = tasks[taskId];
        line(c, taskId, 'first=' + t.first_status + ' final=' + t.final_status + ' retried=' + t.retried);
      });
    });
  }

  function renderCheckpoints() {
    var box = host('be-checkpoints');
    if (!box || !adapter.getCheckpoints) return Promise.resolve();
    return adapter.getCheckpoints().then(function (items) {
      clear(box);
      (items || []).forEach(function (cp) {
        var c = card(box, cp.checkpoint_id);
        line(c, 'run_id', cp.run_id);
        line(c, 'task_id', cp.task_id);
        line(c, 'created_at', cp.created_at);
        line(c, 'note', cp.note);
        (cp.seed_sources || []).forEach(function (s) {
          line(c, s.seed_id, s.source);
        });
      });
    });
  }

  function renderArtifacts() {
    var box = host('be-artifacts');
    if (!box) return Promise.resolve();
    return adapter.getArtifacts().then(function (items) {
      clear(box);
      (items || []).forEach(function (a) {
        var c = card(box, a.artifact_id || a.reference);
        line(c, 'node_id', a.node_id || a.task_id || '-');
        line(c, 'attempt_no', a.attempt_no);
        line(c, 'kind', a.kind || '-');
        line(c, 'reference', a.reference);
        line(c, 'summary', a.summary || '-');
      });
    });
  }

  function renderEvidence() {
    var box = host('be-evidence');
    if (!box) return Promise.resolve();
    return adapter.searchEvidence('').then(function (items) {
      clear(box);
      (items || []).forEach(function (e) {
        var c = card(box, e.id);
        line(c, 'run_id', e.runId || e.run_id || '-');
        line(c, 'reference', e.reference || '-');
        line(c, 'evidence_type', e.evidence_type || '-');
        line(c, 'summary', e.summary);
      });
    });
  }

  function renderSkipConditions() {
    var box = host('be-skip-condition');
    if (!box) return Promise.resolve();
    return adapter.getTaskGraph().then(function (graph) {
      clear(box);
      (graph.tasks || []).forEach(function (task) {
        var c = card(box, task.task_id + ' · ' + task.title);
        line(c, 'skip_condition', task.skip_condition || '-');
      });
    });
  }

  function renderCritiques() {
    var box = host('be-critiques');
    if (!box || !adapter.getCritiques) return Promise.resolve();
    return adapter.getCritiques().then(function (items) {
      clear(box);
      (items || []).forEach(function (item) {
        var c = card(box, item.critique_id + ' · ' + item.author_role + ' → ' + item.target_role);
        c.appendChild(badge(item.severity, item.severity === 'HIGH' ? 'fail' : 'warn'));
        line(c, 'concern', item.concern);
        line(c, 'reason', item.reason);
        line(c, 'suggested_fix', item.suggested_fix);
        line(c, 'source_refs', (item.source_refs || []).join(', ') || '-');
      });
    });
  }

  function renderDecomposition() {
    var box = host('be-decomposition');
    if (!box || !adapter.getDecompositionResult) return Promise.resolve();
    return adapter.getDecompositionResult().then(function (result) {
      clear(box);
      var c = card(box, result.spec_id);
      line(c, 'mode', result.mode);
      line(c, 'graph_id', result.graph_id);
      line(c, 'graph_version', result.graph_version);
      line(c, 'ordered_task_ids', (result.ordered_task_ids || []).join(', ') || '-');
      line(c, 'validation.valid', result.validation && result.validation.valid);
      Object.keys(result.task_metadata || {}).forEach(function (taskId) {
        line(c, 'task_metadata.' + taskId, JSON.stringify(result.task_metadata[taskId]));
      });
      (result.tasks || []).forEach(function (task) {
        line(c, 'task.' + task.task_id + '.planning', JSON.stringify(task.planning || {}));
      });
    });
  }

  function renderAcceptanceProposals() {
    var box = host('be-acceptance-proposals');
    if (!box || !adapter.getAcceptanceProposalResult) return Promise.resolve();
    return adapter.getAcceptanceProposalResult().then(function (result) {
      clear(box);
      var c = card(box, 'propose_acceptances()');
      c.appendChild(badge(result.status, 'ok'));
      line(c, 'reviewer', result.reviewer);
      line(c, 'questions', (result.questions || []).join('；') || '-');
      (result.proposals || []).forEach(function (proposal) {
        var item = card(c, proposal.requirement_id);
        line(item, 'normal_case', proposal.normal_case);
        line(item, 'boundary_case', proposal.boundary_case);
        line(item, 'failure_case', proposal.failure_case);
      });
    });
  }

  function refreshAfterModeChange(mode) {
    var flow = global.P5Flow;
    if (flow) {
      if (flow.refreshRunList) flow.refreshRunList();
      if (flow.refreshNodeRecords) flow.refreshNodeRecords();
      if (flow.refreshRunDetail) flow.refreshRunDetail();
      if (flow.reconnectEventStream) flow.reconnectEventStream();
    }
    var realtime = global.P5Realtime;
    if (mode === 'real' && realtime && !realtime.isRunning()) realtime.startRealtime();
  }

  function renderMode() {
    var box = host('be-mode');
    var button = host('be-toggle-mode');
    var toast = host('be-mode-toast');
    if (!box || !button) return;
    clear(box);
    var mode = adapter.getMode();
    line(box, '当前模式', mode);
    line(box, '接口基址', '/api');
    line(box, 'run_id', adapter.getRunId() || '(自动取最新运行)');
    line(box, 'token', adapter.getToken() ? '已设置' : '未设置（P6 未启用鉴权时可留空）');

    var tokenRow = el('div', 'p5-wb-line');
    tokenRow.appendChild(el('span', 'p5-wb-key', '设置 token'));
    var tokenInput = el('input', 'p5-wb-input');
    tokenInput.type = 'password';
    tokenInput.placeholder = 'P6_API_TOKEN（可选）';
    tokenInput.value = adapter.getToken() || '';
    var tokenButton = el('button', 'p5-wb-btn', '保存');
    tokenButton.onclick = function () {
      adapter.setToken(String(tokenInput.value || '').trim());
      renderMode();
      if (toast) toast.textContent = 'token 已保存，后续 /api/* 请求会自动携带。';
    };
    tokenRow.appendChild(tokenInput);
    tokenRow.appendChild(tokenButton);
    box.appendChild(tokenRow);

    button.textContent = mode === 'mock' ? '切换到 real 模式' : '切换到 mock 模式';
    button.onclick = function () {
      var next = adapter.getMode() === 'mock' ? 'real' : 'mock';
      adapter.setMode(next);
      renderMode();
      refreshAfterModeChange(next);
      if (toast) {
        toast.textContent = next === 'real'
          ? '已切换到 real 模式：已重拉运行列表并订阅 SSE 事件流。'
          : '已切换到 mock 模式：页面使用按后端契约构造的样例数据。';
      }
    };
  }

  function renderAll() {
    renderHealth();
    renderRounds();
    renderSnapshot();
    renderSkipConditions();
    renderCritiques();
    renderDecomposition();
    renderOpinions();
    renderAcceptanceProposals();
    renderQualityHistory();
    renderLedger();
    renderCheckpoints();
    renderArtifacts();
    renderEvidence();
    renderMode();
  }

  global.P5BackendView = Object.freeze({ renderAll: renderAll });

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})(typeof window !== 'undefined' ? window : globalThis);
