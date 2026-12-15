/**
 * P5-04 接口适配层
 *
 * 页面只通过 P5Adapter 读取数据，不直接读取 frontend/mock/data.js。
 * mock 路径返回 P5 按后端契约构造的样例；real 路径对接 P6 当前 HTTP 路由。
 * 切换真实后端：调用 setMode('real')，页面与渲染代码无需改动。
 *
 * P6 契约来源：p6/api.py（/api/* 路由与返回字段）。
 */
(function (global) {
  'use strict';

  var mock = global.P5Mock || (
    typeof require !== 'undefined' ? require('../mock/data.js') : null
  );
  var mode = 'mock';
  var BASE_URL = '/api';
  var token = null;
  var currentRunId = null;

  var P6_ROUTES = Object.freeze({
    health: '/health',
    runs: '/runs',
    runDetail: '/runs/{run_id}',
    events: '/events',
    taskGraph: '/task-graph',
    runRecord: '/run-record',
    nodeRecords: '/node-records',
    mermaidSource: '/mermaid-source',
    qualityResult: '/quality-result',
    qualityTraceMatrix: '/quality-trace-matrix',
    errorSnapshot: '/error-snapshot',
    artifacts: '/artifacts',
    evidenceSearch: '/evidence/search',
    doctor: '/doctor',
    ingest: '/runs/ingest',
    interventions: '/interventions',
    evidence: '/evidence',
    ideas: '/ideas',
    specConfirm: '/specs/confirm',
    runStart: '/runs/start',
    nodeRetry: '/nodes/{task_id}/retry'
  });

  var REAL_ROUTES = Object.freeze({
    health: P6_ROUTES.health,
    runs: P6_ROUTES.runs,
    runDetail: P6_ROUTES.runDetail,
    requirement: P6_ROUTES.taskGraph,
    taskGraph: P6_ROUTES.taskGraph,
    runRecord: P6_ROUTES.runRecord,
    nodeRecords: P6_ROUTES.nodeRecords,
    qualityResult: P6_ROUTES.qualityResult,
    qualityTraceMatrix: P6_ROUTES.qualityTraceMatrix,
    errorSnapshot: P6_ROUTES.errorSnapshot,
    artifacts: P6_ROUTES.artifacts,
    evidenceSearch: P6_ROUTES.evidenceSearch,
    mermaidSource: P6_ROUTES.mermaidSource,
    doctor: P6_ROUTES.doctor,
    ingest: P6_ROUTES.ingest,
    interventions: P6_ROUTES.interventions,
    evidence: P6_ROUTES.evidence,
    events: P6_ROUTES.events,
    ideas: P6_ROUTES.ideas,
    specConfirm: P6_ROUTES.specConfirm,
    runStart: P6_ROUTES.runStart,
    nodeRetry: P6_ROUTES.nodeRetry
  });

  function unwrap(payload) {
    if (payload && typeof payload === 'object' && !Array.isArray(payload) &&
        Object.prototype.hasOwnProperty.call(payload, 'code') &&
        Object.prototype.hasOwnProperty.call(payload, 'data')) {
      return payload.data;
    }
    return payload;
  }

  function getMock() {
    if (!mock) {
      throw new Error('P5Adapter: 未找到 P5Mock，请先加载 frontend/mock/data.js');
    }
    return mock;
  }

  function buildUrl(path, query) {
    var url = BASE_URL + path;
    var parts = [];
    if (query) {
      Object.keys(query).forEach(function (key) {
        if (query[key] !== null && query[key] !== undefined && query[key] !== '') {
          parts.push(encodeURIComponent(key) + '=' + encodeURIComponent(query[key]));
        }
      });
    }
    if (token) parts.push('token=' + encodeURIComponent(token));
    return parts.length ? url + '?' + parts.join('&') : url;
  }

  function request(path, query) {
    return fetch(buildUrl(path, query)).then(function (response) {
      if (!response.ok) {
        throw new Error('P5Adapter: HTTP ' + response.status + ' ' + path);
      }
      return response.json().then(unwrap);
    });
  }

  function requestRun(path, extraQuery) {
    var query = { run_id: currentRunId };
    if (extraQuery) {
      Object.keys(extraQuery).forEach(function (key) { query[key] = extraQuery[key]; });
    }
    return request(path, query);
  }

  function mockValue(key) {
    return function () { return Promise.resolve(getMock()[key]); };
  }

  function getTaskGraph() {
    if (mode === 'mock') return mockValue('TASK_GRAPH')();
    return requestRun(P6_ROUTES.taskGraph).then(function (payload) {
      return payload && payload.graph ? payload.graph : payload;
    });
  }

  function getRunRecord() {
    if (mode === 'mock') return mockValue('RUN_RECORD')();
    return requestRun(P6_ROUTES.runRecord).then(function (payload) {
      return payload && payload.run ? payload.run : payload;
    });
  }

  function getEventList() {
    if (mode === 'mock') return mockValue('RUNTIME_EVENTS')();
    return requestRun(P6_ROUTES.events).then(function (payload) {
      return payload && payload.events ? payload.events : payload;
    });
  }

  function getNodeRecords() {
    if (mode === 'mock') return mockValue('RUN_RECORD')().then(function (run) {
      return run && run.node_runs ? run.node_runs : [];
    });
    return requestRun(P6_ROUTES.nodeRecords).then(function (payload) {
      return payload && payload.nodes ? payload.nodes : payload;
    });
  }

  function getScheduleResult() {
    return mockValue('SCHEDULE_RESULT')();
  }

  function getMermaidSource() {
    if (mode === 'mock') return mockValue('MERMAID_SOURCE')();
    return requestRun(P6_ROUTES.mermaidSource).then(function (payload) {
      return payload && typeof payload.source === 'string' ? payload.source : '';
    });
  }

  function getQualityResult() {
    if (mode === 'mock') return mockValue('QUALITY_RESULT')();
    return requestRun(P6_ROUTES.qualityResult);
  }

  function getQualityTraceMatrix() {
    if (mode === 'mock') return mockValue('QUALITY_TRACE_MATRIX')();
    return requestRun(P6_ROUTES.qualityTraceMatrix).then(function (payload) {
      return payload && payload.matrix ? payload.matrix : payload;
    });
  }

  function getErrorSnapshot() {
    if (mode === 'mock') return mockValue('ERROR_SNAPSHOT')();
    return requestRun(P6_ROUTES.errorSnapshot).then(function (payload) {
      return payload && payload.events ? payload.events : payload;
    });
  }

  function getHealth() {
    if (mode === 'mock') return Promise.resolve({ ok: true, service: 'p5-mock', version: '0.1.0' });
    return request(P6_ROUTES.health);
  }

  function getRuns() {
    if (mode === 'mock') return Promise.resolve((getMock().versionAuditMock || {}).runs || []);
    return request(P6_ROUTES.runs).then(function (payload) {
      return payload && payload.runs ? payload.runs : payload;
    });
  }

  function getRunDetail(runId) {
    var target = runId || currentRunId;
    if (mode === 'mock') return Promise.resolve(getMock().versionAuditMock || {});
    return request(P6_ROUTES.runDetail.replace('{run_id}', encodeURIComponent(target)));
  }

  function getArtifacts() {
    if (mode === 'mock') return Promise.resolve((getMock().executionConsoleMock || {}).artifacts || []);
    return requestRun(P6_ROUTES.artifacts).then(function (payload) {
      return payload && payload.artifacts ? payload.artifacts : payload;
    });
  }

  function searchEvidence(query) {
    if (mode === 'mock') {
      var hits = ((getMock().versionAuditMock || {}).evidenceSearch || {}).hits || [];
      var term = String(query || '').toLowerCase();
      return Promise.resolve(hits.filter(function (hit) {
        return !term || (hit.summary + ' ' + hit.id + ' ' + hit.nodeId).toLowerCase().indexOf(term) >= 0;
      }));
    }
    return request(P6_ROUTES.evidenceSearch, { q: query }).then(function (payload) {
      return payload && payload.results ? payload.results : payload;
    });
  }

  function getDoctor() {
    if (mode === 'mock') return Promise.resolve({ ok: true, db: 'mock', counts: {} });
    return request(P6_ROUTES.doctor);
  }

  function getReviewEvents() {
    if (mode === 'mock') return Promise.resolve(getMock().REVIEW_EVENTS || []);
    return getEventList().then(function (events) {
      return (events || []).filter(function (event) {
        return String(event.event_type || '').indexOf('REVIEW') === 0 ||
          String(event.event_type || '') === 'CHECKPOINT_RESTORED' ||
          String(event.event_type || '') === 'HUMAN_APPROVAL_RECORDED';
      });
    });
  }

  function getLoopRounds() {
    return Promise.resolve(getMock().LOOP_ROUNDS || []);
  }

  function getVersionSnapshot() {
    return Promise.resolve(getMock().VERSION_SNAPSHOT || {});
  }

  function getQualityHistory() {
    return Promise.resolve(getMock().QUALITY_HISTORY || []);
  }

  function getAttemptLedger() {
    return Promise.resolve(getMock().ATTEMPT_LEDGER || {});
  }

  function getCheckpoints() {
    return Promise.resolve(getMock().CHECKPOINTS || []);
  }

  function getProposalReviews() {
    return Promise.resolve(getMock().PROPOSAL_REVIEWS || []);
  }

  function getCritiques() {
    return Promise.resolve(getMock().CRITIQUES || []);
  }

  function getDecompositionResult() {
    return Promise.resolve(getMock().DECOMPOSITION_RESULT || {});
  }

  function getAcceptanceProposalResult() {
    return Promise.resolve(getMock().ACCEPTANCE_PROPOSAL_RESULT || {});
  }

  var EVENT_TYPES = Object.freeze([
    'RUN_STARTED', 'RUN_COMPLETED', 'RUN_FAILED', 'RUN_CANCELLED',
    'NODE_STARTED', 'NODE_FINISHED', 'TASK_TRANSITION',
    'REVIEW_STARTED', 'REVIEW_OPINION', 'REVIEW_CONSENSUS',
    'RUN_PAUSED', 'RUN_RESUMED', 'NODE_SKIPPED', 'NODE_RETRIED',
    'REWORK_LIMIT_REACHED', 'HUMAN_APPROVAL_RECORDED',
    'CHECKPOINT_CREATED', 'CHECKPOINT_RESTORED', 'CONTROL_OPERATION'
  ]);

  function streamEvents(query, onEvent, onError) {
    var url = buildUrl(P6_ROUTES.events, query || { stream: 1 });
    var source = new global.EventSource(url);
    function dispatch(event) {
      if (!event || !event.data) return;
      try {
        onEvent(JSON.parse(event.data));
      } catch (error) {
        if (onError) onError(error);
      }
    }
    source.addEventListener('message', dispatch);
    EVENT_TYPES.forEach(function (type) {
      source.addEventListener(type, dispatch);
    });
    if (onError) source.onerror = onError;
    return source;
  }

  function postJson(path, body) {
    if (mode === 'mock') return Promise.resolve({ ok: true, mock: true });
    return fetch(buildUrl(path), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    }).then(function (response) {
      if (!response.ok) throw new Error('P5Adapter: HTTP ' + response.status + ' ' + path);
      return response.json().then(unwrap);
    });
  }

  function postJsonSafe(path, body) {
    var local = mode === 'mock';
    try {
      return postJson(path, body).then(function (payload) {
        return { ok: true, local: local, payload: payload };
      }).catch(function (error) {
        return {
          ok: false,
          local: true,
          error: error && error.message ? error.message : String(error)
        };
      });
    } catch (error) {
      return Promise.resolve({
        ok: false,
        local: true,
        error: error && error.message ? error.message : String(error)
      });
    }
  }

  function ingest(payload) { return postJson(P6_ROUTES.ingest, payload); }
  function addIntervention(payload) { return postJson(P6_ROUTES.interventions, payload); }
  function addEvidence(payload) { return postJson(P6_ROUTES.evidence, payload); }

  function createIdea(payload) { return postJsonSafe(P6_ROUTES.ideas, payload); }
  function confirmSpec(payload) { return postJsonSafe(P6_ROUTES.specConfirm, payload); }
  function startRun(payload) { return postJsonSafe(P6_ROUTES.runStart, payload); }
  function retryNode(taskId, payload) {
    return postJsonSafe(
      P6_ROUTES.nodeRetry.replace('{task_id}', encodeURIComponent(taskId)),
      payload
    );
  }

  function setMode(nextMode) {
    if (nextMode !== 'mock' && nextMode !== 'real') {
      throw new Error('P5Adapter: mode 仅支持 mock 或 real');
    }
    mode = nextMode;
    return mode;
  }

  function getMode() { return mode; }
  function setToken(value) { token = value; }
  function getToken() { return token; }
  function setRunId(value) { currentRunId = value; }
  function getRunId() { return currentRunId; }

  var adapter = Object.freeze({
    getTaskGraph: getTaskGraph,
    getRunRecord: getRunRecord,
    getEventList: getEventList,
    getNodeRecords: getNodeRecords,
    getScheduleResult: getScheduleResult,
    getMermaidSource: getMermaidSource,
    getQualityResult: getQualityResult,
    getQualityTraceMatrix: getQualityTraceMatrix,
    getErrorSnapshot: getErrorSnapshot,
    getHealth: getHealth,
    getRuns: getRuns,
    getRunDetail: getRunDetail,
    getArtifacts: getArtifacts,
    searchEvidence: searchEvidence,
    getDoctor: getDoctor,
    getReviewEvents: getReviewEvents,
    getLoopRounds: getLoopRounds,
    getVersionSnapshot: getVersionSnapshot,
    getQualityHistory: getQualityHistory,
    getAttemptLedger: getAttemptLedger,
    getCheckpoints: getCheckpoints,
    getProposalReviews: getProposalReviews,
    getCritiques: getCritiques,
    getDecompositionResult: getDecompositionResult,
    getAcceptanceProposalResult: getAcceptanceProposalResult,
    streamEvents: streamEvents,
    ingest: ingest,
    addIntervention: addIntervention,
    addEvidence: addEvidence,
    createIdea: createIdea,
    confirmSpec: confirmSpec,
    startRun: startRun,
    retryNode: retryNode,
    setMode: setMode,
    getMode: getMode,
    setToken: setToken,
    getToken: getToken,
    setRunId: setRunId,
    getRunId: getRunId,
    unwrap: unwrap,
    P6_ROUTES: P6_ROUTES,
    REAL_ROUTES: REAL_ROUTES
  });

  global.P5Adapter = adapter;
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = adapter;
  }
})(typeof window !== 'undefined' ? window : globalThis);
