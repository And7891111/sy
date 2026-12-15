/**
 * P5-05 页面渲染逻辑
 *
 * 加载顺序（由后续集成页统一引入）：
 *   schema.js -> mock/data.js -> adapter.js -> render.js
 *
 * 数据只通过 P5Adapter 的四个异步接口获取，页面不直接读取 mock/data.js。
 * 每个页面一个独立渲染函数；切换导航时自动拉取并渲染。
 * 本文件不修改 index.html：导航监听器以追加方式绑定，与原有切换逻辑并存。
 */
(function (global) {
  'use strict';

  var doc = global.document;
  if (!doc) return;

  var schema = global.P5Schema;
  var adapter = global.P5Adapter;
  if (!schema || !adapter) {
    throw new Error('P5Render: 请先加载 schema.js、mock/data.js、adapter.js');
  }

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var draftSpec = null;

  function injectStyles() {
    if (doc.getElementById('p5-render-styles')) return;
    var style = doc.createElement('style');
    style.id = 'p5-render-styles';
    style.textContent = [
      '.p5-card{background:rgba(15,23,42,.45);border:1px solid rgba(148,163,184,.2);border-radius:10px;padding:14px 16px;margin-bottom:12px;}',
      '.p5-card h3{font-size:15px;margin:0 0 10px;color:#7dd3fc;}',
      '.p5-row{display:flex;gap:12px;padding:5px 0;border-bottom:1px solid rgba(148,163,184,.1);font-size:14px;}',
      '.p5-row:last-child{border-bottom:none;}',
      '.p5-key{flex:0 0 120px;color:#94a3b8;}',
      '.p5-val{flex:1;color:#e2e8f0;word-break:break-word;}',
      '.p5-table{width:100%;border-collapse:collapse;font-size:13px;}',
      '.p5-table th,.p5-table td{padding:8px 10px;text-align:left;border-bottom:1px solid rgba(148,163,184,.18);}',
      '.p5-table th{color:#94a3b8;font-weight:600;}',
      '.p5-badge{display:inline-block;padding:2px 8px;border-radius:6px;font-size:12px;}',
      '.p5-legend-item{display:flex;align-items:center;gap:8px;font-size:13px;padding:4px 0;}',
      '.p5-dot{width:10px;height:10px;border-radius:50%;display:inline-block;}',
      '.p5-mono{font-family:Consolas,Monaco,monospace;font-size:12px;color:#94a3b8;margin:4px 0;}',
      '.p5-event{background:rgba(15,23,42,.45);border:1px solid rgba(148,163,184,.2);border-radius:10px;padding:12px 14px;margin-bottom:10px;}',
      '.p5-event-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;}',
      '.p5-seq{font-family:Consolas,monospace;color:#7dd3fc;font-size:13px;}',
      '.p5-time{font-size:12px;color:#94a3b8;margin-left:auto;}',
      '.p5-payload{white-space:pre-wrap;word-break:break-word;font-family:Consolas,monospace;font-size:12px;color:#cbd5e1;margin:6px 0 0;}',
      '.p5-error{color:#f87171;font-size:14px;}',
      '.p5-action,.p5-link{font:inherit;font-size:12px;cursor:pointer;padding:6px 10px;margin:8px 6px 0 0;border-radius:6px;color:#7dd3fc;background:rgba(56,189,248,.12);border:1px solid rgba(125,211,252,.45);}',
      '.p5-warn{color:#fbbf24;font-size:13px;padding:4px 0;}',
      '.p5-error-icon{display:inline-flex;width:22px;height:22px;align-items:center;justify-content:center;border-radius:6px;background:rgba(248,113,113,.16);color:#f87171;font-weight:700;margin-right:8px;}',
      '.p5-trace-table{table-layout:fixed;width:100%;font-size:12px;overflow:hidden;}',
      '.p5-trace-table th,.p5-trace-table td{padding:8px;text-align:left;vertical-align:top;white-space:normal;word-break:break-word;overflow-wrap:anywhere;border-bottom:1px solid rgba(148,163,184,.18);}',
      '.p5-trace-table th{color:#94a3b8;font-weight:600;background:rgba(15,23,42,.35);}',
      '.p5-status-pass{color:#22c55e;font-weight:700;}',
      '.p5-status-fail{color:#f87171;font-weight:700;}',
      '.p5-status-approved{display:inline-block;padding:2px 6px;border-radius:6px;color:#7dd3fc;background:rgba(56,189,248,.16);font-weight:700;}',
      '.p5-blocked{color:#fbbf24;font-size:12px;}',
      '.p5-form-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;}',
      '.p5-field{display:flex;flex-direction:column;gap:6px;font-size:13px;color:#94a3b8;}',
      '.p5-field-full{grid-column:1 / -1;}',
      '.p5-input,.p5-textarea{width:100%;box-sizing:border-box;padding:8px 10px;border-radius:6px;border:1px solid rgba(148,163,184,.35);background:rgba(15,23,42,.7);color:#e2e8f0;font:inherit;font-size:13px;}',
      '.p5-textarea{min-height:90px;line-height:1.5;resize:vertical;}',
      '.p5-hint{font-size:12px;color:#94a3b8;line-height:1.6;}',
      '.p5-preview{white-space:pre-wrap;word-break:break-word;font-family:Consolas,Monaco,monospace;font-size:12px;color:#cbd5e1;background:rgba(15,23,42,.7);border:1px solid rgba(148,163,184,.2);border-radius:8px;padding:10px;max-height:260px;overflow:auto;}',
      '.p5-form-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center;}',
      '.p5-action:disabled{opacity:.45;cursor:not-allowed;}'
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

  function row(parent, label, value) {
    var line = el('div', 'p5-row');
    line.appendChild(el('span', 'p5-key', label));
    line.appendChild(el('span', 'p5-val', value === null || value === undefined ? '-' : String(value)));
    parent.appendChild(line);
  }

  function statusLabel(status) {
    return schema.DISPLAY.TASK_STATUS_LABELS[status] || status;
  }

  function statusColor(status) {
    return schema.DISPLAY.TASK_STATUS_COLORS[status] || '#94a3b8';
  }

  function eventLabel(type) {
    return schema.DISPLAY.EVENT_TYPE_LABELS[type] || type;
  }

  function fmt(iso) {
    return iso ? String(iso).replace('T', ' ').replace('Z', '') : '-';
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

  function statusCellText(value) {
    var text = value === undefined || value === null || value === '' ? '-' : String(value);
    var cls = '';
    if (text === 'PASS') cls = 'p5-status-pass';
    if (text === 'FAIL') cls = 'p5-status-fail';
    if (text === 'APPROVED') cls = 'p5-status-approved';
    return el('span', cls || null, text);
  }

  function blockedMatrixText(value) {
    if (!value) return '-';
    if (Array.isArray(value)) return blockedReasonText(value);
    if (typeof value === 'object') {
      var parts = [];
      Object.keys(value).forEach(function (taskId) {
        parts.push(taskId + '：' + blockedReasonText(value[taskId]));
      });
      return parts.join('；') || '-';
    }
    return String(value);
  }

  function safeSnapshot(snapshot) {
    var hidden = schema.DISPLAY.SNAPSHOT_HIDDEN_KEYS || [];
    var copy = {};
    Object.keys(snapshot || {}).forEach(function (key) {
      if (hidden.indexOf(key) < 0) copy[key] = snapshot[key];
    });
    return copy;
  }

  function renderErrorDetails(parent, error) {
    var code = error && error.code ? String(error.code) : 'UNKNOWN';
    var labels = schema.DISPLAY.ERROR_CODE_LABELS || {};
    var icons = schema.DISPLAY.ERROR_CODE_ICONS || {};
    var head = el('div', 'p5-event-head');
    head.appendChild(el('span', 'p5-error-icon', icons[code] || '!'));
    head.appendChild(el('span', null, labels[code] || code));
    parent.appendChild(head);
    row(parent, '错误码', code);
    row(parent, '说明', error && error.message);
    if (error && error.attempt_no !== undefined) row(parent, '尝试序号', error.attempt_no);
    if (error && error.retry_limit !== undefined) row(parent, '重试上限', error.retry_limit);

    var details = error && error.details && typeof error.details === 'object'
      ? error.details : {};
    var whitelist = schema.DISPLAY.ERROR_DETAIL_WHITELIST || [];
    var targets = [];
    whitelist.forEach(function (key) {
      if (details[key] === undefined || details[key] === null) return;
      var value = Array.isArray(details[key]) ? details[key].join(', ') : String(details[key]);
      row(parent, key, value);
      if (key === 'task_id' || key === 'missing_dependency_id') targets.push(String(details[key]));
      if (key === 'cycle_task_ids' && Array.isArray(details[key])) targets = targets.concat(details[key]);
    });

    if (targets.length) {
      var link = el('button', 'p5-link', '定位追踪');
      link.type = 'button';
      link.addEventListener('click', function () {
        if (global.P5Interact && global.P5Interact.goToTrace) {
          global.P5Interact.goToTrace(targets[0]);
        }
      });
      parent.appendChild(link);
    }
  }

  function downloadJson(filename, payload) {
    var text = JSON.stringify(payload, null, 2);
    var blob = new Blob([text], { type: 'application/json;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var link = doc.createElement('a');
    link.href = url;
    link.download = filename;
    doc.body.appendChild(link);
    link.click();
    doc.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  function utf8ByteLength(text) {
    try {
      return new Blob([text], { type: 'text/plain;charset=utf-8' }).size;
    } catch (error) {
      return String(text).length;
    }
  }

  function parseOptionalObject(text, label) {
    var value = String(text || '').trim();
    if (!value) return {};
    var parsed;
    try {
      parsed = JSON.parse(value);
    } catch (error) {
      throw new Error(label + '不是合法 JSON：' + error.message);
    }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error(label + '必须是 JSON 对象');
    }
    return parsed;
  }

  function parseStageList(text) {
    var value = String(text || '').trim();
    if (!value) return [];
    var parsed;
    try {
      parsed = JSON.parse(value);
    } catch (error) {
      throw new Error('阶段（stages）不是合法 JSON：' + error.message);
    }
    if (!Array.isArray(parsed)) {
      throw new Error('阶段（stages）必须是 JSON 数组');
    }
    return parsed.map(function (stage, index) {
      if (!stage || typeof stage !== 'object' || Array.isArray(stage)) {
        throw new Error('第 ' + (index + 1) + ' 个阶段必须是对象');
      }
      var name = String(stage.name || '').trim();
      var role = String(stage.role || '').trim();
      if (!name || !role) {
        throw new Error('第 ' + (index + 1) + ' 个阶段缺少 name 或 role');
      }
      var dependsRaw = stage.depends_on === undefined || stage.depends_on === null
        ? [] : stage.depends_on;
      var dependsOn = Array.isArray(dependsRaw) ? dependsRaw : [dependsRaw];
      var priority = Number(stage.priority);
      return {
        stage_id: String(stage.stage_id || ('S-' + ('0' + (index + 1)).slice(-2))).trim(),
        name: name,
        role: role,
        deliverable: String(stage.deliverable || '').trim(),
        depends_on: dependsOn.map(function (dep) { return String(dep).trim(); }).filter(Boolean),
        optional: Boolean(stage.optional),
        priority: isFinite(priority) ? priority : 100
      };
    });
  }

  function buildConfirmedSpec(values) {
    var errors = [];
    var specId = String(values.specId || '').trim();
    var title = String(values.title || '').trim();
    var description = String(values.description || '').trim();
    var stagesText = String(values.stages || '').trim();
    if (!specId) errors.push('规格编号（spec_id）必填');
    if (!title) errors.push('标题（title）必填');
    if (!description && !stagesText) {
      errors.push('需求正文（description）与阶段（stages）至少填写一项');
    }
    if (errors.length) throw new Error(errors.join('；'));

    var spec = {
      spec_id: specId,
      title: title,
      description: description,
      stages: parseStageList(stagesText),
      context: {}
    };
    var rawContext = parseOptionalObject(values.context, 'context');
    Object.keys(rawContext).forEach(function (key) {
      spec.context[String(key)] = String(rawContext[key]);
    });

    var size = utf8ByteLength(JSON.stringify(spec));
    if (size > 128 * 1024) {
      throw new Error('规格 JSON 超过 128KB 上限（当前 ' + size + ' 字节）');
    }
    return spec;
  }

  function addField(parent, label, tag, options) {
    options = options || {};
    var wrap = el('div', 'p5-field' + (options.full ? ' p5-field-full' : ''));
    var labelNode = el('label', null, label);
    var input = el(tag, tag === 'textarea' ? 'p5-textarea' : 'p5-input');
    if (options.id) {
      input.id = options.id;
      labelNode.htmlFor = options.id;
    }
    if (options.placeholder) input.placeholder = options.placeholder;
    if (options.value !== undefined && options.value !== null) input.value = options.value;
    if (options.rows && tag === 'textarea') input.rows = options.rows;
    wrap.appendChild(labelNode);
    wrap.appendChild(input);
    if (options.hint) wrap.appendChild(el('div', 'p5-hint', options.hint));
    parent.appendChild(wrap);
    return input;
  }

  function confirmedSpecFromGraph(graph) {
    var stageIds = {};
    graph.tasks.forEach(function (task, index) {
      stageIds[task.task_id] = 'S-' + ('0' + (index + 1)).slice(-2);
    });
    var specTask = graph.tasks[1] || graph.tasks[0] || {};
    return {
      spec_id: 'SPEC-' + String(graph.graph_id || 'P5').replace(/[^A-Za-z0-9_-]/g, '-'),
      title: specTask.title || '未命名规格',
      description: '由 P5 规格确认页导出：' + (specTask.deliverable || specTask.title || ''),
      stages: graph.tasks.map(function (task) {
        return {
          stage_id: stageIds[task.task_id],
          name: task.title,
          role: task.role,
          deliverable: task.deliverable || '',
          depends_on: (task.dependencies || []).map(function (dep) {
            return stageIds[dep] || dep;
          }),
          optional: false,
          priority: task.priority
        };
      }),
      context: {}
    };
  }

  function badge(status) {
    var span = el('span', 'p5-badge', statusLabel(status));
    span.style.background = statusColor(status) + '33';
    span.style.color = statusColor(status);
    span.style.border = '1px solid ' + statusColor(status) + '66';
    return span;
  }

  function renderProject() {
    var slot = doc.querySelector('[data-slot="project"]');
    if (!slot) return Promise.resolve();
    return Promise.all([adapter.getTaskGraph(), adapter.getRunRecord()]).then(function (data) {
      var graph = data[0];
      var run = data[1];
      clear(slot);

      var base = el('div', 'p5-card');
      base.appendChild(el('h3', null, '项目概览'));
      row(base, '图编号', graph.graph_id);
      row(base, '图版本', graph.version);
      row(base, '任务数', graph.tasks.length);
      row(base, '运行编号', run.run_id);
      row(base, '运行状态', run.status);
      row(base, '创建时间', fmt(run.created_at));
      slot.appendChild(base);

      var counts = {};
      graph.tasks.forEach(function (task) {
        counts[task.status] = (counts[task.status] || 0) + 1;
      });
      var stat = el('div', 'p5-card');
      stat.appendChild(el('h3', null, '状态分布'));
      schema.ENUMS.TASK_STATUS.forEach(function (status) {
        if (counts[status]) row(stat, statusLabel(status), counts[status]);
      });
      slot.appendChild(stat);
    });
  }

  function renderRequirement() {
    var slot = doc.getElementById('form-area');
    if (!slot) return Promise.resolve();
    clear(slot);

    var intro = el('div', 'p5-card');
    intro.appendChild(el('h3', null, '需求录入'));
    intro.appendChild(el('div', 'p5-hint',
      '填写需求后生成 ConfirmedSpec JSON。当前为本地生成；真实分解仍依赖 P2 分解器接入与 P6 提交接口。'));
    slot.appendChild(intro);

    var card = el('div', 'p5-card');
    var grid = el('div', 'p5-form-grid');
    var specIdInput = addField(grid, '规格编号（spec_id）', 'input', {
      id: 'p5-spec-id', value: 'SPEC-LOCAL-001'
    });
    var titleInput = addField(grid, '标题（title）', 'input', {
      id: 'p5-spec-title', placeholder: '例如：实现代码评审辅助平台'
    });
    var descriptionInput = addField(grid, '需求正文（description）', 'textarea', {
      id: 'p5-spec-description', full: true, rows: 5,
      placeholder: '直接输入需求描述，例如：输入一句需求，系统生成任务图并展示执行结果。'
    });
    var stagesInput = addField(grid, '阶段（stages，JSON 数组，可选）', 'textarea', {
      id: 'p5-spec-stages', full: true, rows: 4,
      placeholder: '[{"stage_id":"S-01","name":"需求分析与范围确认","role":"pm","deliverable":"需求说明与验收标准"}]',
      hint: '留空时仅按需求正文生成规格；填写时每项至少包含 name 和 role。'
    });
    var contextInput = addField(grid, '上下文（context，JSON 对象，可选）', 'textarea', {
      id: 'p5-spec-context', full: true, rows: 3,
      placeholder: '{"project":"agentcode-multiagent"}'
    });
    card.appendChild(grid);

    var actions = el('div', 'p5-form-actions');
    var generateButton = el('button', 'p5-action', '生成 ConfirmedSpec JSON');
    generateButton.type = 'button';
    var exportButton = el('button', 'p5-action', '导出 ConfirmedSpec JSON');
    exportButton.type = 'button';
    exportButton.disabled = true;
    var resetButton = el('button', 'p5-link', '清空');
    resetButton.type = 'button';
    actions.appendChild(generateButton);
    actions.appendChild(exportButton);
    actions.appendChild(resetButton);
    card.appendChild(actions);

    var message = el('div', 'p5-hint');
    card.appendChild(message);
    var preview = el('pre', 'p5-preview', '尚未生成规格 JSON。');
    card.appendChild(preview);
    slot.appendChild(card);

    var currentSpec = null;
    generateButton.addEventListener('click', function () {
      message.textContent = '';
      try {
        currentSpec = buildConfirmedSpec({
          specId: specIdInput.value,
          title: titleInput.value,
          description: descriptionInput.value,
          stages: stagesInput.value,
          context: contextInput.value
        });
        draftSpec = currentSpec;
        preview.textContent = JSON.stringify(currentSpec, null, 2);
        exportButton.disabled = false;
        message.textContent = '生成成功。可导出 JSON；规格确认页也会使用这份草稿。';
      } catch (error) {
        currentSpec = null;
        draftSpec = null;
        preview.textContent = '尚未生成规格 JSON。';
        exportButton.disabled = true;
        message.textContent = '校验失败：' + error.message;
      }
    });

    exportButton.addEventListener('click', function () {
      if (!currentSpec) return;
      var name = String(currentSpec.spec_id || 'confirmed-spec').replace(/[^A-Za-z0-9_-]/g, '-');
      downloadJson(name + '.json', currentSpec);
    });

    resetButton.addEventListener('click', function () {
      currentSpec = null;
      draftSpec = null;
      specIdInput.value = 'SPEC-LOCAL-001';
      titleInput.value = '';
      descriptionInput.value = '';
      stagesInput.value = '';
      contextInput.value = '';
      preview.textContent = '尚未生成规格 JSON。';
      exportButton.disabled = true;
      message.textContent = '已清空。';
    });

    return Promise.resolve();
  }

  function renderSpec() {
    var slot = doc.querySelector('[data-slot="spec"]');
    if (!slot) return Promise.resolve();
    return adapter.getTaskGraph().then(function (graph) {
      clear(slot);
      var task = graph.tasks[1];
      var card = el('div', 'p5-card');
      card.appendChild(el('h3', null, '规格确认结果'));
      row(card, '任务编号', task.task_id);
      row(card, '标题', task.title);
      row(card, '预期产物', task.deliverable);
      row(card, '前置任务', task.dependencies.join(', ') || '-');
      row(card, '当前状态', statusLabel(task.status));
      card.appendChild(el('div', 'p5-hint', draftSpec
        ? '当前导出使用需求录入页生成的 ConfirmedSpec 草稿。'
        : '当前导出从 TaskGraph 反推；可在需求录入页直接填写需求生成规格。'));
      var exportButton = el('button', 'p5-action', '导出 ConfirmedSpec JSON');
      exportButton.type = 'button';
      exportButton.addEventListener('click', function () {
        downloadJson('confirmed-spec.json', draftSpec || confirmedSpecFromGraph(graph));
      });
      card.appendChild(exportButton);
      slot.appendChild(card);

      var list = el('div', 'p5-card');
      list.appendChild(el('h3', null, '规格对应任务清单'));
      graph.tasks.forEach(function (item) {
        var line = el('div', 'p5-row');
        line.appendChild(el('span', 'p5-key', item.task_id));
        line.appendChild(el('span', 'p5-val', item.title + ' · ' + (item.deliverable || '-')));
        list.appendChild(line);
      });
      slot.appendChild(list);
    });
  }

  function renderBoard() {
    var board = doc.getElementById('task-board');
    var panel = doc.getElementById('status-panel');
    if (!board || !panel) return Promise.resolve();
    return Promise.all([adapter.getTaskGraph(), adapter.getScheduleResult()]).then(function (data) {
      var graph = data[0];
      var schedule = data[1];
      clear(board);
      var table = el('table', 'p5-table');
      var thead = el('thead');
      var headRow = el('tr');
      ['任务编号', '标题', '角色', '状态', '优先级', '依赖', '跳过条件', '阻塞原因'].forEach(function (title) {
        headRow.appendChild(el('th', null, title));
      });
      thead.appendChild(headRow);
      table.appendChild(thead);

      var tbody = el('tbody');
      graph.tasks.forEach(function (task) {
        var tr = el('tr');
        tr.appendChild(el('td', null, task.task_id));
        tr.appendChild(el('td', null, task.title));
        tr.appendChild(el('td', null, task.role));
        var statusCell = el('td');
        statusCell.appendChild(badge(task.status));
        tr.appendChild(statusCell);
        tr.appendChild(el('td', null, task.priority));
        tr.appendChild(el('td', null, task.dependencies.join(', ') || '-'));
        var skipCell = el('td', null, task.skip_condition || '-');
        if (task.skip_condition) skipCell.style.color = '#7dd3fc';
        tr.appendChild(skipCell);
        var blocked = blockedReasonText(schedule.blocked_reasons && schedule.blocked_reasons[task.task_id]);
        var blockedCell = el('td', null, blocked);
        if (blocked !== '-') blockedCell.style.color = '#fbbf24';
        tr.appendChild(blockedCell);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      board.appendChild(table);

      clear(panel);
      panel.appendChild(el('h3', null, '状态图例'));
      schema.ENUMS.TASK_STATUS.forEach(function (status) {
        var item = el('div', 'p5-legend-item');
        var dot = el('span', 'p5-dot');
        dot.style.background = statusColor(status);
        item.appendChild(dot);
        item.appendChild(el('span', null, statusLabel(status) + '（' + status + '）'));
        panel.appendChild(item);
      });
      panel.appendChild(el('h3', null, '迁移规则'));
      schema.ENUMS.TRANSITIONS.forEach(function (transition) {
        panel.appendChild(el('div', 'p5-mono',
          transition.from + ' --' + transition.event + '--> ' + transition.to));
      });
    });
  }

  function svgNode(tag, attrs) {
    var node = doc.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (key) {
      node.setAttribute(key, attrs[key]);
    });
    return node;
  }

  function renderDag() {
    var slot = doc.getElementById('dag-container');
    if (!slot) return Promise.resolve();
    return Promise.all([adapter.getTaskGraph(), adapter.getScheduleResult()]).then(function (data) {
      var graph = data[0];
      var schedule = data[1];
      clear(slot);
      if (!graph.tasks.length) {
        slot.appendChild(el('div', 'p5-error', '任务图为空'));
        return;
      }

      var byId = {};
      graph.tasks.forEach(function (task) { byId[task.task_id] = task; });
      var layerOf = {};
      function getLayer(taskId) {
        if (layerOf[taskId] !== undefined) return layerOf[taskId];
        var task = byId[taskId];
        if (!task) return 0;
        var layer = 0;
        task.dependencies.forEach(function (dep) {
          if (byId[dep]) layer = Math.max(layer, getLayer(dep) + 1);
        });
        layerOf[taskId] = layer;
        return layer;
      }
      graph.tasks.forEach(function (task) { getLayer(task.task_id); });

      var groups = {};
      graph.tasks.forEach(function (task) {
        var layer = layerOf[task.task_id];
        if (!groups[layer]) groups[layer] = [];
        groups[layer].push(task);
      });

      var W = 180;
      var H = 92;
      var GAP_X = 60;
      var GAP_Y = 30;
      var layers = Object.keys(groups).map(Number);
      var maxLayer = Math.max.apply(null, layers);
      var maxRows = Math.max.apply(null, layers.map(function (layer) {
        return groups[layer].length;
      }));
      var width = (maxLayer + 1) * (W + GAP_X) + 20;
      var height = maxRows * (H + GAP_Y) + 20;

      var position = {};
      layers.forEach(function (layer) {
        groups[layer].forEach(function (task, index) {
          position[task.task_id] = {
            x: 20 + layer * (W + GAP_X),
            y: 20 + index * (H + GAP_Y)
          };
        });
      });

      var svg = svgNode('svg', {
        viewBox: '0 0 ' + width + ' ' + height,
        width: '100%',
        height: '100%',
        xmlns: SVG_NS
      });
      var defs = svgNode('defs', {});
      var marker = svgNode('marker', {
        id: 'p5-arrow',
        viewBox: '0 0 10 10',
        refX: '9', refY: '5',
        markerWidth: '6', markerHeight: '6',
        orient: 'auto-start-reverse'
      });
      marker.appendChild(svgNode('path', {
        d: 'M 0 0 L 10 5 L 0 10 z', fill: '#94a3b8'
      }));
      defs.appendChild(marker);
      svg.appendChild(defs);

      graph.tasks.forEach(function (task) {
        task.dependencies.forEach(function (dep) {
          var from = position[dep];
          var to = position[task.task_id];
          if (!from || !to) return;
          var x1 = from.x + W;
          var y1 = from.y + H / 2;
          var x2 = to.x;
          var y2 = to.y + H / 2;
          svg.appendChild(svgNode('path', {
            d: 'M ' + x1 + ' ' + y1 +
               ' C ' + (x1 + GAP_X / 2) + ' ' + y1 +
               ' ' + (x2 - GAP_X / 2) + ' ' + y2 +
               ' ' + x2 + ' ' + y2,
            fill: 'none',
            stroke: '#94a3b8',
            'stroke-width': '2',
            'marker-end': 'url(#p5-arrow)'
          }));
        });
      });

      graph.tasks.forEach(function (task) {
        var pos = position[task.task_id];
        var color = statusColor(task.status);
        var group = svgNode('g', {});
        group.appendChild(svgNode('rect', {
          x: pos.x, y: pos.y, width: W, height: H, rx: 8,
          fill: color, 'fill-opacity': '0.2',
          stroke: color, 'stroke-width': '2'
        }));
        var idText = svgNode('text', {
          x: pos.x + 12, y: pos.y + 25,
          fill: '#7dd3fc', 'font-size': '13', 'font-family': 'monospace'
        });
        idText.textContent = task.task_id;
        group.appendChild(idText);
        var titleText = svgNode('text', {
          x: pos.x + 12, y: pos.y + 47,
          fill: '#cbd5e1', 'font-size': '12'
        });
        titleText.textContent = task.title.length > 14
          ? task.title.slice(0, 14) + '…' : task.title;
        group.appendChild(titleText);
        var statusText = svgNode('text', {
          x: pos.x + W - 10, y: pos.y + 25,
          fill: color, 'font-size': '11', 'text-anchor': 'end'
        });
        statusText.textContent = statusLabel(task.status);
        group.appendChild(statusText);
        var hints = [];
        if (task.skip_condition) hints.push('跳过条件：' + task.skip_condition);
        var blocked = blockedReasonText(schedule.blocked_reasons && schedule.blocked_reasons[task.task_id]);
        if (blocked !== '-') hints.push('阻塞原因：' + blocked);
        if (hints.length) group.setAttribute('title', task.task_id + ' ' + hints.join('；'));
        if (task.skip_condition) {
          var skipText = svgNode('text', {
            x: pos.x + 12, y: pos.y + 66,
            fill: '#7dd3fc', 'font-size': '10'
          });
          skipText.textContent = 'SKIP: ' + (task.skip_condition.length > 20
            ? task.skip_condition.slice(0, 19) + '…' : task.skip_condition);
          group.appendChild(skipText);
        }
        if (blocked !== '-') {
          var blockedText = svgNode('text', {
            x: pos.x + 12, y: pos.y + 82,
            fill: '#fbbf24', 'font-size': '10'
          });
          blockedText.textContent = blocked.length > 24 ? blocked.slice(0, 23) + '…' : blocked;
          group.appendChild(blockedText);
        }
        svg.appendChild(group);
      });

      slot.appendChild(svg);
    });
  }

  function renderLogs() {
    var slot = doc.getElementById('log-list');
    if (!slot) return Promise.resolve();
    return Promise.all([
      adapter.getEventList(),
      adapter.getReviewEvents ? adapter.getReviewEvents() : Promise.resolve([])
    ]).then(function (data) {
      var events = (data[0] || []).concat(data[1] || []).sort(function (a, b) {
        return (a.sequence || 0) - (b.sequence || 0);
      });
      clear(slot);
      events.forEach(function (event) {
        var card = el('div', 'p5-event');
        var head = el('div', 'p5-event-head');
        head.appendChild(el('span', 'p5-seq', '#' + event.sequence));
        head.appendChild(badgeEvent(event.event_type));
        head.appendChild(el('span', 'p5-time', fmt(event.timestamp)));
        card.appendChild(head);
        card.appendChild(el('div', 'p5-mono',
          event.event_id + ' | task=' + (event.task_id || '-')));
        card.appendChild(el('pre', 'p5-payload', js(event.payload)));
        row(card, 'evidence_refs', (event.evidence_refs || []).join(', ') || '-');
        row(card, 'operator', event.operator || '-');
        row(card, 'operation_result', event.operation_result || '-');
        slot.appendChild(card);
      });
    });
  }

  function badgeEvent(eventType) {
    var span = el('span', 'p5-badge', eventLabel(eventType));
    span.style.background = 'rgba(56,189,248,.12)';
    span.style.color = '#7dd3fc';
    span.style.border = '1px solid rgba(125,211,252,.4)';
    return span;
  }

  function renderTrace() {
    var slot = doc.querySelector('[data-slot="trace"]');
    if (!slot) return Promise.resolve();
    return adapter.getNodeRecords().then(function (records) {
      clear(slot);
      records.forEach(function (record) {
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
        if (record.error) renderErrorDetails(card, record.error);
        slot.appendChild(card);
      });
    });
  }

  function renderQualityPanel(slot, quality, matrix) {
    if (!slot) return;
    clear(slot);
    var plan = quality && quality.plan || {};
    var artifact = quality && quality.artifact || {};
    var scoreLabels = {
      structure: 'structure（结构）',
      deliverables: 'deliverables（交付物）',
      acceptance_criteria: 'acceptance_criteria（验收条件）',
      traceability: 'traceability（追踪覆盖）',
      artifact: 'artifact（产物）',
      tests: 'tests（测试）'
    };

    var summary = el('div', 'p5-card');
    summary.appendChild(el('h3', null, 'Assessment（计划评审）'));
    var decisionLine = el('div', 'p5-row');
    decisionLine.appendChild(el('span', 'p5-key', 'decision'));
    var decisionValue = el('span', 'p5-val');
    decisionValue.appendChild(statusCellText(plan.decision));
    decisionLine.appendChild(decisionValue);
    summary.appendChild(decisionLine);
    row(summary, 'score', plan.score);
    row(summary, 'passed', plan.passed === undefined ? '-' : String(plan.passed));
    row(summary, 'checked_at', fmt(plan.checked_at));
    Object.keys(plan.scores || {}).forEach(function (key) {
      row(summary, scoreLabels[key] || key, plan.scores[key]);
    });
    slot.appendChild(summary);

    var issuesCard = el('div', 'p5-card');
    issuesCard.appendChild(el('h3', null, 'issues（结构化问题）'));
    var issues = plan.issues || [];
    if (!issues.length) {
      issuesCard.appendChild(el('div', 'p5-hint', '无问题'));
    } else {
      issues.forEach(function (issue) {
        row(issuesCard, issue.code || 'ISSUE', issue.message);
      });
    }
    slot.appendChild(issuesCard);

    var artifactCard = el('div', 'p5-card');
    artifactCard.appendChild(el('h3', null, 'ArtifactReview（产物评审）'));
    row(artifactCard, 'task.task_id', artifact.task && artifact.task.task_id);
    row(artifactCard, 'decision', artifact.assessment && artifact.assessment.decision);
    row(artifactCard, 'score', artifact.assessment && artifact.assessment.score);
    row(artifactCard, 'transition', artifact.transition);
    Object.keys((artifact.assessment && artifact.assessment.scores) || {}).forEach(function (key) {
      row(artifactCard, scoreLabels[key] || key, artifact.assessment.scores[key]);
    });
    slot.appendChild(artifactCard);

    var table = el('table', 'p5-table p5-trace-table');
    var headRow = el('tr');
    ['requirement_id', 'title', 'task_ids', 'acceptance_ids', 'test_ids', 'source_refs'].forEach(function (title) {
      headRow.appendChild(el('th', null, title));
    });
    var thead = el('thead');
    thead.appendChild(headRow);
    table.appendChild(thead);
    var tbody = el('tbody');
    (Array.isArray(matrix) && matrix.length ? matrix : (plan.trace || [])).forEach(function (item) {
      var tr = el('tr');
      tr.appendChild(el('td', null, item.requirement_id));
      tr.appendChild(el('td', null, item.title || '-'));
      tr.appendChild(el('td', null, (item.task_ids || (item.task_id ? [item.task_id] : [])).join('、') || '-'));
      tr.appendChild(el('td', null, (item.acceptance_ids || []).join('、') || '-'));
      tr.appendChild(el('td', null, (item.test_ids || []).join('、') || '-'));
      tr.appendChild(el('td', null, (item.source_refs || []).join('、') || '-'));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    var listCard = el('div', 'p5-card');
    listCard.appendChild(el('h3', null, 'TraceRow（需求 → 任务 → 验收 → 测试 → 来源）'));
    listCard.appendChild(table);
    slot.appendChild(listCard);
  }

  function renderErrorPanel(slot, snapshot) {
    if (!slot) return;
    clear(slot);
    var card = el('div', 'p5-card');
    card.appendChild(el('h3', null, '错误告警（白名单字段）'));
    renderErrorDetails(card, snapshot);
    slot.appendChild(card);

    var warningsCard = el('div', 'p5-card');
    warningsCard.appendChild(el('h3', null, '告警列表（不影响成功态）'));
    var warnings = snapshot && Array.isArray(snapshot.warnings) ? snapshot.warnings : [];
    if (!warnings.length) {
      warningsCard.appendChild(el('div', 'p5-link-hint', '无告警'));
    } else {
      warnings.forEach(function (warning) {
        warningsCard.appendChild(el('div', 'p5-warn', '告警：' + warning));
      });
    }
    slot.appendChild(warningsCard);
  }

  function renderQuality() {
    var qualitySlot = doc.querySelector('[data-slot="quality"]');
    var errorSlot = doc.querySelector('[data-slot="errors"]');
    if (!qualitySlot && !errorSlot) return Promise.resolve();
    return Promise.all([
      adapter.getQualityResult(),
      adapter.getErrorSnapshot(),
      adapter.getQualityTraceMatrix()
    ]).then(function (data) {
      renderQualityPanel(qualitySlot, data[0], data[2]);
      renderErrorPanel(errorSlot, data[1]);
    });
  }

  var renderers = {
    project: renderProject,
    requirement: renderRequirement,
    spec: renderSpec,
    board: renderBoard,
    dag: renderDag,
    logs: renderLogs,
    trace: renderTrace,
    quality: renderQuality
  };

  function renderPage(pageId) {
    var fn = renderers[pageId];
    if (!fn) return Promise.resolve();
    return fn().catch(function (error) {
      var active = doc.querySelector('.page.active .slot');
      if (active) {
        clear(active);
        active.appendChild(el('div', 'p5-error', '渲染失败：' + error.message));
      }
      if (global.console) global.console.error('[P5Render]', error);
    });
  }

  function init() {
    injectStyles();
    var buttons = doc.querySelectorAll('.nav-btn[data-page]');
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].addEventListener('click', function () {
        renderPage(this.getAttribute('data-page'));
      });
    }
    var active = doc.querySelector('.page.active[data-page]');
    if (active) renderPage(active.getAttribute('data-page'));
  }

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  global.P5Render = Object.freeze({
    renderPage: renderPage,
    renderers: Object.freeze(renderers)
  });
})(typeof window !== 'undefined' ? window : globalThis);
