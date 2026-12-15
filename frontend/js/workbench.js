/**
 * P5-33 / P5-34 评审编排、执行台与版本审计页面
 *
 * 全部数据来自 frontend/mock/data.js，仅 mock 模式；不调用后端、不修改 adapter。
 * 所有按钮只做 UI 回调，状态保存在本文件局部变量中，刷新页面即恢复初始值。
 */
(function (global) {
  'use strict';

  var doc = global.document;
  if (!doc) return;

  var mock = global.P5Mock;
  if (!mock || !mock.designReviewMock || !mock.executionConsoleMock || !mock.versionAuditMock) return;

  var design = mock.designReviewMock;
  var consoleData = mock.executionConsoleMock;
  var audit = mock.versionAuditMock;

  var state = {
    selectedNode: design.impact.selectedNode,
    validationRun: false,
    trialRun: false,
    versionLocked: design.versionLock.status === 'LOCKED',
    paused: false,
    retryAdded: false,
    selectedRunId: audit.selectedRunId,
    evidenceQuery: audit.evidenceSearch.query,
    toasts: {}
  };

  function el(tag, cls, text) {
    var node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function host(id) {
    return doc.getElementById(id);
  }

  function badge(text, kind) {
    return el('span', 'p5-wb-badge' + (kind ? ' ' + kind : ''), text);
  }

  function line(parent, key, value) {
    var row = el('div', 'p5-wb-line');
    row.appendChild(el('span', 'p5-wb-key', key));
    row.appendChild(el('span', 'p5-wb-val', value === null || value === undefined ? '-' : String(value)));
    parent.appendChild(row);
  }

  function card(parent, title) {
    var box = el('div', 'p5-wb-card');
    if (title) box.appendChild(el('h4', null, title));
    parent.appendChild(box);
    return box;
  }

  function list(parent, items) {
    var ul = el('ul', 'p5-wb-list');
    (items || []).forEach(function (item) { ul.appendChild(el('li', null, item)); });
    parent.appendChild(ul);
    return ul;
  }

  function button(parent, label, onClick, cls) {
    var btn = el('button', 'p5-wb-btn' + (cls ? ' ' + cls : ''), label);
    btn.type = 'button';
    btn.addEventListener('click', onClick);
    parent.appendChild(btn);
    return btn;
  }

  function toast(pageId, text) {
    var box = host('wb-' + pageId + '-toast');
    if (box) box.textContent = text;
    state.toasts[pageId] = text;
  }

  function ensureToast(pageId) {
    var id = 'wb-' + pageId + '-toast';
    if (host(id)) return;
    var section = doc.querySelector('.page[data-page="' + pageId + '"]');
    if (!section) return;
    var box = el('div', 'p5-wb-toast');
    box.id = id;
    box.setAttribute('role', 'status');
    box.setAttribute('aria-live', 'polite');
    section.appendChild(box);
    if (state.toasts[pageId]) box.textContent = state.toasts[pageId];
  }

  function signoffKind(status) {
    return status === 'SIGNED_OFF' ? 'ok' : 'warn';
  }

  function statusKind(status) {
    if (status === 'COMPLETED' || status === 'PASSED' || status === 'SUCCEEDED' || status === 'LOCKED') return 'ok';
    if (status === 'FAILED' || status === 'REJECTED') return 'fail';
    if (status === 'RUNNING' || status === 'READY' || status === 'WAITING') return 'warn';
    return '';
  }

  function renderSignoff() {
    var box = host('wb-signoff');
    if (!box) return;
    clear(box);
    var s = design.signoff || {};
    var c = card(box, 'HandoffSignoff · ' + s.handoff_id);
    line(c, 'design_id', s.design_id);
    line(c, 'design_version', s.design_version);
    line(c, 'acknowledged_by', s.acknowledged_by);
    line(c, 'requirement_ids', (s.requirement_ids || []).join(', '));
    line(c, 'acceptance_ids', (s.acceptance_ids || []).join(', '));
    line(c, 'comment', s.comment);
  }

  function renderWbs() {
    var box = host('wb-wbs');
    if (!box) return;
    clear(box);
    (design.wbs || []).forEach(function (item) {
      var c = card(box, item.wbs_id + ' · ' + item.title);
      c.className = 'p5-wb-card' + (item.level === 2 ? ' p5-wb-indent' : '');
      line(c, 'level', item.level);
      line(c, 'node_type', item.node_type);
      line(c, 'parent_id', item.parent_id || '-');
      line(c, 'owner_role', item.owner_role);
      line(c, 'deliverable', item.deliverable);
      line(c, 'task_id', item.task_id || '-');
      line(c, 'requirement_ids', (item.requirement_ids || []).join(', ') || '-');
      line(c, 'acceptance_ids', (item.acceptance_ids || []).join(', ') || '-');
      line(c, 'test_ids', (item.test_ids || []).join(', ') || '-');
      line(c, 'acceptance_criteria', (item.acceptance_criteria || []).join('；') || '-');
      line(c, 'source_refs', (item.source_refs || []).join(', ') || '-');
    });
  }

  function renderTraceability() {
    var box = host('wb-traceability');
    if (!box) return;
    clear(box);
    (design.traceability || []).forEach(function (row) {
      var c = card(box, row.requirement_id + ' · ' + row.title);
      line(c, 'task_ids', (row.task_ids || []).join(', ') || '-');
      line(c, 'acceptance_ids', (row.acceptance_ids || []).join(', ') || '-');
      line(c, 'test_ids', (row.test_ids || []).join(', ') || '-');
      line(c, 'source_refs', (row.source_refs || []).join(', ') || '-');
    });
  }

  function renderNodes() {
    var box = host('wb-nodes');
    if (!box) return;
    clear(box);
    design.nodes.forEach(function (node) {
      var c = card(box, node.taskId + ' · ' + node.title);
      c.appendChild(badge(node.status, statusKind(node.status)));
      line(c, '依赖', (node.dependencies || []).join(', ') || '无');
      if (!node.editable) {
        line(c, '编辑', '已签收节点不可编辑');
        return;
      }
      button(c, state.selectedNode === node.taskId ? '已选中（点击查看影响）' : '查看变更影响', function () {
        state.selectedNode = node.taskId;
        renderNodes();
        renderImpact();
        toast('review', '已选中 ' + node.taskId + '，右侧展示其下游影响。');
      });
      button(c, '编辑节点（演示）', function () {
        toast('review', '已触发「编辑 ' + node.taskId + '」UI 回调：节点编辑接口待后端提供。');
      });
    });
  }

  function renderImpact() {
    var box = host('wb-impact');
    if (!box) return;
    clear(box);
    var c = card(box, '当前选中节点：' + state.selectedNode);
    line(c, '下游节点', design.impact.downstream.join(', '));
    line(c, '结论', design.impact.summary);
    button(c, '重新校验（演示）', function () {
      state.validationRun = true;
      renderValidation();
      toast('review', '校验已执行：结果见「校验结果」。');
    });
    button(c, '试运行（演示）', function () {
      state.trialRun = true;
      renderTrial();
      toast('review', '试运行已在隔离工作区完成：结果见「试运行」。');
    });
  }

  function renderValidation() {
    var box = host('wb-validation');
    if (!box) return;
    clear(box);
    var c = card(box, '校验状态');
    c.appendChild(badge(state.validationRun ? design.validation.status : 'NOT_RUN',
      state.validationRun ? 'ok' : 'warn'));
    design.validation.checks.forEach(function (check) {
      var row = el('div', 'p5-wb-line');
      row.appendChild(el('span', 'p5-wb-val', check.name));
      row.appendChild(badge(check.result, 'ok'));
      c.appendChild(row);
      line(c, '说明', check.detail);
    });
  }

  function renderTrial() {
    var box = host('wb-trial');
    if (!box) return;
    clear(box);
    var c = card(box, '试运行结果');
    c.appendChild(badge(state.trialRun ? 'COMPLETED' : design.trialRun.status,
      state.trialRun ? 'ok' : 'warn'));
    line(c, '说明', design.trialRun.note);
    (design.trialRun.results || []).forEach(function (r) {
      var row = el('div', 'p5-wb-line');
      row.appendChild(el('span', 'p5-wb-val', r.taskId));
      row.appendChild(badge(r.outcome, 'ok'));
      c.appendChild(row);
      line(c, '详情', r.detail);
    });
  }

  function renderLock() {
    var box = host('wb-lock');
    if (!box) return;
    clear(box);
    var c = card(box, '版本锁定');
    var lock = design.versionLock;
    c.appendChild(badge(state.versionLocked ? 'LOCKED' : 'UNLOCKED', state.versionLocked ? 'ok' : 'warn'));
    line(c, '模板版本', lock.templateVersion);
    line(c, '规格版本', lock.specVersion);
    line(c, '任务图版本', lock.graphVersion);
    line(c, '锁定人', lock.lockedBy);
    line(c, '锁定时间', lock.lockedAt);
    button(c, state.versionLocked ? '已锁定（演示）' : '锁定版本（演示）', function () {
      if (state.versionLocked) {
        toast('review', '当前版本已锁定；如需修改请新开一次运行。');
        return;
      }
      state.versionLocked = true;
      renderLock();
      toast('review', '已触发「锁定版本」UI 回调：版本锁定接口待后端提供。');
    }, state.versionLocked ? '' : 'danger');
  }

  function renderReview() {
    renderSignoff();
    renderWbs();
    renderTraceability();
    renderNodes();
    renderImpact();
    renderValidation();
    renderTrial();
    renderLock();
  }

  function renderProgress() {
    var box = host('wb-progress');
    if (!box) return;
    clear(box);
    var p = consoleData.progress;
    var c = card(box, consoleData.runId + ' · ' + consoleData.status);
    var bar = el('div', 'p5-wb-bar');
    var fill = el('span');
    fill.style.width = p.percent + '%';
    bar.appendChild(fill);
    c.appendChild(bar);
    line(c, '进度', p.completed + ' / ' + p.total + '（' + p.percent + '%）');
    line(c, '失败节点', p.failed);
    line(c, '暂停状态', state.paused ? '已暂停（不派发新节点）' : '运行中');
    button(c, '进入真实模型评审', function () {
      if (global.P5Flow) {
        try {
          global.P5Flow.startRun();
          toast('console', '已进入模型评审，请选择角色并发起调用。');
          return;
        } catch (error) {
          toast('console', error && error.message ? error.message : String(error));
          return;
        }
      }
      toast('console', '流程状态层未加载，无法启动执行。');
    });
  }

  function renderControls() {
    var box = host('wb-controls');
    if (!box) return;
    clear(box);
    var c = card(box, '执行控制（模拟演示）');
    consoleData.controls.forEach(function (ctrl) {
      button(c, ctrl.label, function () {
        if (ctrl.id === 'pause') {
          state.paused = true;
          renderProgress();
          toast('console', ctrl.label + '：' + ctrl.hint + '（暂停状态已在本页生效）。');
        } else if (ctrl.id === 'resume') {
          state.paused = false;
          renderProgress();
          toast('console', ctrl.label + '：' + ctrl.hint + '（已恢复调度）。');
        } else if (ctrl.id === 'retry') {
          if (global.P5Flow) {
            try {
              var attempt = global.P5Flow.retryNode();
              state.retryAdded = true;
              renderNodeStates();
              renderAttempts();
              toast('console', '已新增 attempt_no=' + attempt.attempt_no + ' 的重试记录，可在版本审计页回查同一运行。');
              return;
            } catch (error) {
              toast('console', error && error.message ? error.message : String(error));
              return;
            }
          }
          toast('console', '流程状态层未加载，无法重试。');
        } else {
          toast('console', ctrl.label + '：' + ctrl.hint + '（接口待后端提供）。');
        }
      }, ctrl.id === 'rollback' ? 'danger' : '');
    });
  }

  function renderNodeStates() {
    var box = host('wb-nodestates');
    if (!box) return;
    clear(box);
    consoleData.nodeStates.forEach(function (node) {
      var status = node.status;
      var attempt = node.attemptNo;
      var reason = node.reason;
      if (global.P5Flow && typeof global.P5Flow.getNodeRecords === 'function') {
        var records = global.P5Flow.getNodeRecords(node.taskId);
        if (records.length) {
          status = records[0].outcome || 'WAITING';
          attempt = records[0].attempt_no || node.attemptNo;
          reason = records[0].error ? records[0].error.message : null;
        }
      }
      var c = card(box, node.taskId + ' · ' + node.title);
      c.appendChild(badge(status, statusKind(status)));
      line(c, '尝试编号', attempt || '-');
      line(c, '产物', node.artifact || '-');
      if (reason) {
        line(c, '失败原因', reason);
        var reasonBtn = button(c, '查看失败原因', function () {}, 'danger');
        reasonBtn.setAttribute('data-flow-action', 'show-node-reason');
        reasonBtn.setAttribute('data-flow-node-id', node.taskId);
      }
      button(c, '查看节点详情（演示）', function () {
        if (global.P5Interact && typeof global.P5Interact.goToTrace === 'function') {
          global.P5Interact.goToTrace(node.taskId);
          toast('console', '已跳转到追踪页：' + node.taskId);
        } else {
          toast('console', '追踪页渲染器未加载，无法跳转：' + node.taskId);
        }
      });
    });
  }

  function renderLogs() {
    var box = host('wb-logs');
    if (!box) return;
    clear(box);
    consoleData.logs.forEach(function (log) {
      var c = card(box, log.time);
      c.appendChild(badge(log.level, log.level === 'ERROR' ? 'fail' : 'ok'));
      line(c, '内容', log.message);
    });
  }

  function renderArtifacts() {
    var box = host('wb-artifacts');
    if (!box) return;
    clear(box);
    var c = card(box, '产物引用');
    consoleData.artifacts.forEach(function (a) {
      line(c, a.taskId + ' #' + a.attemptNo, a.path + ' · ' + a.summary);
    });
    var searchCard = card(box, '证据检索');
    var input = el('input', 'p5-wb-input');
    input.type = 'text';
    input.value = state.evidenceQuery;
    input.placeholder = '输入证据关键词，例如 AGENT_TIMEOUT';
    searchCard.appendChild(input);
    button(searchCard, '检索（演示）', function () {
      state.evidenceQuery = input.value;
      renderEvidence();
      toast('console', '证据检索结果已更新，见「版本审计」页。');
    });
    list(searchCard, consoleData.evidenceIndex.map(function (e) {
      return e.id + ' · ' + e.nodeId + ' #' + e.attemptNo + ' · ' + e.summary;
    }));
  }

  function renderVerification() {
    var box = host('wb-verification');
    if (!box) return;
    clear(box);
    (consoleData.verificationReports || []).forEach(function (report) {
      var c = card(box, report.report_id + ' · ' + report.task_id + ' #' + report.attempt_no);
      c.appendChild(badge(report.status, report.status === 'PASSED' ? 'ok' : 'fail'));
      line(c, 'run_id', report.run_id);
      line(c, 'started_at', report.started_at);
      line(c, 'finished_at', report.finished_at);
      line(c, 'duration_ms', report.duration_ms);
      line(c, 'json_ref', report.json_ref);
      line(c, 'markdown_ref', report.markdown_ref);
      line(c, 'junit_ref', report.junit_ref || '-');
      line(c, 'workspace_ref', report.workspace_ref);

      (report.checks || []).forEach(function (check) {
        var checkCard = card(c, check.check_id + ' · ' + check.name);
        checkCard.appendChild(badge(check.status + ' / ' + check.kind,
          check.status === 'PASSED' ? 'ok' : 'fail'));
        line(checkCard, 'exit_code', check.exit_code);
        line(checkCard, 'duration_ms', check.duration_ms);
        line(checkCard, 'log_ref', check.log_ref);
        line(checkCard, 'summary', check.summary);
        line(checkCard, 'details', JSON.stringify(check.details || {}));
      });

      (report.tests || []).forEach(function (test) {
        var testCard = card(c, test.test_id + ' · ' + test.name);
        testCard.appendChild(badge(test.status, test.status === 'PASSED' ? 'ok' : 'fail'));
        line(testCard, 'duration_ms', test.duration_ms);
        line(testCard, 'message', test.message || '-');
        line(testCard, 'file', test.file);
      });

      var declared = report.declared_test_ids || {};
      line(c, 'declared_test_ids', Object.keys(declared).map(function (id) {
        return id + ' → ' + declared[id];
      }).join('；') || '-');
    });
  }

  function renderConsole() {
    renderProgress();
    renderControls();
    renderNodeStates();
    renderLogs();
    renderArtifacts();
    renderVerification();
  }

  function renderRuns() {
    var box = host('wb-runs');
    if (!box) return;
    clear(box);
    audit.runs.forEach(function (run) {
      var c = card(box, run.runId);
      c.appendChild(badge(run.status, statusKind(run.status)));
      line(c, '模板版本', run.templateVersion);
      line(c, '规格版本', run.specVersion);
      line(c, '开始时间', run.startedAt);
      line(c, '说明', run.note);
      button(c, state.selectedRunId === run.runId ? '当前运行' : '回查此运行（演示）', function () {
        state.selectedRunId = run.runId;
        renderRuns();
        toast('audit', '已切换到运行 ' + run.runId + '，尝试记录与门禁结论按同一运行展示。');
      }, state.selectedRunId === run.runId ? '' : 'danger');
    });
  }

  function renderAttempts() {
    var box = host('wb-attempts');
    if (!box) return;
    clear(box);
    var c = card(box, '运行 ' + state.selectedRunId + ' · 节点 P5-EXEC-001');
    audit.attempts.forEach(function (a) {
      if (state.retryAdded && a.attemptNo === 2) {
        var item = card(c, '第 ' + a.attemptNo + ' 次尝试（本页新增）');
        item.appendChild(badge(a.outcome, 'ok'));
        line(item, '开始时间', a.startedAt);
        line(item, '结束时间', a.finished_at || a.finishedAt);
        line(item, '结果', a.result && a.result.summary ? a.result.summary : '-');
        line(item, '证据引用', (a.evidenceRefs || []).join(', '));
        line(item, '说明', a.note);
        return;
      }
      var item = card(c, '第 ' + a.attemptNo + ' 次尝试');
      item.appendChild(badge(a.outcome, a.outcome === 'FAILED' ? 'fail' : 'ok'));
      line(item, '开始时间', a.startedAt);
      line(item, '结束时间', a.finishedAt);
      if (a.error) {
        line(item, '错误码', a.error.code);
        line(item, '错误说明', a.error.message);
      }
      line(item, '结果', a.result && a.result.summary ? a.result.summary : '-');
      line(item, '证据引用', (a.evidenceRefs || []).join(', '));
      line(item, '说明', a.note);
    });
    button(c, '在追踪页查看（演示）', function () {
      if (global.P5Interact && typeof global.P5Interact.goToTrace === 'function') {
        global.P5Interact.goToTrace('P5-EXEC-001');
        toast('audit', '已跳转到追踪页查看 P5-EXEC-001 的两次尝试。');
      } else {
        toast('audit', '追踪页渲染器未加载，无法跳转。');
      }
    });
  }

  function renderGate() {
    var box = host('wb-gate');
    if (!box) return;
    clear(box);
    var c = card(box, '门禁结论');
    c.appendChild(badge(audit.gate.decision, 'ok'));
    line(c, '分数', audit.gate.score);
    line(c, '判定时间', audit.gate.checkedAt);
    line(c, '说明', audit.gate.note);
  }

  function renderEvidence() {
    var box = host('wb-evidence');
    if (!box) return;
    clear(box);
    var c = card(box, '证据检索');
    var input = el('input', 'p5-wb-input');
    input.type = 'text';
    input.value = state.evidenceQuery;
    c.appendChild(input);
    button(c, '检索（演示）', function () {
      state.evidenceQuery = input.value;
      renderEvidence();
      toast('audit', '已按关键词「' + state.evidenceQuery + '」筛出证据。');
    });
    var query = (state.evidenceQuery || '').toLowerCase();
    var hits = (audit.evidenceSearch.hits || []).filter(function (h) {
      return !query || (h.summary + ' ' + h.id + ' ' + h.nodeId).toLowerCase().indexOf(query) >= 0;
    });
    if (!hits.length) {
      c.appendChild(el('div', 'p5-wb-line', '无匹配证据'));
      return;
    }
    hits.forEach(function (h) {
      var item = card(c, h.id + ' · ' + h.nodeId + ' #' + h.attemptNo);
      line(item, '运行', h.runId);
      line(item, '摘要', h.summary);
      button(item, '跳回原运行（演示）', function () {
        state.selectedRunId = h.runId;
        renderRuns();
        renderAttempts();
        toast('audit', '已跳回证据所属运行 ' + h.runId + '。');
      });
    });
  }

  function renderAudit() {
    renderRuns();
    renderAttempts();
    renderGate();
    renderEvidence();
  }

  function renderAll() {
    renderReview();
    renderConsole();
    renderAudit();
  }

  function init() {
    ['review', 'console', 'audit'].forEach(ensureToast);
    renderAll();
  }

  global.P5Workbench = Object.freeze({
    renderReview: renderReview,
    renderConsole: renderConsole,
    renderAudit: renderAudit,
    state: state
  });

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})(typeof window !== 'undefined' ? window : globalThis);
