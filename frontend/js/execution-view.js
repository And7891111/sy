/**
 * 执行页面：设计规格流程图与 Agent 职责侧边面板
 *
 * 节点与职责来自 docs/project-flow.md、orchestrator/decomposer/README.md、
 * docs/p1-assignment3.md、docs/p4-assignment3.md、P3 作业说明。
 */
(function (global) {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var NODE_W = 210;
  var NODE_H = 64;

  var AGENTS = {
    product: {
      name: '产品 Agent',
      phase: 'P2 · 需求工程与任务规划',
      responsibilities: [
        '输出目标用户、功能范围、优先级和待澄清问题。',
        '组织五角色独立提案、交叉质疑、分歧汇总与人工批准。',
        '确认后冻结 PRD，保留意见来源、修订记录和验收编号。',
        'PM 签收 Design Spec，生成分层 WBS、追溯矩阵与任务图。'
      ],
      source: 'orchestrator/decomposer/README.md · docs/project-flow.md'
    },
    architect: {
      name: '架构 Agent',
      phase: 'P1 · 架构设计与编排内核',
      responsibilities: [
        '从冻结 PRD 生成 Design Spec：模块职责、文件范围、依赖与接口契约。',
        '保留 requirement_id / acceptance_id 到模块、接口和证据位置的映射。',
        '完成 Design Spec 评审、修订、确认与 PM 签收，未确认不得进入分解。',
        '负责试运行、版本锁定、并行调度、条件跳过、有限返工与执行控制。'
      ],
      source: 'docs/p1-assignment3.md · docs/project-flow.md'
    },
    dev: {
      name: '开发 Agent',
      phase: 'P4 · 沙箱执行与验证',
      responsibilities: [
        '讨论态评估实现难点、工作量、风险、依赖、预计文件与待澄清问题。',
        '执行态读取规格与设计，产出整文件或 unified diff 补丁。',
        '在按 run / task / attempt 隔离的工作区中执行验证并保留日志与报告。',
        '把 P3 退回意见写入重试提示词，支持检查点恢复和证据回查。'
      ],
      source: 'docs/p4-assignment3.md · engineering-log/weekly/2026-11-29.md'
    },
    qa: {
      name: '测试质量 Agent',
      phase: 'P3 · 质量门禁与独立评审',
      responsibilities: [
        '需求阶段给出正常、边界、异常验收建议与待澄清问题。',
        '执行前检查需求编号、结构覆盖、角色能力与任务图试运行结果。',
        '执行后基于 NodeRunRecord 与验证证据给出 PASS / RETURN_TO_P4 / MANUAL_REVIEW。',
        '保存质量历史、原因、分数、证据摘要和事件，支撑复盘与审计。'
      ],
      source: 'P3_Quality_Gate_Assignment3_Latest/docs/p3-assignment3-latest.md'
    }
  };

  var NODES = [
    { id: 'N1', code: 'A', title: '用户输入需求', subtitle: '一句话 / 一段话 / 文档', agentKey: '', x: 40, y: 30 },
    { id: 'N2', code: 'R', title: '需求讨论与 PRD 基线', subtitle: '目标用户 / 范围 / 优先级 / 澄清', agentKey: 'product', x: 40, y: 125 },
    { id: 'N3', code: 'S', title: 'Design Spec 评审与确认', subtitle: '模块 / 接口 / 编号映射 / 签收', agentKey: 'architect', x: 40, y: 220 },
    { id: 'N4', code: 'B', title: '任务图分解', subtitle: 'WBS / 依赖图 / 验收标准', agentKey: 'product', x: 40, y: 315 },
    { id: 'N5', code: 'V', title: '试运行与版本锁定', subtitle: '模板 / 规格 / 任务图', agentKey: 'architect', x: 40, y: 410 },
    { id: 'N6', code: 'D', title: '编排引擎', subtitle: '并行 / 条件跳过 / 有限返工', agentKey: 'architect', x: 330, y: 410 },
    { id: 'N7', code: 'E', title: '沙箱执行', subtitle: '隔离工作区 / 代码或补丁', agentKey: 'dev', x: 620, y: 315 },
    { id: 'N8', code: 'F', title: '评审节点', subtitle: '证据 / 结构 / 覆盖校验', agentKey: 'qa', x: 620, y: 410 },
    { id: 'N9', code: 'G', title: '评分节点', subtitle: 'PASS / RETURN / MANUAL_REVIEW', agentKey: 'qa', x: 620, y: 505 },
    { id: 'N10', code: 'H', title: '交付', subtitle: '运行报告与产物', agentKey: '', x: 620, y: 600 },
    { id: 'N11', code: 'I', title: '可视化与产物', subtitle: '流程图 / 报告 / 证据', agentKey: '', x: 330, y: 600 }
  ];

  var EDGES = [
    ['N1', 'N2'],
    ['N2', 'N3'],
    ['N3', 'N4'],
    ['N4', 'N5'],
    ['N5', 'N6'],
    ['N6', 'N7'],
    ['N7', 'N8'],
    ['N8', 'N9'],
    ['N9', 'N10', '达标'],
    ['N9', 'N7', '不达标回流', true],
    ['N6', 'N11', '', true],
    ['N8', 'N11', '', true],
    ['N9', 'N11', '', true]
  ];

  var selectedNodeId = 'N3';
  var bound = false;

  function byId(id) { return global.document && global.document.getElementById(id); }

  function el(tag, cls, text) {
    var node = global.document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgNode(tag, attrs) {
    var node = global.document.createElementNS(SVG_NS, tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function nodeById(id) {
    return NODES.filter(function (node) { return node.id === id; })[0] || null;
  }

  function agentName(agentKey) {
    return agentKey && AGENTS[agentKey] ? AGENTS[agentKey].name : '—';
  }

  function edgePath(from, to, isBack) {
    var x1 = from.x + NODE_W / 2;
    var y1 = from.y + NODE_H;
    var x2 = to.x + NODE_W / 2;
    var y2 = to.y;
    if (isBack) {
      var side = Math.max(x1, x2) + 130;
      return 'M ' + x1 + ' ' + (from.y + NODE_H / 2) +
        ' H ' + side + ' V ' + (to.y + NODE_H / 2) + ' H ' + (x2 + NODE_W / 2);
    }
    if (Math.abs(x1 - x2) < 1) return 'M ' + x1 + ' ' + y1 + ' L ' + x2 + ' ' + y2;
    var midY = (y1 + y2) / 2;
    return 'M ' + x1 + ' ' + y1 + ' C ' + x1 + ' ' + midY + ' ' + x2 + ' ' + midY + ' ' + x2 + ' ' + y2;
  }

  function renderFlow() {
    var root = byId('design-flow-svg');
    if (!root) return;
    clear(root);

    var width = 960;
    var height = 700;
    root.setAttribute('viewBox', '0 0 ' + width + ' ' + height);

    var defs = svgNode('defs', {});
    var marker = svgNode('marker', {
      id: 'flow-arrow', viewBox: '0 0 10 10', refX: '9', refY: '5',
      markerWidth: '6', markerHeight: '6', orient: 'auto-start-reverse'
    });
    marker.appendChild(svgNode('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: '#64748b' }));
    defs.appendChild(marker);
    root.appendChild(defs);

    EDGES.forEach(function (edge) {
      var from = nodeById(edge[0]);
      var to = nodeById(edge[1]);
      if (!from || !to) return;
      var isBack = !!edge[3];
      var path = svgNode('path', {
        d: edgePath(from, to, isBack),
        'class': 'flow-edge' + (isBack ? ' dotted' : ''),
        'marker-end': 'url(#flow-arrow)'
      });
      root.appendChild(path);
      if (edge[2]) {
        var label = svgNode('text', {
          x: (from.x + to.x) / 2 + NODE_W / 2,
          y: (from.y + to.y) / 2 + NODE_H / 2,
          'class': 'flow-edge-label'
        });
        label.textContent = edge[2];
        root.appendChild(label);
      }
    });

    NODES.forEach(function (node) {
      var group = svgNode('g', {
        'class': 'flow-node' + (selectedNodeId === node.id ? ' selected' : ''),
        'data-node-id': node.id,
        'data-agent-key': node.agentKey || ''
      });
      group.appendChild(svgNode('rect', {
        x: node.x, y: node.y, width: NODE_W, height: NODE_H, rx: '8'
      }));
      var code = svgNode('text', { x: node.x + 12, y: node.y + 19, 'class': 'node-code' });
      code.textContent = node.code + ' · ' + node.id;
      group.appendChild(code);
      var title = svgNode('text', { x: node.x + 12, y: node.y + 39, 'class': 'node-title' });
      title.textContent = node.title;
      group.appendChild(title);
      var subtitle = svgNode('text', { x: node.x + 12, y: node.y + 56, 'class': 'node-agent' });
      subtitle.textContent = node.subtitle;
      group.appendChild(subtitle);
      var agent = svgNode('text', {
        x: node.x + NODE_W - 10, y: node.y + 19,
        'class': 'node-agent', 'text-anchor': 'end'
      });
      agent.textContent = agentName(node.agentKey);
      group.appendChild(agent);
      root.appendChild(group);
    });
  }

  function renderPanel() {
    var box = byId('exec-agent-panel');
    if (!box) return;
    var node = nodeById(selectedNodeId);
    clear(box);
    box.className = 'panel agent-panel active';
    if (!node) {
      box.appendChild(el('div', 'agent-empty', '未选择节点。'));
      return;
    }
    box.appendChild(el('h3', null, node.code + ' · ' + node.title));
    box.appendChild(el('div', 'agent-phase', node.subtitle));
    var agent = AGENTS[node.agentKey];
    if (!agent) {
      box.appendChild(el('div', 'agent-empty', '该节点未绑定四类 AI Agent，属于流程输入、产物或交付节点。'));
      return;
    }
    box.appendChild(el('span', 'agent-role', agent.name));
    box.appendChild(el('div', 'agent-phase', agent.phase));
    box.appendChild(el('div', null, '职责说明'));
    var ul = el('ul');
    agent.responsibilities.forEach(function (item) { ul.appendChild(el('li', null, item)); });
    box.appendChild(ul);
    box.appendChild(el('div', 'agent-source', '文档来源：' + agent.source));
  }

  function renderSummary() {
    var box = byId('exec-run-summary');
    if (!box) return;
    var flow = global.P5Flow;
    var task = flow && typeof flow.getCurrentTask === 'function' ? flow.getCurrentTask() : null;
    if (!task) {
      box.textContent = '尚未选择任务，请先在任务看板选择任务或新建任务';
      return;
    }
    if (!task.currentRunId) {
      box.textContent = '任务 ' + task.taskId + ' 尚未启动执行，请先在需求录入页提交想法';
      return;
    }
    var run = flow.getRunDetail(task.currentRunId);
    box.textContent = task.taskId + ' · ' + task.taskName + ' · 运行 ' +
      (run ? run.run_id : task.currentRunId) + ' · ' + (run ? run.status : '-');
  }

  function bind() {
    var root = byId('design-flow-svg');
    if (!root || bound) return;
    root.addEventListener('click', function (event) {
      var target = event.target;
      while (target && target !== root) {
        if (target.getAttribute && target.getAttribute('data-node-id')) {
          selectedNodeId = target.getAttribute('data-node-id');
          renderFlow();
          renderPanel();
          return;
        }
        target = target.parentNode;
      }
    });
    bound = true;
  }

  function renderAll() {
    if (!global.document) return;
    bind();
    renderSummary();
    renderFlow();
    renderPanel();
  }

  var api = Object.freeze({
    AGENTS: AGENTS,
    NODES: NODES,
    renderAll: renderAll
  });

  global.P5ExecutionView = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;

  if (global.document) {
    if (global.document.readyState === 'loading') {
      global.document.addEventListener('DOMContentLoaded', renderAll);
    } else {
      renderAll();
    }
  }
})(typeof window !== 'undefined' ? window : globalThis);
