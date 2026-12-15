/**
 * 编排工作台模板视图
 *
 * 按 scheduler-project/tools/workbench/编排工作台.html 的展示结构，
 * 使用 P5Adapter 读取现有 P1/P2/P3/P4/P6 契约数据，渲染流程状态、
 * 指标、任务卡、问题列表与排期甘特。仅展示，不改动契约数据。
 */
(function (global) {
  'use strict';

  var doc = global.document;
  if (!doc) return;
  var adapter = global.P5Adapter;
  if (!adapter) return;
  var mock = global.P5Mock || {};
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var selected = 'P6';

  var STAGES = [
    { id: 'P1', name: '设计规格', gate: 'G_P1_P2', out: 'idea_card' },
    { id: 'P2', name: '问题清单', gate: 'G_P2_P3', out: 'problem_list' },
    { id: 'P3', name: '讨论与冲突', gate: 'G_P3_P4', out: 'conflict_register' },
    { id: 'P4', name: '方案对比', gate: 'G_P4_P5', out: 'solution_comparison' },
    { id: 'P5', name: '评审打分', gate: 'G_P5_P6', out: 'review_sheet' },
    { id: 'P6', name: '任务分解', gate: 'G_P6_P7', out: 'TaskGraph / WBS' },
    { id: 'P7', name: '排期与基线', gate: 'G_P7_BASELINE', out: 'schedule / baseline' }
  ];

  function byId(id) { return doc.getElementById(id); }

  function el(tag, cls, text) {
    var node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgNode(tag, attrs) {
    var node = doc.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function esc(value) {
    return String(value === null || value === undefined ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function arr(value) {
    return Array.isArray(value) ? value : (value === null || value === undefined || value === '' ? [] : [value]);
  }

  function stageState(stageId, data) {
    var plan = (data.quality && data.quality.plan) || {};
    var graph = data.graph || { tasks: [] };
    var run = data.run || {};
    var validation = (mock.designReviewMock && mock.designReviewMock.validation) || {};
    var hasFailed = (graph.tasks || []).some(function (task) { return task.status === 'FAILED'; }) ||
      (run.node_runs || []).some(function (record) { return record.outcome === 'FAILED'; });

    if (stageId === 'P7') {
      if (hasFailed) return 'wait';
      if (run.status === 'COMPLETED') return 'pass';
      return 'run';
    }
    if (stageId === 'P6') {
      return validation.status === 'PASSED' && (graph.tasks || []).length ? 'pass' : 'block';
    }
    return plan.passed ? 'pass' : 'block';
  }

  function renderSpec(data) {
    var box = byId('tpl-spec');
    if (!box) return;
    var design = mock.designReviewMock || {};
    var trace = (mock.QUALITY_TRACE_MATRIX || []).map(function (row) {
      return row.requirement_id + ' ' + row.title;
    }).join('；');

    clear(box);
    [['PRD', design.prd_id],
      ['Design Spec', design.design_id],
      ['模板', design.template_id],
      ['功能追溯', trace || '无']].forEach(function (pair) {
      box.appendChild(el('span', null, pair[0]));
      box.appendChild(el('b', null, pair[1] || '-'));
    });
  }

  function renderPipe(data) {
    var box = byId('tpl-pipe');
    if (!box) return;
    clear(box);

    STAGES.forEach(function (stage) {
      var state = stageState(stage.id, data);
      var node = el('button', 'node' + (selected === stage.id ? ' selected' : ''));
      node.type = 'button';
      node.setAttribute('data-s', state);
      node.innerHTML =
        '<div class="ph"><span>' + esc(stage.id) + '</span><span class="dot"></span></div>' +
        '<div class="nm">' + esc(stage.name) + '</div>' +
        '<div class="st">' + esc(stage.gate) + '</div>';
      node.onclick = function () {
        selected = stage.id;
        renderPipe(data);
        renderDetail(data);
      };
      box.appendChild(node);
    });

    var hint = byId('tpl-pipe-hint');
    if (hint) hint.textContent = '点击阶段卡片查看门禁产物和检查项';
  }

  function renderDetail(data) {
    var box = byId('tpl-detail');
    if (!box) return;
    var stage = STAGES.filter(function (item) { return item.id === selected; })[0] || STAGES[0];
    var plan = (data.quality && data.quality.plan) || {};
    var run = data.run || {};
    var items = [];

    clear(box);
    box.appendChild(el('h3', null, stage.id + ' · ' + stage.name + ' → ' + stage.gate));
    box.appendChild(el('div', 'why', '阶段产物：' + stage.out +
      ' · 当前状态：' + stageState(stage.id, data)));

    if (stage.id === 'P7') {
      items.push({ ok: run.status !== 'FAILED', code: run.status || '-', text: '运行状态', detail: run.run_id || '-' });
      items.push({ ok: !!plan.passed, code: plan.decision || '-', text: '最终质量门禁', detail: 'score=' + (plan.score || 0) });
    } else if (stage.id === 'P6') {
      var validation = (mock.designReviewMock && mock.designReviewMock.validation) || {};
      arr(validation.checks).forEach(function (check) {
        items.push({ ok: check.result === 'PASSED', code: check.result, text: check.name, detail: check.detail });
      });
    } else {
      arr(data.history).slice(0, 3).forEach(function (item) {
        var assessment = item.assessment || {};
        items.push({
          ok: !!assessment.passed,
          code: assessment.decision || item.stage || '-',
          text: '质量历史 #' + item.sequence + ' · ' + (item.task_id || 'plan'),
          detail: 'score=' + (assessment.score || 0) + ' · ' + (item.created_at || '-')
        });
      });
    }

    var checks = el('div', 'checks');
    items.forEach(function (item) {
      var row = el('div', 'chk ' + (item.ok ? 'ok' : 'no'));
      row.appendChild(el('b', null, item.ok ? '✓' : '×'));
      var text = el('span', 'txt');
      text.appendChild(document.createTextNode(item.text));
      text.appendChild(el('span', 'cod', (item.code || '') + ' · ' + (item.detail || '')));
      row.appendChild(text);
      checks.appendChild(row);
    });
    box.appendChild(checks);
  }

  function renderMetrics(data) {
    var box = byId('tpl-metrics');
    if (!box) return;
    var graph = data.graph || { tasks: [] };
    var plan = (data.quality && data.quality.plan) || {};
    var ledger = data.ledger || {};
    var tasks = graph.tasks || [];
    var completed = tasks.filter(function (task) { return task.status === 'COMPLETED'; }).length;
    var failed = tasks.filter(function (task) { return task.status === 'FAILED'; }).length;
    var retries = arr(ledger.attempts).filter(function (attempt) {
      return attempt.retry_of !== null && attempt.retry_of !== undefined;
    }).length;

    clear(box);
    [
      ['任务数', tasks.length, ''],
      ['已完成', completed, ''],
      ['失败 / 重试', failed, '/ ' + retries],
      ['质量分', plan.score || 0, ''],
      ['调度波次', arr(data.rounds).length, '']
    ].forEach(function (metric, index) {
      var cell = el('div', 'metric' + (index === 3 ? ' cp' : ''));
      cell.appendChild(el('div', 'k', metric[0]));
      var value = el('div', 'v', metric[1]);
      value.appendChild(el('small', null, metric[2]));
      cell.appendChild(value);
      box.appendChild(cell);
    });
  }

  function renderDiff(data) {
    var box = byId('tpl-diff');
    if (!box) return;
    var graph = data.graph || { tasks: [] };
    var plan = (data.quality && data.quality.plan) || {};
    var tasks = graph.tasks || [];
    var completed = tasks.filter(function (task) { return task.status === 'COMPLETED'; }).length;
    var skipped = tasks.filter(function (task) { return !!task.skip_condition; }).length;
    var rounds = arr(data.rounds).length;

    clear(box);
    [
      ['相对基线：任务数', tasks.length, 6, ''],
      ['相对基线：已完成', completed, 3, ''],
      ['相对基线：质量分', plan.score || 0, 90, ''],
      ['相对基线：调度波次', rounds, 4, ''],
      ['跳过条件数', skipped, 0, '']
    ].forEach(function (cellData) {
      var cell = el('div', 'cell');
      cell.appendChild(el('div', 'k', cellData[0]));
      var current = Number(cellData[1]) || 0;
      var baseline = Number(cellData[2]) || 0;
      var cls = current === baseline ? 'same' : (current > baseline ? 'up' : 'down');
      cell.appendChild(el('div', 'v ' + cls, current + ' / ' + baseline + cellData[3]));
      box.appendChild(cell);
    });
  }

  function renderTaskTable(data) {
    var body = byId('tpl-task-body');
    if (!body) return;
    var graph = data.graph || { tasks: [] };
    var wbsByTask = {};
    arr(mock.designReviewMock && mock.designReviewMock.wbs).forEach(function (node) {
      if (node.task_id) wbsByTask[node.task_id] = node;
    });

    clear(body);
    (graph.tasks || []).forEach(function (task) {
      var wbs = wbsByTask[task.task_id] || {};
      var row = el('tr');
      var idCell = el('td');
      idCell.appendChild(el('span', 'tid', task.task_id));

      row.appendChild(idCell);
      row.appendChild(el('td', null, task.title));
      row.appendChild(el('td', null, task.role || '-'));
      row.appendChild(el('td', null, task.status || '-'));
      row.appendChild(el('td', null, task.priority));
      row.appendChild(el('td', null, arr(task.dependencies).join(', ') || '-'));
      row.appendChild(el('td', null, arr(wbs.requirement_ids).join(', ') || '-'));
      row.appendChild(el('td', null,
        arr(wbs.acceptance_criteria).join('；') || task.deliverable || '-'));
      row.appendChild(el('td', null, task.skip_condition || '-'));
      body.appendChild(row);
    });

    var hint = byId('tpl-task-hint');
    if (hint) hint.textContent = (graph.tasks || []).length + ' 个 TaskNode · 字段来自 TaskGraph';
  }

  function renderProblems(data) {
    var box = byId('tpl-problems');
    if (!box) return;
    var plan = (data.quality && data.quality.plan) || {};
    var ledger = data.ledger || {};
    var items = arr(plan.issues).map(function (issue) {
      return { type: 'err', code: issue.code || 'QUALITY', text: issue.message || '-', ref: issue.task_id || '-' };
    });

    arr(ledger.attempts).forEach(function (attempt) {
      if (attempt.status === 'FAILED') {
        items.push({
          type: 'warn',
          code: (attempt.error && attempt.error.code) || 'ATTEMPT_FAILED',
          text: attempt.task_id + ' 第 ' + attempt.attempt_no + ' 次执行失败',
          ref: attempt.report_ref || '-'
        });
      }
    });

    clear(box);
    if (!items.length) {
      items.push({ type: 'ok', code: 'PASS', text: '未发现阻断项，任务图可进入基线', ref: '-' });
    }
    items.forEach(function (item) {
      var msg = el('div', 'msg');
      msg.setAttribute('data-t', item.type);
      msg.appendChild(el('b', null, item.code));
      msg.appendChild(el('span', null, item.text));
      msg.appendChild(el('span', 'c', item.ref));
      box.appendChild(msg);
    });
  }

  function renderGantt(data) {
    var root = byId('tpl-gantt');
    if (!root) return;
    var graph = data.graph || { tasks: [] };
    var schedule = data.schedule || {};
    var tasks = (graph.tasks || []).filter(function (task) { return !!task.task_id; });
    var order = arr(schedule.ordered_task_ids).length
      ? schedule.ordered_task_ids
      : tasks.map(function (task) { return task.task_id; });
    var byIdMap = {};
    tasks.forEach(function (task) { byIdMap[task.task_id] = task; });

    var rowH = 34;
    var left = 154;
    var dayW = 84;
    var top = 28;
    var width = 1000;
    var height = top + tasks.length * rowH + 22;
    var fills = {
      PLANNED: '#94a3b8', WAITING: '#64748b', READY: '#38bdf8', RUNNING: '#f59e0b',
      REVIEW: '#a78bfa', COMPLETED: '#22c55e', FAILED: '#ef4444', PAUSED: '#eab308', CANCELLED: '#6b7280'
    };

    clear(root);
    root.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    root.setAttribute('width', '100%');
    root.setAttribute('height', String(height));

    for (var tick = 0; tick <= 5; tick++) {
      var x = left + tick * dayW;
      root.appendChild(svgNode('line', { x1: x, y1: top - 10, x2: x, y2: height - 10, stroke: 'rgba(148,163,184,.18)' }));
      var label = svgNode('text', { x: x, y: top - 14, 'class': 'tpl-axis' });
      label.textContent = 'W' + (tick + 1);
      root.appendChild(label);
    }

    tasks.forEach(function (task, index) {
      var start = order.indexOf(task.task_id);
      if (start < 0) start = index;
      arr(task.dependencies).forEach(function (dep) {
        var depIndex = order.indexOf(dep);
        if (depIndex < 0 || !byIdMap[dep]) return;
        var depDuration = Math.max(1, Math.round((byIdMap[dep].priority || 10) / 10));
        var x1 = left + (depIndex + depDuration) * dayW - 8;
        var y1 = top + depIndex * rowH + 10;
        var x2 = left + start * dayW + 4;
        var y2 = top + index * rowH + 10;
        root.appendChild(svgNode('path', {
          d: 'M ' + x1 + ' ' + y1 + ' C ' + ((x1 + x2) / 2) + ' ' + y1 + ' ' + ((x1 + x2) / 2) + ' ' + y2 + ' ' + x2 + ' ' + y2,
          fill: 'none', stroke: 'rgba(148,163,184,.35)', 'stroke-width': '1.2'
        }));
      });
    });

    tasks.forEach(function (task, index) {
      var y = top + index * rowH;
      var start = order.indexOf(task.task_id);
      if (start < 0) start = index;
      var duration = Math.max(1, Math.round((task.priority || 10) / 10));
      var x = left + start * dayW;

      var text = svgNode('text', { x: 12, y: y + 15, 'class': 'tpl-lbl' });
      text.textContent = task.task_id;
      root.appendChild(text);

      var rect = svgNode('rect', {
        x: x, y: y, width: Math.max(24, duration * dayW - 10), height: 20, rx: 2,
        fill: fills[task.status] || '#65707A', 'fill-opacity': '0.88'
      });
      var title = svgNode('title');
      title.textContent = task.task_id + ' · ' + task.title + ' · ' + task.status;
      rect.appendChild(title);
      root.appendChild(rect);

      var barText = svgNode('text', {
        x: x + 8, y: y + 14, fill: '#FFFFFF', 'font-size': '11', 'font-family': 'monospace'
      });
      barText.textContent = duration + 'w';
      root.appendChild(barText);
    });

    var hint = byId('tpl-gantt-hint');
    if (hint) hint.textContent = tasks.length + ' 个节点 · 按稳定拓扑顺序排布';
  }

  function renderRunState(data) {
    var pill = byId('tpl-run-pill');
    var meta = byId('tpl-run-meta');
    var run = data.run || {};
    if (pill) {
      pill.textContent = run.status || '-';
      var state = run.status === 'COMPLETED' ? 'ok'
        : run.status === 'FAILED' ? 'bad'
          : run.status === 'RUNNING' ? 'run' : 'wait';
      pill.setAttribute('data-s', state);
    }
    if (meta) meta.textContent = 'run ' + (run.run_id || '-') + ' · ' + adapter.getMode();
  }

  function renderAll() {
    return Promise.all([
      adapter.getTaskGraph(),
      adapter.getRunRecord(),
      adapter.getQualityResult(),
      adapter.getScheduleResult(),
      adapter.getLoopRounds ? adapter.getLoopRounds() : Promise.resolve([]),
      adapter.getQualityHistory ? adapter.getQualityHistory() : Promise.resolve([]),
      adapter.getAttemptLedger ? adapter.getAttemptLedger() : Promise.resolve({})
    ]).then(function (values) {
      var data = {
        graph: values[0] || { tasks: [] },
        run: values[1] || {},
        quality: values[2] || {},
        schedule: values[3] || {},
        rounds: values[4] || [],
        history: values[5] || [],
        ledger: values[6] || {}
      };
      renderRunState(data);
      renderSpec(data);
      renderPipe(data);
      renderDetail(data);
      renderMetrics(data);
      renderDiff(data);
      renderTaskTable(data);
      renderProblems(data);
      renderGantt(data);
      return data;
    });
  }

  global.P5TemplateView = Object.freeze({ renderAll: renderAll });

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})(typeof window !== 'undefined' ? window : globalThis);
