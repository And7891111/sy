/**
 * P5-07 实时刷新通道
 *
 * 加载顺序（由后续集成页统一引入）：
 *   schema.js -> mock/data.js -> adapter.js -> render.js -> interact.js -> realtime.js
 *
 * 只通过 P5Adapter 读取 taskGraph / runRecord / eventList。
 * 数据变化时调用 P5Render 已有渲染函数刷新当前页；无变化则跳过渲染。
 * 本文件不修改任何已有前端文件：控制按钮在运行时注入。
 */
(function (global) {
  'use strict';

  var doc = global.document;
  if (!doc) return;

  var adapter = global.P5Adapter;
  if (!adapter) {
    throw new Error('P5Realtime: 请先加载 mock/data.js 与 adapter.js');
  }

  var INTERVAL_MS = 5000;
  var DATA_KEYS = ['taskGraph', 'runRecord', 'eventList'];

  var PAGE_DEPENDENCIES = {
    project: ['taskGraph', 'runRecord'],
    requirement: ['taskGraph'],
    spec: ['taskGraph'],
    board: ['taskGraph'],
    dag: ['taskGraph'],
    logs: ['eventList'],
    trace: [],
    quality: []
  };

  var timer = null;
  var inFlight = false;
  var baseline = { taskGraph: null, runRecord: null, eventList: null };

  function warn(message, error) {
    if (global.console && global.console.warn) {
      global.console.warn('[P5Realtime] ' + message, error || '');
    }
  }

  function signature(value) {
    try {
      return JSON.stringify(value);
    } catch (error) {
      warn('数据签名计算失败，退化为字符串比较', error);
      return String(value);
    }
  }

  function fetchAll() {
    return Promise.all([
      adapter.getTaskGraph(),
      adapter.getRunRecord(),
      adapter.getEventList()
    ]);
  }

  function currentPageId() {
    var page = doc.querySelector('.page.active[data-page]');
    return page ? page.getAttribute('data-page') : null;
  }

  function renderIfChanged(changedKeys) {
    var pageId = currentPageId();
    var dependencies = PAGE_DEPENDENCIES[pageId];
    if (!dependencies) return Promise.resolve(null);

    var shouldRender = dependencies.some(function (key) {
      return changedKeys.indexOf(key) >= 0;
    });
    if (!shouldRender) return Promise.resolve(null);

    var renderApi = global.P5Render;
    var fn = renderApi && renderApi.renderers && renderApi.renderers[pageId];
    if (!fn) {
      warn('未找到页面渲染函数：' + pageId);
      return Promise.resolve(null);
    }

    return Promise.resolve(fn()).catch(function (error) {
      warn('页面 ' + pageId + ' 渲染失败', error);
      return null;
    });
  }

  function tick(initial) {
    if (inFlight) return Promise.resolve(null);
    inFlight = true;

    return fetchAll()
      .then(function (data) {
        var changedKeys = [];
        data.forEach(function (value, index) {
          var key = DATA_KEYS[index];
          var sig = signature(value);
          if (!initial && sig !== baseline[key]) changedKeys.push(key);
          baseline[key] = sig;
        });
        if (initial) return null;
        if (!changedKeys.length) return null;
        if (changedKeys.indexOf('eventList') >= 0 && global.P5Flow) {
          if (global.P5Flow.refreshNodeRecords) global.P5Flow.refreshNodeRecords();
          if (global.P5Flow.refreshRunDetail) global.P5Flow.refreshRunDetail();
        }
        return renderIfChanged(changedKeys);
      })
      .catch(function (error) {
        warn('轮询请求失败，已跳过本次刷新', error);
        return null;
      })
      .then(function (result) {
        inFlight = false;
        return result;
      });
  }

  function updateToggle() {
    var button = doc.getElementById('p5-realtime-toggle');
    if (!button) return;
    var running = isRunning();
    button.textContent = running ? '实时刷新：开（5s）' : '实时刷新：关';
    button.style.color = running ? '#4ade80' : '#94a3b8';
    button.style.borderColor = running
      ? 'rgba(74,222,128,.5)' : 'rgba(148,163,184,.3)';
  }

  function toggleRealtime() {
    if (isRunning()) {
      stopRealtime();
    } else {
      startRealtime();
    }
  }

  function startRealtime() {
    if (timer) return;
    tick(true);
    timer = global.setInterval(function () { tick(false); }, INTERVAL_MS);
    updateToggle();
  }

  function stopRealtime() {
    if (timer) {
      global.clearInterval(timer);
      timer = null;
    }
    updateToggle();
  }

  function isRunning() {
    return timer !== null;
  }

  function injectToggle() {
    if (doc.getElementById('p5-realtime-toggle')) return;
    var topbar = doc.querySelector('.topbar');
    if (!topbar) return;
    var button = doc.createElement('button');
    button.type = 'button';
    button.id = 'p5-realtime-toggle';
    button.style.cssText = [
      'font:inherit;font-size:13px;cursor:pointer;padding:8px 12px;',
      'border-radius:8px;background:rgba(255,255,255,.04);',
      'border:1px solid rgba(148,163,184,.3);color:#94a3b8;white-space:nowrap;'
    ].join('');
    button.addEventListener('click', toggleRealtime);
    topbar.appendChild(button);
    updateToggle();
  }

  function init() {
    injectToggle();
    if (adapter.getMode && adapter.getMode() === 'real') startRealtime();
  }

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  global.P5Realtime = Object.freeze({
    startRealtime: startRealtime,
    stopRealtime: stopRealtime,
    toggleRealtime: toggleRealtime,
    isRunning: isRunning,
    INTERVAL_MS: INTERVAL_MS
  });
})(typeof window !== 'undefined' ? window : globalThis);
