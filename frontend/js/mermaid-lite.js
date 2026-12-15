/**
 * P5 本地 Mermaid 子集渲染器
 *
 * 仅解析当前任务图使用的 Mermaid 语法：
 *   flowchart LR
 *   N0["T-01<br/>标题<br/>COMPLETED"]
 *   N0 --> N1
 *
 * 不依赖 CDN 或第三方包。若页面另行加载完整 Mermaid，则不会覆盖它。
 */
(function (global) {
  'use strict';

  var STATUS_COLORS = {
    COMPLETED: '#22c55e',
    READY: '#fbbf24',
    RUNNING: '#fbbf24',
    WAITING: '#38bdf8',
    BLOCKED: '#f87171',
    FAILED: '#f87171',
    PLANNED: '#a78bfa'
  };

  function decodeEntities(value) {
    return String(value)
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .replace(/&amp;/g, '&');
  }

  function escapeXml(value) {
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function parse(source) {
    var nodes = [];
    var edges = [];
    var seen = {};

    String(source || '').split(/\r?\n/).forEach(function (line) {
      var text = line.trim();
      if (!text || text.indexOf('%%') === 0) return;
      if (/^flowchart\s+(LR|TD|TB)\s*$/i.test(text)) return;

      var nodeMatch = text.match(/^([A-Za-z0-9_-]+)\["(.*)"\]\s*$/);
      if (nodeMatch) {
        var id = nodeMatch[1];
        if (!seen[id]) {
          seen[id] = true;
          nodes.push({
            id: id,
            lines: nodeMatch[2]
              .split(/<br\s*\/?>/i)
              .map(decodeEntities)
              .filter(function (part) { return part.trim(); })
          });
        }
        return;
      }

      var edgeMatch = text.match(/^([A-Za-z0-9_-]+)\s*-->\s*([A-Za-z0-9_-]+)\s*$/);
      if (edgeMatch) {
        edges.push({ from: edgeMatch[1], to: edgeMatch[2] });
      }
    });

    return { direction: 'LR', nodes: nodes, edges: edges };
  }

  function layerOf(id, edges, memo, stack) {
    if (memo[id] !== undefined) return memo[id];
    if (stack[id]) return 0;
    stack[id] = true;
    var layer = 0;
    edges.forEach(function (edge) {
      if (edge.to === id) {
        layer = Math.max(layer, layerOf(edge.from, edges, memo, stack) + 1);
      }
    });
    delete stack[id];
    memo[id] = Math.min(layer, 8);
    return memo[id];
  }

  function renderSvg(source) {
    var model = parse(source);
    var W = 190;
    var H = 76;
    var GAP_X = 56;
    var GAP_Y = 26;
    var memo = {};
    var groups = [];
    var positions = {};

    model.nodes.forEach(function (node) {
      var layer = layerOf(node.id, model.edges, memo, {});
      if (!groups[layer]) groups[layer] = [];
      groups[layer].push(node.id);
    });

    groups.forEach(function (ids, layer) {
      ids.forEach(function (id, index) {
        positions[id] = {
          x: 32 + layer * (W + GAP_X),
          y: 28 + index * (H + GAP_Y)
        };
      });
    });

    var maxLayer = Math.max(0, groups.length - 1);
    var maxRows = 1;
    groups.forEach(function (ids) { maxRows = Math.max(maxRows, ids.length); });
    var width = 32 + (maxLayer + 1) * (W + GAP_X) + 32;
    var height = 28 + maxRows * (H + GAP_Y) + 28;

    var edgeSvg = model.edges.map(function (edge) {
      var from = positions[edge.from];
      var to = positions[edge.to];
      if (!from || !to) return '';
      var x1 = from.x + W;
      var y1 = from.y + H / 2;
      var x2 = to.x;
      var y2 = to.y + H / 2;
      var mid = (x1 + x2) / 2;
      return '<path d="M' + x1 + ',' + y1 +
        ' C' + mid + ',' + y1 + ' ' + mid + ',' + y2 + ' ' + x2 + ',' + y2 +
        '" fill="none" stroke="#64748b" stroke-width="2" marker-end="url(#p5-mermaid-arrow)"/>';
    }).join('');

    var nodeSvg = model.nodes.map(function (node) {
      var pos = positions[node.id];
      if (!pos) return '';
      var status = node.lines[node.lines.length - 1] || '';
      var stroke = STATUS_COLORS[status] || '#94a3b8';
      var lines = node.lines.map(function (line, index) {
        var y = pos.y + 20 + index * 18;
        var fontSize = index === 0 ? '13' : '11';
        var fill = index === 0 ? '#e2e8f0' : stroke;
        return '<text x="' + (pos.x + 12) + '" y="' + y +
          '" fill="' + fill + '" font-size="' + fontSize +
          '" font-family="Consolas,monospace">' + escapeXml(line) + '</text>';
      }).join('');
      return '<rect x="' + pos.x + '" y="' + pos.y + '" width="' + W +
        '" height="' + H + '" rx="8" fill="#0f172a" stroke="' + stroke +
        '" stroke-width="2"/>' + lines;
    }).join('');

    return '<svg viewBox="0 0 ' + width + ' ' + height + '" width="100%" ' +
      'height="100%" xmlns="http://www.w3.org/2000/svg" role="img" ' +
      'aria-label="P5 local mermaid flowchart">' +
      '<defs><marker id="p5-mermaid-arrow" viewBox="0 0 10 10" refX="9" refY="5" ' +
      'markerWidth="6" markerHeight="6" orient="auto-start-reverse">' +
      '<path d="M 0 0 L 10 5 L 0 10 z" fill="#64748b"/></marker></defs>' +
      edgeSvg + nodeSvg + '</svg>';
  }

  function render(id, source) {
    return Promise.resolve({
      svg: renderSvg(source),
      bindFunctions: function () {}
    });
  }

  var api = Object.freeze({
    parse: parse,
    renderSvg: renderSvg,
    render: render,
    initialize: function () {}
  });

  global.P5MermaidLite = api;
  if (!global.mermaid) global.mermaid = api;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
})(typeof window !== 'undefined' ? window : globalThis);
