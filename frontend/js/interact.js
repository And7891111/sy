/**
 * P5-06 交互联动逻辑
 *
 * 加载顺序（由后续集成页统一引入）：
 *   schema.js -> mock/data.js -> adapter.js -> render.js -> interact.js
 *
 * 只通过 P5Adapter 读取数据，不直接访问 mock/data.js。
 * 不修改任何已有文件：DAG 节点在渲染完成后由 MutationObserver 追加绑定；
 * 筛选框在运行时插入；trace 页的单节点记录由本文件自行渲染到既有 slot。
 */
(function (global) {
  'use strict';

  var doc = global.document;
  if (!doc) return;

  var schema = global.P5Schema;
  var adapter = global.P5Adapter;
  if (!schema || !adapter) {
    throw new Error('P5Interact: 请先加载 schema.js、mock/data.js、adapter.js');
  }

  function injectStyles() {
    if (doc.getElementById('p5-interact-styles')) return;
    var style = doc.createElement('style');
    style.id = 'p5-interact-styles';
    style.textContent = [
      '#p5-status-filter{margin-bottom:12px;padding:8px 12px;font:inherit;font-size:14px;',
      'color:#e2e8f0;background:rgba(15,23,42,.7);border:1px solid rgba(148,163,184,.35);border-radius:8px;}',
      '#p5-filter-bar{display:flex;align-items:center;gap:10px;margin-bottom:12px;font-size:13px;color:#94a3b8;}',
      '.p5-node-selected rect{stroke:#fbbf24!important;stroke-width:4!important;filter:drop-shadow(0 0 8px #fbbf24);}',
      '.p5-node-pred rect{stroke:#38bdf8!important;stroke-width:3!important;}',
      '.p5-node-succ rect{stroke:#a78bfa!important;stroke-width:3!important;}',
      '.p5-link-hint{font-size:13px;color:#94a3b8;margin-bottom:10px;}',
      '.p5-trace-title{font-size:15px;color:#7dd3fc;margin-bottom:10px;}'
    ].join('');
    doc.head.appendChild(style);
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, cls, text) {
    var node = doc.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function statusLabel(status) {
    return schema.DISPLAY.TASK_STATUS_LABELS[status] || status;
  }

  function statusColor(status) {
    return schema.DISPLAY.TASK_STATUS_COLORS[status] || '#64748b';
  }

  function badge(status) {
    var span = el('span', 'p5-badge', statusLabel(status));
    span.style.background = statusColor(status) + '33';
    span.style.color = statusColor(status);
    span.style.border = '1px solid ' + statusColor(status) + '66';
    return span;
  }

  function js(value) {
    return value === null || value === undefined ? '-' : JSON.stringify(value);
  }

  function blockedReasonText(reasons) {
    if (!reasons || !reasons.length) return '-';
    var labels = schema.DISPLAY.BLOCKED_REASON_LABELS || {};
    return reasons.map(function (reason) {
      var parts = String(reason).split(':');
      var label = labels[parts[0]] || parts[0];
      return parts[1] ? '等待 ' + parts[1] + '（' + label + '）' : label;
    }).join('；');
  }

  function safeSnapshot(snapshot) {
    var hidden = schema.DISPLAY.SNAPSHOT_HIDDEN_KEYS || [];
    var copy = {};
    Object.keys(snapshot || {}).forEach(function (key) {
      if (hidden.indexOf(key) < 0) copy[key] = snapshot[key];
    });
    return copy;
  }

  function appendErrorDetails(parent, error) {
    if (!error) return;
    var labels = schema.DISPLAY.ERROR_CODE_LABELS || {};
    var code = error.code ? String(error.code) : 'UNKNOWN';
    row(parent, '错误码', labels[code] || code);
    row(parent, '说明', error.message);
    var details = error.details && typeof error.details === 'object' ? error.details : {};
    (schema.DISPLAY.ERROR_DETAIL_WHITELIST || []).forEach(function (key) {
      if (details[key] === undefined || details[key] === null) return;
      var value = Array.isArray(details[key]) ? details[key].join(', ') : String(details[key]);
      row(parent, key, value);
    });
  }

  function fmt(iso) {
    return iso ? String(iso).replace('T', ' ').replace('Z', '') : '-';
  }

  function row(parent, label, value) {
    var line = el('div', 'p5-row');
    line.appendChild(el('span', 'p5-key', label));
    line.appendChild(el('span', 'p5-val', value === null || value === undefined ? '-' : String(value)));
    parent.appendChild(line);
  }

  var selectedTaskId = null;

  function groupNodes() {
    var svg = doc.querySelector('#dag-container svg');
    if (!svg) return [];
    return Array.prototype.slice.call(svg.querySelectorAll('g[data-p5-task-id]'));
  }

  function clearHighlight() {
    groupNodes().forEach(function (group) {
      group.classList.remove('p5-node-selected', 'p5-node-pred', 'p5-node-succ');
    });
  }

  function highlight(taskId, predecessors, successors) {
    clearHighlight();
    groupNodes().forEach(function (group) {
      var id = group.getAttribute('data-p5-task-id');
      if (id === taskId) {
        group.classList.add('p5-node-selected');
      } else if (predecessors.indexOf(id) >= 0) {
        group.classList.add('p5-node-pred');
      } else if (successors.indexOf(id) >= 0) {
        group.classList.add('p5-node-succ');
      }
    });
  }

  function activatePage(pageId) {
    var buttons = doc.querySelectorAll('.nav-btn[data-page]');
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].classList.toggle('active', buttons[i].getAttribute('data-page') === pageId);
    }
    var pages = doc.querySelectorAll('.page[data-page]');
    for (var j = 0; j < pages.length; j++) {
      pages[j].classList.toggle('active', pages[j].getAttribute('data-page') === pageId);
    }
  }

  function renderSingleTrace(taskId) {
    var slot = doc.querySelector('[data-slot="trace"]');
    if (!slot) return Promise.resolve();
    return adapter.getNodeRecords().then(function (records) {
      var flowRecords = global.P5Flow && typeof global.P5Flow.getNodeRecords === 'function'
        ? global.P5Flow.getNodeRecords(taskId)
        : [];
      var matched = records.concat(flowRecords).filter(function (record) {
        return record.task_id === taskId;
      });
      clear(slot);
      slot.appendChild(el('div', 'p5-trace-title',
        '节点 ' + taskId + ' 的执行记录（' + matched.length + ' 条）'));
      if (!matched.length) {
        slot.appendChild(el('div', 'p5-link-hint', '该节点暂无执行记录'));
        return;
      }
      matched.forEach(function (record) {
        var card = el('div', 'p5-card');
        card.appendChild(el('h3', null,
          record.task_id + ' · 第 ' + record.attempt_no + ' 次尝试'));
        row(card, '运行编号', record.run_id);
        row(card, '任务编号', record.task_id);
        row(card, '尝试序号', record.attempt_no);
        row(card, '输入快照', js(safeSnapshot(record.input_snapshot)));
        row(card, '开始时间', fmt(record.started_at));
        row(card, '执行结果', record.outcome);
        row(card, '结束时间', fmt(record.finished_at));
        row(card, '结果摘要', js(record.result));
        appendErrorDetails(card, record.error);
        slot.appendChild(card);
      });
    });
  }

  function goToTrace(taskId) {
    activatePage('trace');
    return renderSingleTrace(taskId);
  }

  function onNodeClick(taskId) {
    selectedTaskId = taskId;
    adapter.getTaskGraph().then(function (graph) {
      var predecessors = [];
      var successors = [];
      graph.tasks.forEach(function (task) {
        if (task.task_id === taskId) {
          predecessors = task.dependencies.slice();
        }
        if (task.dependencies.indexOf(taskId) >= 0) {
          successors.push(task.task_id);
        }
      });
      highlight(taskId, predecessors, successors);
      var hint = '已选中 ' + taskId +
        '（前驱：' + (predecessors.join(', ') || '无') +
        '；后继：' + (successors.join(', ') || '无') + '）';
      var dagSlot = doc.getElementById('dag-container');
      if (dagSlot) dagSlot.setAttribute('title', hint);
      global.setTimeout(function () { goToTrace(taskId); }, 600);
    });
  }

  function bindDagNodes() {
    var svg = doc.querySelector('#dag-container svg');
    if (!svg) return;
    var groups = svg.querySelectorAll('g');
    for (var i = 0; i < groups.length; i++) {
      var group = groups[i];
      if (group.getAttribute('data-p5-bound')) continue;
      var texts = group.querySelectorAll('text');
      if (!texts.length) continue;
      var taskId = texts[0].textContent;
      if (!taskId) continue;
      group.setAttribute('data-p5-task-id', taskId);
      group.setAttribute('data-p5-bound', '1');
      group.style.cursor = 'pointer';
      group.addEventListener('click', function () {
        onNodeClick(this.getAttribute('data-p5-task-id'));
      });
    }
    if (selectedTaskId) {
      adapter.getTaskGraph().then(function (graph) {
        var predecessors = [];
        var successors = [];
        graph.tasks.forEach(function (task) {
          if (task.task_id === selectedTaskId) {
            predecessors = task.dependencies.slice();
          }
          if (task.dependencies.indexOf(selectedTaskId) >= 0) {
            successors.push(task.task_id);
          }
        });
        highlight(selectedTaskId, predecessors, successors);
      });
    }
  }

  function renderFilteredBoard(status) {
    var board = doc.getElementById('task-board');
    if (!board) return Promise.resolve();
    return Promise.all([adapter.getTaskGraph(), adapter.getScheduleResult()]).then(function (data) {
      var graph = data[0];
      var schedule = data[1];
      var tasks = status === 'ALL'
        ? graph.tasks
        : graph.tasks.filter(function (task) { return task.status === status; });
      clear(board);
      var table = el('table', 'p5-table');
      var thead = el('thead');
      var headRow = el('tr');
      ['任务编号', '标题', '角色', '状态', '优先级', '依赖', '阻塞原因'].forEach(function (title) {
        headRow.appendChild(el('th', null, title));
      });
      thead.appendChild(headRow);
      table.appendChild(thead);

      var tbody = el('tbody');
      tasks.forEach(function (task) {
        var tr = el('tr');
        tr.appendChild(el('td', null, task.task_id));
        tr.appendChild(el('td', null, task.title));
        tr.appendChild(el('td', null, task.role));
        var statusCell = el('td');
        statusCell.appendChild(badge(task.status));
        tr.appendChild(statusCell);
        tr.appendChild(el('td', null, task.priority));
        tr.appendChild(el('td', null, task.dependencies.join(', ') || '-'));
        var blocked = blockedReasonText(schedule.blocked_reasons && schedule.blocked_reasons[task.task_id]);
        var blockedCell = el('td', null, blocked);
        if (blocked !== '-') blockedCell.style.color = '#fbbf24';
        tr.appendChild(blockedCell);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      board.appendChild(table);
    });
  }

  function setupBoardFilter() {
    var board = doc.getElementById('task-board');
    if (!board || doc.getElementById('p5-status-filter')) return;
    var bar = el('div', 'p5-filter-bar');
    bar.id = 'p5-filter-bar';
    bar.appendChild(el('span', null, '状态筛选'));
    var select = el('select');
    select.id = 'p5-status-filter';
    var all = el('option', null, '全部状态');
    all.value = 'ALL';
    select.appendChild(all);
    schema.ENUMS.TASK_STATUS.forEach(function (status) {
      var option = el('option', null, statusLabel(status) + '（' + status + '）');
      option.value = status;
      select.appendChild(option);
    });
    select.addEventListener('change', function () {
      renderFilteredBoard(this.value);
    });
    bar.appendChild(select);
    board.parentNode.insertBefore(bar, board);
  }

  function init() {
    injectStyles();
    setupBoardFilter();
    var dagSlot = doc.getElementById('dag-container');
    if (dagSlot && global.MutationObserver) {
      var observer = new global.MutationObserver(function () { bindDagNodes(); });
      observer.observe(dagSlot, { childList: true, subtree: true });
    }
    bindDagNodes();
  }

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  global.P5Interact = Object.freeze({
    onNodeClick: onNodeClick,
    renderFilteredBoard: renderFilteredBoard,
    goToTrace: goToTrace
  });
})(typeof window !== 'undefined' ? window : globalThis);
