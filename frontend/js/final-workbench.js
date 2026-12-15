import {connectTasks, defaultPositions, renderCanvas} from "./workflow-canvas.mjs";
import {pageTitles, resumeStage} from "./workspace-pages.mjs";

const byId = id => document.getElementById(id);
const query = new URLSearchParams(location.search);
const token = query.get("token");
const sections = new Set(Object.keys(pageTitles));
const state = {graph: null, preview: null, version: null, run: null, activeRun: null, draftNode: null, runNode: null, runs: [], zoom: 1};
const labels = {
  PENDING: "待执行", RUNNING: "执行中", PAUSED: "已暂停", WAITING_APPROVAL: "待审批",
  PASSED: "通过", FAILED: "失败", RETURNED: "待返工", BLOCKED: "阻塞", COMPLETED: "已完成",
  RUN_STARTED: "启动运行", NODE_STARTED: "开始尝试", NODE_FINISHED: "完成尝试", RUN_WAITING: "等待处理",
  RUN_FINISHED: "运行结束", APPROVE: "人工通过", REJECT: "人工退回", PAUSE: "暂停",
  RESUME: "继续", RETRY: "重试", RECOVERED: "从数据库恢复",
  REWORK_PROPOSED: "形成返工方案", ROLLBACK: "确认回退并重跑",
  DEFECT_OPENED: "登记缺陷", DEFECT_REPAIRED: "分项修补", DEFECT_CLOSED: "人工核销", DEFECT_REOPENED: "退回该缺陷",
  DEFECT_ANALYZED: "AI 分析本项缺陷",
};
const translate = key => labels[key] || key;

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

async function api(path, body) {
  const headers = token ? {Authorization: "Bearer " + token} : {};
  const options = {headers, cache: "no-store"};
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    Object.assign(options, {method: "POST", body: JSON.stringify(body)});
  }
  const response = await fetch("/api/final/" + path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "请求失败");
  return data;
}

function notice(message, error = false) {
  const target = byId("notice");
  target.hidden = !message;
  target.textContent = message;
  target.classList.toggle("error", error);
}

function bind(id, operation) {
  const button = byId(id);
  button.addEventListener("click", async () => {
    button.disabled = true;
    notice("");
    try {
      await operation();
    } catch (error) {
      notice(error.message, true);
    } finally {
      button.disabled = false;
      syncDraft();
    }
  });
}

function page(name) {
  const previous = document.body.dataset.section;
  document.body.dataset.section = name;
  for (const section of document.querySelectorAll("main > section")) {
    section.hidden = (section.dataset.stage || section.id) !== name;
  }
  byId("pageTitle").textContent = pageTitles[name];
  for (const button of document.querySelectorAll(".rail nav [data-workspace], #runTab, #deliveryTab, #modelsTab")) {
    const active = (button.dataset.workspace || {runTab: "execution", deliveryTab: "delivery", modelsTab: "models"}[button.id]) === name;
    button.classList.toggle("selected", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (name === "delivery") renderDelivery();
  if (name === "execution" && state.run) renderRun();
  renderHandoff();
  if (previous !== name) window.scrollTo(0, 0);
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
}

window.addEventListener("hashchange", () => {
  const name = location.hash.slice(1);
  if (sections.has(name)) page(name);
});

function clearPlan() {
  Object.assign(state, {graph: null, preview: null, version: null, draftNode: null});
  byId("draftGraph").replaceChildren(element("div", "生成计划后，在这里查看任务依赖。", "empty"));
  byId("planDetails").hidden = true;
  byId("editor").hidden = true;
  byId("inspectorEmpty").hidden = false;
  byId("projectName").textContent = byId("title").value.trim() || "新工作流";
  byId("planMeta").textContent = "等待生成任务计划";
  syncDraft();
}

function loadSpec(spec, caseId) {
  byId("spec").value = JSON.stringify(spec, null, 2);
  byId("title").value = spec.title;
  byId("requirements").value = (spec.requirements || []).map(item => item.title).join("\n");
  const criteria = (spec.requirements || []).map(item => item.description === item.title ? "" : item.description);
  byId("criteria").value = criteria.join("\n");
  byId("criteriaLabel").hidden = !criteria.some(Boolean);
  byId("apiResource").value = spec.context?.api_resource || "";
  byId("architecture").hidden = true;
  byId("fixture").value = "normal";
  for (const button of byId("cases").children) button.classList.toggle("active", button.dataset.case === caseId);
  clearPlan();
}

const roles = {pm: "产品 Agent", architect: "架构 Agent", developer: "开发 Agent",
  tester: "测试 Agent", ux: "体验 Agent"};
const discussionStages = {PROPOSING: "五个角色正在独立提案", CRITIQUING: "各角色正在回应其他提案",
  SYNTHESIZING: "产品 Agent 正在综合讨论结果", AWAITING_APPROVAL: "讨论已完成，等待你确认需求",
  DESIGN_REVIEW: "需求基线已冻结，等待技术设计确认",
  APPROVED: "需求已确认 · Design Spec 已生成", FAILED: "讨论失败"};
const discussionIdKey = "taskflow.latest-discussion";
let discussion;
let discussionTimer;
let draftRevision = 0;
let savedGraph;
let openingProject = 0;

function rememberProject(record) {
  try { localStorage.setItem(discussionIdKey, record.id); } catch {}
  const url = new URL(location.href);
  url.searchParams.set("project", record.id);
  history.replaceState(null, "", url);
}

async function refreshProjects() {
  const {projects} = await api("discussions");
  const picker = byId("projectPicker");
  picker.replaceChildren(new Option("选择已保存项目", ""), ...projects.map(project =>
    new Option(project.title + " · 第 " + project.revision + " 轮", project.id)));
  picker.value = discussion?.id || "";
  picker.disabled = !projects.length;
  return projects;
}

async function openProject(id, navigate = true) {
  const request = ++openingProject;
  const [record, saved] = await Promise.all([api("discussions/" + id), api("discussions/" + id + "/draft")]);
  if (request !== openingProject) return;
  const origin = document.body.dataset.section;
  byId("idea").value = record.idea;
  if (!byId("discussionOnline").disabled) byId("discussionOnline").checked = record.mode === "model";
  byId("spec").value = "";
  byId("title").value = record.idea;
  clearPlan();
  savedGraph = saved.draft;
  draftRevision = saved.revision;
  rememberProject(record);
  watchDiscussion(record);
  if (record.spec) loadSpec(record.spec);
  if (saved.draft) {
    state.graph = saved.draft;
    state.preview = saved.preview;
    state.draftNode = saved.preview.order[0];
    byId("online").checked = saved.draft.planning_mode === "model";
    renderDraft();
  }
  byId("projectPicker").value = id;
  if (navigate) page(saved.draft ? "plan" : resumeStage(record.status));
  else if (origin === "plan" && saved.draft) { fitDraft(); renderDraft(); }
}

function discussionGroup(title, children, open = true) {
  const details = element("details");
  details.open = open;
  details.append(element("summary", title));
  const grid = element("div", undefined, "discussion-cards");
  grid.append(...children);
  details.append(grid);
  return details;
}

function discussionCard(title, points) {
  const card = element("article", undefined, "discussion-card");
  const list = element("ul");
  for (const point of points) list.append(element("li", point));
  card.append(element("h3", title), list);
  return card;
}

function renderHandoff() {
  const stage = document.body.dataset.section;
  const designStage = ["idea", "discussion", "requirements", "design", "plan"].includes(stage);
  byId("projectHandoff").hidden = !discussion || !designStage || stage === "idea";
  byId("handoffIdea").textContent = discussion?.consensus?.title || discussion?.idea || "";
  byId("handoffStatus").textContent = discussion ? discussionStages[discussion.status] : "";
  byId("resumeDiscussion").hidden = !discussion;
  byId("reviseDiscussionPanel").hidden = !discussion?.consensus || !["requirements", "design"].includes(stage);
  byId("confirmedPlanActions").hidden = !discussion?.spec || !!state.graph;
}

function renderDiscussion(record) {
  discussion = record;
  byId("discussionView").hidden = false;
  byId("discussionEmpty").hidden = true;
  byId("retryDiscussion").hidden = record.status !== "FAILED" || record.mode !== "model";
  const mode = record.mode === "model" ? "在线模型讨论" : "本地规则演示";
  byId("discussionStatus").textContent = `第 ${record.revision || 1} 轮 · ` + mode + " · " + discussionStages[record.status] +
    (record.error ? " · " + record.error : "");
  const groups = [];
  if (record.previous_id) {
    const history = element("details");
    history.append(element("summary", "退回意见与上一轮需求"), element("p", record.feedback));
    history.addEventListener("toggle", async () => {
      if (!history.open || history.dataset.loaded) return;
      try {
        const previous = await api("discussions/" + record.previous_id);
        history.dataset.loaded = "true";
        for (const item of previous.consensus.requirements) history.append(discussionCard(item.title, [item.acceptance]));
      } catch (error) { notice(error.message, true); }
    });
    groups.push(history);
  }
  if (record.proposals.length) groups.push(discussionGroup("角色独立提案",
    record.proposals.map(item => discussionCard(roles[item.role], item.points)), !record.critiques.length));
  if (record.critiques.length) groups.push(discussionGroup("交叉质疑与建议",
    record.critiques.map(item => discussionCard(`${roles[item.author]} → ${roles[item.target]}`,
      [item.concern, item.suggestion]))));
  if (!groups.length) groups.push(element("p", "角色提案会在完成后逐条显示。"));
  const transcript = byId("discussionTranscript");
  const expanded = new Map([...transcript.querySelectorAll(":scope > details")].map(detail =>
    [detail.firstElementChild.textContent, detail.open]));
  for (const group of groups) {
    if (group.tagName === "DETAILS" && expanded.has(group.firstElementChild.textContent)) {
      group.open = expanded.get(group.firstElementChild.textContent);
    }
  }
  transcript.replaceChildren(...groups);
  const agreed = record.consensus;
  byId("reviewRequirements").hidden = !agreed;
  byId("requirementsEmpty").hidden = !!agreed;
  byId("requirementsContent").hidden = !agreed;
  byId("requirementsState").hidden = !agreed;
  byId("requirementsState").textContent = record.status === "AWAITING_APPROVAL" ? "待确认" : "已冻结";
  byId("requirementsList").replaceChildren(...(agreed?.requirements || []).map((item, index) => {
    const row = element("article", undefined, "requirement-row");
    row.append(element("small", record.prd?.requirements[index]?.requirement_id || "草案"),
      element("h3", item.title), element("p", item.acceptance));
    return row;
  }));
  const notes = [];
  if (agreed?.open_questions.length) notes.push(discussionCard("待澄清", agreed.open_questions));
  if (agreed?.decisions.length) notes.push(discussionCard("讨论取舍", agreed.decisions));
  byId("decisionNotes").replaceChildren(...notes);
  byId("acceptDiscussion").hidden = record.status !== "AWAITING_APPROVAL";
  byId("viewDesign").hidden = !["DESIGN_REVIEW", "APPROVED"].includes(record.status);
  byId("downloadPrd").hidden = !record.prd;
  byId("designEmpty").hidden = !!record.contract;
  byId("designReview").hidden = record.status !== "DESIGN_REVIEW";
  if (record.status === "DESIGN_REVIEW") showDesignDraft(record);
  byId("confirmedDesign").hidden = !record.spec;
  byId("confirmedDesignSummary").textContent = record.spec
    ? `${record.spec.title} · ${record.spec.requirements.length} 条已确认需求` : "";
  byId("confirmedDesignSpec").textContent = record.spec ? JSON.stringify(record.spec, null, 2) : "";
  renderHandoff();
}

function designField(field = {name: "", label: "", type: "text", minimum: 1}) {
  const row = element("div", undefined, "design-field");
  for (const [key, caption] of [["name", "字段名"], ["label", "显示名称"], ["type", "类型"], ["minimum", "最小值或长度"]]) {
    const label = element("label", caption);
    const input = element(key === "type" ? "select" : "input");
    input.name = key;
    if (key === "type") {
      for (const [value, title] of [["text", "文本"], ["integer", "整数"]]) {
        const option = element("option", title);
        option.value = value;
        input.append(option);
      }
    } else {
      input.type = key === "minimum" ? "number" : "text";
    }
    input.value = field[key];
    label.append(input);
    row.append(label);
  }
  const remove = element("button", "移除");
  remove.onclick = () => row.remove();
  row.append(remove);
  byId("designFields").append(row);
}

function showDesignDraft(record) {
  const {contract} = record;
  byId("designResource").value = contract.resource;
  byId("designRead").value = contract.read;
  byId("designBy").value = contract.by || "";
  byId("designFields").replaceChildren();
  contract.fields.forEach(designField);
  byId("designRoutes").textContent = contract.profile === "ledger"
    ? "预算账本 · 分类月预算、草稿与入账作废、月报和 CSV · SQLite 持久化"
    : `拟定接口：POST /api/${contract.resource} · GET /api/${contract.resource} · SQLite 持久化`;
  const manual = record.prd.requirements.map(req => req.requirement_id)
    .filter(id => !contract.requirement_ids.includes(id));
  byId("designCoverage").textContent = "本契约自动验收 " + contract.requirement_ids.join("、") +
    (manual.length ? "。超出本次工程契约实施范围：" + manual.join("、") : "。");
  byId("designPartialLabel").hidden = !manual.length;
  byId("designPartial").checked = false;
}

function watchDiscussion(record) {
  clearTimeout(discussionTimer);
  renderDiscussion(record);
  if (!["PROPOSING", "CRITIQUING", "SYNTHESIZING"].includes(record.status)) return;
  discussionTimer = setTimeout(async () => {
    try {
      const updated = await api("discussions/" + record.id);
      if (discussion?.id === record.id) watchDiscussion(updated);
    } catch (error) {
      if (discussion?.id === record.id) notice(error.message, true);
    }
  }, 650);
}

byId("ideaForm").onsubmit = async event => {
  event.preventDefault();
  const idea = byId("idea").value.trim();
  byId("discuss").disabled = true;
  notice("");
  try {
    const record = await api("discussions", {idea, mode: byId("discussionOnline").checked ? "model" : "local"});
    byId("spec").value = "";
    byId("title").value = idea;
    byId("requirements").value = "";
    clearPlan();
    ++openingProject;
    draftRevision = 0;
    savedGraph = null;
    rememberProject(record);
    watchDiscussion(record);
    page("discussion");
    await refreshProjects();
  } catch (error) {
    notice(error.message, true);
  } finally {
    byId("discuss").disabled = false;
  }
};
document.querySelectorAll("[data-idea]").forEach(button => {
  button.onclick = () => { byId("idea").value = button.dataset.idea; byId("idea").focus(); };
});
bind("approveDiscussion", async () => {
  const id = discussion.id;
  const record = await api("discussions/" + id + "/approve", {operator: byId("ideaOperator").value,
    clarification: byId("clarification").value});
  if (discussion?.id !== id) return;
  renderDiscussion(record);
  if (record.spec) loadSpec(record.spec);
  byId("architecture").hidden = false;
  byId("designOutput").textContent = JSON.stringify(record.design, null, 2);
  page("design");
});
byId("addDesignField").onclick = () => {
  if (byId("designFields").children.length < 8) designField();
};
bind("confirmDesign", async () => {
  const id = discussion.id;
  const fields = [...byId("designFields").children].map(row => {
    const values = Object.fromEntries([...row.querySelectorAll("input, select")].map(input => [input.name, input.value.trim()]));
    values.minimum = Number(values.minimum);
    return values;
  });
  const contract = {resource: byId("designResource").value.trim(), read: byId("designRead").value,
    by: byId("designBy").value.trim() || null, fields};
  if (discussion.contract.profile) contract.profile = discussion.contract.profile;
  const record = await api("discussions/" + id + "/confirm-design", {operator: byId("designOperator").value, contract,
    accept_partial: byId("designPartial").checked});
  if (discussion?.id !== id) return;
  renderDiscussion(record);
  loadSpec(record.spec);
});
bind("reviseDiscussion", async () => {
  const id = discussion.id;
  const revised = await api("discussions/" + id + "/revise", {operator: byId("ideaOperator").value,
    feedback: byId("ideaFeedback").value});
  if (discussion?.id !== id) return;
  byId("ideaFeedback").value = "";
  byId("spec").value = "";
  clearPlan();
  draftRevision = 0;
  savedGraph = null;
  rememberProject(revised);
  watchDiscussion(revised);
  byId("reviseDiscussionPanel").open = false;
  page("discussion");
  await refreshProjects();
});
bind("retryDiscussion", async () => {
  const id = discussion.id;
  const restarted = await api("discussions/" + id + "/retry", {});
  if (discussion?.id === id) watchDiscussion(restarted);
});
async function planConfirmedDiscussion() {
  if (byId("spec").value !== JSON.stringify(discussion.spec, null, 2)) loadSpec(discussion.spec);
  await makePlan();
  page("plan");
}
bind("planDiscussion", planConfirmedDiscussion);
bind("planFromConfirmed", planConfirmedDiscussion);

function syncDraft() {
  renderHandoff();
  const ownsDraft = !!discussion?.spec && state.graph?.spec?.context?.discussion_id === discussion.id;
  byId("saveProjectDraft").disabled = !ownsDraft || savedGraph === state.graph;
  byId("downloadPlan").disabled = !state.graph;
  byId("projectDraftState").textContent = !ownsDraft ? "" :
    savedGraph === state.graph ? "已保存 · 草稿 v" + draftRevision : "未保存的编排修改";
  byId("preview").disabled = !state.graph;
  byId("autoLayout").disabled = !state.graph;
  byId("canvasTools").hidden = !state.graph;
  byId("zoomLevel").textContent = Math.round(state.zoom * 100) + "%";
  byId("zoomOut").disabled = state.zoom <= .45;
  byId("zoomIn").disabled = state.zoom >= 1.6;
  for (const button of byId("palette").children) {
    button.disabled = !state.graph;
    button.draggable = !!state.graph;
  }
  byId("paletteHint").textContent = state.graph ? "拖到画布，或点击添加。" : "生成任务计划后可拖入节点。";
  byId("freeze").disabled = !state.graph || !state.preview;
  byId("start").disabled = !state.version;
  const mode = state.graph?.implementation?.kind === "contract" ? "code-defect" :
    state.graph?.case === "community" ? "draft-visible" : "";
  const fixture = byId("fixture");
  byId("fixtureLabel").hidden = !mode;
  const ledger = state.graph?.implementation?.contract?.profile === "ledger";
  const fixtureKey = mode + (ledger ? ":ledger" : "");
  if (fixture.dataset.mode !== fixtureKey) {
    fixture.dataset.mode = fixtureKey;
    const regular = element("option", "正常执行");
    regular.value = "normal";
    fixture.replaceChildren(regular);
    if (mode) {
      const demo = element("option", mode === "code-defect" ? "演示：首版代码遗漏边界校验" : "草稿误公开（失败输入）");
      demo.value = mode;
      fixture.append(demo);
    }
    if (ledger) {
      const mixed = element("option", "演示：REVIEW 混合缺陷与逐条核销");
      mixed.value = "review-mixed";
      fixture.append(mixed);
    }
  }
  byId("version").textContent = state.version ? `v${state.version.revision} · ${state.version.digest.slice(0, 8)}` : "";
  const current = state.version ? 3 : state.graph ? 2 : byId("spec").value.trim() ? 1 : 0;
  [...byId("designSteps").children].forEach((step, index) => {
    step.classList.toggle("current", index === current);
    step.classList.toggle("done", index < current);
    if (index === current) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  });
}

function getWaves(graph) {
  const waves = [];
  const placed = new Set();
  let remaining = graph.tasks.slice();
  while (remaining.length) {
    const wave = remaining.filter(node => node.dependencies.every(dep => placed.has(dep)));
    if (!wave.length) throw new Error("依赖无效，请检查循环或未知任务");
    waves.push(wave.map(task => task.task_id));
    for (const task of wave) placed.add(task.task_id);
    remaining = remaining.filter(task => !placed.has(task.task_id));
  }
  return waves;
}

function table(headers, rows) {
  const wrap = element("div", undefined, "table-scroll");
  const content = element("table");
  const head = element("thead");
  const headings = element("tr");
  for (const header of headers) headings.append(element("th", header));
  head.append(headings);
  const body = element("tbody");
  for (const row of rows) {
    const line = element("tr");
    for (const value of row) {
      const cell = element("td");
      if (value instanceof Node) cell.append(value);
      else cell.textContent = value ?? "—";
      line.append(cell);
    }
    body.append(line);
  }
  content.append(head, body);
  wrap.append(content);
  return wrap;
}

function renderEditor() {
  const target = byId("editor");
  const task = state.graph.tasks.find(item => item.task_id === state.draftNode);
  target.hidden = !task;
  byId("inspectorEmpty").hidden = !!task;
  if (!task) return;
  const heading = element("h2", `${task.task_id} · ${task.title}`);
  const fields = element("div", undefined, "editor-fields");
  const taskName = element("input");
  taskName.value = task.title;
  taskName.maxLength = 100;
  const deliverable = element("input");
  deliverable.value = task.deliverable;
  deliverable.maxLength = 100;
  const role = element("input");
  role.value = task.role;
  role.maxLength = 48;
  const deps = element("input");
  deps.value = task.dependencies.join(", ");
  const gate = element("input");
  gate.type = "checkbox";
  gate.checked = task.human_gate;
  const save = element("button", "应用并校验");
  [["任务名称", taskName], ["交付物", deliverable], ["执行角色", role],
    ["前置任务 ID（逗号分隔）", deps], ["人工审批", gate]].forEach(([title, input]) => {
    const label = element("label", title);
    label.append(input);
    fields.append(label);
  });
  fields.append(save);
  save.onclick = async () => {
    save.disabled = true;
    try {
      const graph = structuredClone(state.graph);
      const edited = graph.tasks.find(item => item.task_id === task.task_id);
      Object.assign(edited, {title: taskName.value.trim(), deliverable: deliverable.value.trim(),
        role: role.value.trim(), dependencies: deps.value.split(/[,，]/).map(value => value.trim()).filter(Boolean), human_gate: gate.checked});
      const next = await api("preview", {graph});
      const affected = new Set([task.task_id]);
      for (const key of next.order) {
        const item = graph.tasks.find(candidate => candidate.task_id === key);
        if (item.dependencies.some(dep => affected.has(dep))) affected.add(key);
      }
      state.graph = graph;
      state.preview = next;
      state.version = null;
      renderDraft();
      notice("校验通过。涉及任务 " + [...affected].join("、"));
    } catch (error) {
      notice(error.message, true);
    } finally {
      save.disabled = false;
    }
  };
  target.replaceChildren(heading, element("p", task.deliverable), fields);
}

function drawDraft() {
  const graph = state.graph;
  renderCanvas(byId("draftGraph"), graph, state.preview.waves, {
    zoom: state.zoom,
    translate,
    selected: state.draftNode,
    select(key) {
      state.draftNode = key;
      renderDraft();
    },
    move(key, position) {
      const updated = structuredClone(state.graph);
      updated.tasks.find(task => task.task_id === key).position = position;
      state.graph = updated;
      state.version = null;
      state.draftNode = key;
      renderDraft();
      notice("已调整节点位置。冻结版本可保存画布布局。");
    },
    async link(source, destination) {
      try {
        const original = state.graph;
        const updated = connectTasks(original, source, destination);
        const positions = defaultPositions(state.preview.waves);
        for (const task of updated.tasks) task.position ||= positions.get(task.task_id);
        const checked = await api("preview", {graph: updated});
        if (original !== state.graph) return;
        Object.assign(state, {graph: updated, preview: checked, version: null, draftNode: destination});
        renderDraft();
        notice(`已添加依赖 ${source} → ${destination}`);
      } catch (error) {
        notice(error.message, true);
      }
    },
  });
}

function fitDraft() {
  const canvas = byId("draftGraph");
  const positions = defaultPositions(state.preview.waves);
  const extent = state.graph.tasks.map(task => task.position || positions.get(task.task_id));
  const width = Math.max(...extent.map(position => position.x + 190));
  const height = Math.max(...extent.map(position => position.y + 132));
  state.zoom = Math.max(.45, Math.min(1, (canvas.clientWidth - 10) / width, (canvas.clientHeight - 10) / height));
  canvas.scrollLeft = 0;
  canvas.scrollTop = 0;
}

function renderDraft() {
  const graph = state.graph;
  const delivery = graph.implementation ? " · 可运行应用" : "";
  byId("projectName").textContent = graph.name;
  byId("planMeta").textContent = `${graph.tasks.length} 个节点 · ${state.preview.waves.length} 个批次 · ${graph.planning_mode === "model" ? "在线 PM" : "本地规则 PM"}${delivery}`;
  drawDraft();
  renderEditor();
  byId("planDetails").hidden = false;
  const currentTasks = new Map(graph.tasks.map(task => [task.task_id, task]));
  byId("wbs").replaceChildren(table(["层级", "工作项", "角色", "交付物"],
    graph.wbs.map(row => {
      const task = currentTasks.get(row.task_id);
      return [row.level, task?.title || row.title, task?.role || row.owner_role, task?.deliverable || row.deliverable];
    })));
  byId("trace").replaceChildren(table(["需求", "任务", "验收项", "计划测试"],
    graph.trace.map(row => [row.requirement_id + " · " + row.title, row.task_ids.join("、"), row.acceptance_ids.join("、"), row.test_ids.join("、")])));
  syncDraft();
}

const paletteRoles = {architect: "架构", developer: "开发", tester: "测试", reviewer: "评审", observer: "观测"};
const paletteMime = "application/x-taskflow-role";

async function addFromPalette(role, position) {
  if (!state.graph || !Object.hasOwn(paletteRoles, role)) return;
  const original = state.graph;
  const graph = structuredClone(original);
  const current = defaultPositions(state.preview.waves);
  for (const task of graph.tasks) task.position ||= current.get(task.task_id);
  try {
    const result = await api("tasks", {graph, role, position});
    if (state.graph !== original) return;
    Object.assign(state, {graph: result.graph, preview: result.preview, version: null, draftNode: result.task_id});
    renderDraft();
    notice("已添加 " + paletteRoles[role] + "节点。校验依赖后可冻结新版。");
  } catch (error) {
    notice(error.message, true);
  }
}

for (const [role, label] of Object.entries(paletteRoles)) {
  const button = element("button", label);
  button.dataset.role = role;
  button.disabled = true;
  button.onclick = () => addFromPalette(role);
  button.ondragstart = event => {
    event.dataTransfer.setData(paletteMime, role);
    event.dataTransfer.effectAllowed = "copy";
  };
  button.ondragend = () => byId("draftGraph").classList.remove("drop-target");
  byId("palette").append(button);
}
byId("draftGraph").ondragover = event => {
  if (!state.graph || !event.dataTransfer.types.includes(paletteMime)) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "copy";
  byId("draftGraph").classList.add("drop-target");
};
byId("draftGraph").ondragleave = event => {
  if (!byId("draftGraph").contains(event.relatedTarget)) byId("draftGraph").classList.remove("drop-target");
};
byId("draftGraph").ondrop = event => {
  const role = event.dataTransfer.getData(paletteMime);
  if (!state.graph || !Object.hasOwn(paletteRoles, role)) return;
  event.preventDefault();
  const canvas = byId("draftGraph");
  canvas.classList.remove("drop-target");
  const board = canvas.firstElementChild.getBoundingClientRect();
  const bound = value => Math.max(12, Math.min(40000, Math.round(value)));
  addFromPalette(role, {x: bound((event.clientX - board.left) / state.zoom - 80),
    y: bound((event.clientY - board.top) / state.zoom - 35)});
};

function formatTime(value) {
  return value ? new Date(value).toLocaleTimeString("zh-CN", {hour12: false, fractionalSecondDigits: 3}) : "—";
}

async function refreshHistory() {
  const {runs} = await api("runs");
  state.runs = runs;
  const history = byId("history");
  history.replaceChildren(...runs.map(run => {
    const button = element("button", run.name, run.id === state.activeRun ? "selected" : "");
    button.append(element("small", `v${run.revision} · ${translate(run.status)} · ${run.id.slice(-6)}`));
    button.onclick = () => openRun(run.id).catch(error => notice(error.message, true));
    return button;
  }));
  if (!runs.length) history.append(element("small", "暂无正式运行"));
  refreshCompareChoices();
  renderDeliveryLibrary();
}

function refreshCompareChoices() {
  const select = byId("compareBaseline");
  const selected = select.value;
  const options = state.runs.filter(run => run.id !== state.activeRun &&
    run.graph_id === state.run?.graph.graph_id);
  select.replaceChildren(...options.map(run => {
    const option = element("option", `v${run.revision} · ${translate(run.status)} · ${run.id.slice(-6)}`);
    option.value = run.id;
    return option;
  }));
  if (!options.length) select.append(element("option", "该工作流需要两次运行"));
  if (options.some(run => run.id === selected)) select.value = selected;
  byId("compareRun").disabled = !options.length;
}

async function openRun(id, destination = "execution") {
  state.activeRun = id;
  state.runNode = null;
  byId("comparisonResults").replaceChildren();
  const run = await api("runs/" + id);
  if (state.activeRun !== id) return;
  state.run = run;
  state.runNode = Object.keys(run.nodes).find(key => run.nodes[key].status === "FAILED") || null;
  showReviewPanel(false);
  page(destination);
  await refreshHistory();
}

function showReviewPanel(compare) {
  byId("timelinePanel").hidden = compare;
  byId("comparisonPanel").hidden = !compare;
  for (const [id, active] of [["timelineTab", !compare], ["compareTab", compare]]) {
    byId(id).classList.toggle("selected", active);
    byId(id).setAttribute("aria-pressed", String(active));
  }
}

function renderActions(run) {
  const actions = {
    RUNNING: [["pause", "暂停"]],
    PAUSED: [["resume", "继续执行"]],
    FAILED: [["rework", "分析返工"], ["retry", "重试当前输入"]],
    RETURNED: [["rework", "分析返工"]],
    WAITING_APPROVAL: [["approve", "审批通过"], ["reject", "填写意见并退回"]],
  }[run.status] || [];
  const target = byId("runActions");
  byId("controls").hidden = !actions.length;
  byId("reworkMode").hidden = !["FAILED", "RETURNED"].includes(run.status);
  target.replaceChildren(...actions.map(([action, label]) => {
    const button = element("button", label, ["approve", "rework"].includes(action) ? "primary" : "");
    const issues = run.review_issues || [];
    button.disabled = (action === "approve" && issues.some(issue => issue.status !== "CLOSED")) ||
      (action === "reject" && issues.length > 0);
    button.onclick = async () => {
      for (const control of target.children) control.disabled = true;
      notice("");
      try {
        const values = {action, operator: byId("operator").value, comment: byId("comment").value};
        const updated = action === "rework" ? await api("runs/" + run.id + "/rework", {
          comment: values.comment, mode: byId("reworkOnline").checked ? "model" : "local",
        }) : await api("runs/" + run.id + "/action", values);
        if (state.activeRun !== run.id) return;
        state.run = updated;
        byId("comment").value = "";
        renderRun();
        await refreshHistory();
      } catch (error) {
        notice(error.message, true);
      } finally {
        if (state.run && state.activeRun === run.id) renderActions(state.run);
      }
    };
    return button;
  }));
  renderRework(run);
}

async function updateDefect(run, values) {
  notice("");
  const updated = await api("runs/" + run.id + "/review-issue", {
    operator: byId("operator").value, note: byId("comment").value, ...values,
  });
  if (state.activeRun !== run.id) return;
  state.run = updated;
  renderRun();
  byId("comment").value = "";
}

function renderDefects(run) {
  const issues = run.review_issues || [];
  const live = run.status === "WAITING_APPROVAL";
  byId("defectPanel").hidden = !live && !issues.length;
  byId("addDefect").hidden = !live;
  byId("defectCount").textContent = `${issues.filter(issue => issue.status === "CLOSED").length} / ${issues.length} 已核销`;
  byId("defectList").replaceChildren(...issues.map(issue => {
    const card = element("article", undefined, "defect-card");
    const status = {OPEN: "待处理", READY: "待核销", CLOSED: "已核销"};
    card.append(element("h3", issue.title), element("p",
      [issue.id, issue.owner, issue.file, issue.check, status[issue.status]].filter(Boolean).join(" · ")));
    const details = element("details");
    details.append(element("summary", "复现证据与修补记录"));
    const proof = issue.evidence?.result;
    if (proof) details.append(element("p", "证据工件 " + issue.evidence.artifact));
    details.append(element("pre", proof
      ? JSON.stringify({预期: proof.expected, 实测: proof.actual}, null, 2) : issue.evidence));
    if (issue.advice) details.append(element("p", "AI 分析 · " + issue.advice.diagnosis),
      element("p", "复验建议 · " + issue.advice.verification));
    if (issue.repair) {
      const result = issue.repair.result;
      details.append(element("p", result ? "复验通过 · " + result.acceptance_id : "人工提交的修复证据"));
      if (result) details.append(element("p", "修复后实测 " + JSON.stringify(result.actual)));
      details.append(element("pre", issue.repair.patch || issue.repair.evidence));
    }
    if (issue.decision) details.append(element("p", issue.decision.operator + " · " + issue.decision.note));
    card.append(details);
    if (!live || issue.status === "CLOSED") return card;
    const operations = issue.status === "OPEN"
      ? issue.origin === "human" ? [["submit", "提交修复证据"]] : issue.file ? [["repair", "修补并复验该项"]] : []
      : issue.origin === "human" ? [["close", "核销"], ["reopen", "退回该缺陷"]] : [["close", "核销"]];
    if (issue.status === "OPEN" && !byId("reworkOnline").disabled) operations.push(["analyze", "AI 分析本项"]);
    for (const [action, label] of operations) {
      const button = element("button", label);
      button.onclick = async () => {
        button.disabled = true;
        try { await updateDefect(run, {id: issue.id, action}); }
        catch (error) { notice(error.message, true); }
        finally { button.disabled = false; }
      };
      card.append(button);
    }
    return card;
  }));
}

byId("addDefect").onsubmit = async event => {
  event.preventDefault();
  try {
    await updateDefect(state.run, {action: "add", title: byId("defectTitle").value,
      owner: byId("defectOwner").value, note: byId("defectEvidence").value});
    event.target.reset();
  } catch (error) { notice(error.message, true); }
};

function renderRework(run) {
  const proposal = run.rework_proposal;
  byId("reworkPanel").hidden = !proposal;
  if (!proposal) return;
  byId("reworkSource").textContent = proposal.mode === "model" ? "在线 AI 建议" : "本地规则建议";
  const evidence = byId("reworkEvidence");
  const steps = element("ul");
  proposal.steps.forEach(step => steps.append(element("li", step)));
  evidence.replaceChildren(element("p", proposal.reason), element("p", proposal.diagnosis), steps);
  for (const ref of proposal.evidence) {
    const [, node, attempt] = ref.split("/");
    const button = element("button", `证据 ${node} / #${attempt}`);
    button.onclick = () => {
      state.runNode = node;
      renderAttempts(run);
      byId(`attempt-${node}-${attempt}`)?.scrollIntoView({block: "nearest"});
    };
    evidence.append(button);
  }
  const picker = byId("rollbackTarget");
  picker.replaceChildren(...proposal.candidates.map(item => {
    const option = element("option", item.id + " · " + item.title);
    option.value = item.id;
    return option;
  }));
  picker.value = proposal.target;
  picker.onchange = () => {
    const affected = new Set([picker.value]);
    for (const wave of getWaves(run.graph)) for (const key of wave) {
      const task = run.graph.tasks.find(item => item.task_id === key);
      if (task.dependencies.some(dep => affected.has(dep))) affected.add(key);
    }
    byId("rollbackImpact").textContent = "将重跑 " + [...affected].join("、") + "。旧尝试保留。";
  };
  picker.onchange();
  byId("repairFixtureLabel").hidden = run.fixture !== "draft-visible";
  byId("repairFixture").checked = false;
}

bind("confirmRollback", async () => {
  const run = state.run;
  const updated = await api("runs/" + run.id + "/rollback", {proposal_id: run.rework_proposal.id,
    target: byId("rollbackTarget").value, operator: byId("operator").value,
    correct_fixture: !byId("repairFixtureLabel").hidden && byId("repairFixture").checked});
  if (state.activeRun !== run.id) return;
  state.run = updated;
  renderRun();
  await refreshHistory();
});

function renderAttempts(run) {
  const target = byId("attempts");
  const task = run.graph.tasks.find(item => item.task_id === state.runNode);
  if (!task) {
    target.replaceChildren(element("p", "选择图上的节点，查看输入、结果和尝试记录。"));
    return;
  }
  const node = run.nodes[task.task_id];
  target.replaceChildren(element("h2", task.title), element("p", `${task.task_id} · ${translate(node.status)}`));
  node.attempts.forEach(attempt => {
    const detail = element("details");
    detail.id = `attempt-${task.task_id}-${attempt.number}`;
    detail.open = true;
    const start = new Date(attempt.started_at);
    const end = new Date(attempt.finished_at);
    detail.append(element("summary", `尝试 ${attempt.number} · ${translate(attempt.status)} · ${end - start} ms`));
    const artifact = attempt.artifact;
    if (artifact.checks.length) detail.append(table(["验收项", "预期", "实际", "结果"], artifact.checks.map(check => [
      check.acceptance_id + " · " + check.name, JSON.stringify(check.expected), JSON.stringify(check.actual), check.passed ? "通过" : "失败"
    ])));
    if (artifact.development?.patch) {
      const patch = element("details");
      patch.append(element("summary", "查看 P4 源码差异"), element("pre", artifact.development.patch));
      detail.append(patch);
    }
    detail.append(element("pre", JSON.stringify(artifact, null, 2)));
    target.append(detail);
  });
}

function renderComparison(data) {
  const target = byId("comparisonResults");
  const {baseline, candidate} = data;
  const labels = {normal: "正常输入", "draft-visible": "草稿误公开"};
  const fieldLabels = {title: "标题", role: "角色", dependencies: "依赖", human_gate: "人工审批",
    deliverable: "交付物", description: "描述", acceptance_ids: "验收项", priority: "优先级"};
  const kindLabels = {added: "新增", removed: "移除", modified: "修改"};
  const format = value => Array.isArray(value) ? value.join("、") || "无" : String(value ?? "无");
  const evidenceButton = run => {
    const failure = run.first_failure;
    if (!failure) return "未记录失败";
    const button = element("button", `第 ${failure.position} 次派发 · ${failure.node_id}`, "evidence-link");
    button.title = failure.evidence;
    button.onclick = async () => {
      try {
        if (state.activeRun !== run.id) await openRun(run.id);
        state.runNode = failure.node_id;
        renderRun();
        byId(`attempt-${failure.node_id}-${failure.attempt}`)?.scrollIntoView({block: "center"});
      } catch (error) {
        notice(error.message, true);
      }
    };
    return button;
  };
  const earlier = data.failure_attempts_earlier;
  const finding = earlier > 0 ? `相同异常输入和相同验收失败提前了 ${earlier} 次任务派发。`
    : earlier < 0 ? `相同异常输入和相同验收失败推迟了 ${-earlier} 次任务派发。`
    : earlier === 0 ? "相同验收失败发生在同一次派发。"
    : data.same_input ? "已对照初始输入、任务变更和各自的运行结果。"
    : "两次起始输入不同，结果同时受到输入差异的影响。";
  target.replaceChildren(element("p", finding),
    table(["运行", "版本", "初始 → 最终输入", "状态", "通过节点", "尝试", "失败", "首次失败证据"],
      [baseline, candidate].map(run => [run.id, `v${run.revision} · ${run.digest.slice(0, 8)}`,
        `${labels[run.initial_fixture]} → ${labels[run.final_fixture]}`, translate(run.status),
        run.passed_nodes, run.attempts, run.failed_attempts, evidenceButton(run)])));
  const rows = [
    ...data.tasks.map(change => ["任务", change]),
    ...data.requirements.map(change => ["需求", change]),
  ];
  target.append(element("h3", "冻结快照变更"));
  if (rows.length) {
    target.append(table(["工作项", "改动", "前后值"], rows.map(([type, change]) => [
      `${type} ${change.id} · ${change.title}`, kindLabels[change.kind],
      change.fields.map(field => `${fieldLabels[field.field]} ${format(field.before)} → ${format(field.after)}`).join("；") || "—",
    ])));
  } else {
    target.append(element("p", "两次运行的任务设置和需求条目一致。"));
  }
}

function renderEvents(run) {
  const onlyIssues = byId("onlyIssues").checked;
  const events = run.events.filter(event => !onlyIssues || ["FAILED", "BLOCKED", "RETURNED"].includes(event.state) ||
    (event.type.startsWith("DEFECT_") ||
      ["APPROVE", "REJECT", "RETRY", "PAUSE", "RESUME", "RECOVERED", "ROLLBACK", "REWORK_PROPOSED"].includes(event.type)));
  byId("events").replaceChildren(table(["序号", "时间", "事件", "节点", "状态或操作记录"],
    events.map(event => {
      let node = event.node_id;
      if (node) {
        const link = element("button", event.attempt ? node + " / #" + event.attempt : node, "evidence-link");
        link.onclick = () => {
          state.runNode = event.node_id;
          renderRun();
          byId("attempts").scrollIntoView({block: "nearest"});
        };
        node = link;
      }
      return [event.seq, formatTime(event.time), translate(event.type), node,
        [translate(event.state), event.operator, event.comment, event.message].filter(Boolean).join(" · ")];
    })));
}

function renderRun() {
  const run = state.run;
  if (!run) return;
  byId("runEmpty").hidden = true;
  byId("runView").hidden = false;
  byId("runId").textContent = run.id;
  byId("runName").textContent = run.name;
  const mode = run.graph.implementation ? "源码构建与进程验收" : run.graph.case ? "案例功能验收" : "通用工件执行";
  byId("runMeta").textContent = `冻结版本 v${run.revision} · ${run.digest.slice(0, 12)} · ${mode}`;
  byId("viewDelivery").hidden = !run.product;
  byId("openRunDiscussion").hidden = !run.graph.spec.context?.discussion_id;
  byId("runStatus").className = "status " + run.status;
  byId("runStatus").textContent = translate(run.status);
  const nodes = Object.values(run.nodes);
  const attempts = nodes.flatMap(node => node.attempts);
  byId("metrics").replaceChildren(...[
    `已通过 ${nodes.filter(node => node.status === "PASSED").length} / ${nodes.length}`,
    `${attempts.length} 次尝试`,
    `${attempts.filter(attempt => attempt.status === "FAILED").length} 次失败`,
    `${run.events.length} 条事件`,
  ].map(value => element("span", value)));
  renderCanvas(byId("runGraph"), run.graph, getWaves(run.graph), {
    translate,
    statuses: run.nodes,
    selected: state.runNode,
    select(key) {
      state.runNode = key;
      renderRun();
    },
  });
  renderAttempts(run);
  renderEvents(run);
  renderActions(run);
  renderDefects(run);
}

function downloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = element("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderDeliveryLibrary() {
  const rows = state.runs.filter(run => run.has_delivery);
  byId("deliveryLibrary").replaceChildren(...(rows.length ? rows.map(run => {
    const button = element("button", undefined, "delivery-row");
    button.type = "button";
    button.append(element("strong", run.name), element("span", "v" + run.revision),
      element("span", translate(run.status)), element("small", run.id));
    button.onclick = () => openRun(run.id, "delivery").catch(error => notice(error.message, true));
    return button;
  }) : [element("p", "完成一次应用构建后，交付记录会出现在这里。")]));
}

function renderDelivery() {
  const run = state.run;
  byId("deliveryEmpty").hidden = !!run?.product;
  byId("deliveryView").hidden = !run?.product;
  if (!run?.product) return;
  if (!Object.hasOwn(run.product.files, state.productFile)) state.productFile = "app.py";
  byId("deliveryId").textContent = run.id + " · v" + run.revision;
  byId("deliveryName").textContent = run.name;
  byId("deliveryState").textContent = translate(run.status) + " · Python 标准库 / HTML";
  byId("downloadPackage").disabled = run.status !== "COMPLETED";
  byId("productFiles").replaceChildren(...Object.keys(run.product.files).sort().map(name => {
    const button = element("button", name, name === state.productFile ? "active" : "");
    button.onclick = () => { state.productFile = name; renderDelivery(); };
    return button;
  }));
  byId("sourceFilename").textContent = state.productFile;
  byId("sourceDigest").textContent = "SHA-256 " + run.product.sha256[state.productFile];
  byId("sourcePreview").textContent = run.product.files[state.productFile];
  const rows = Object.entries(run.nodes).flatMap(([key, node]) => node.attempts.flatMap(attempt =>
    attempt.artifact.product_sha256 ? attempt.artifact.checks.map(check => [
      `${key} / #${attempt.number}`, check.name, JSON.stringify(check.expected),
      JSON.stringify(check.actual), check.passed ? "通过" : "失败",
    ]) : []));
  for (const check of run.review_verification?.checks || []) {
    rows.push(["REVIEW · 最新复验", check.name, JSON.stringify(check.expected),
      JSON.stringify(check.actual), check.passed ? "通过" : "失败"]);
  }
  byId("productChecks").replaceChildren(rows.length ?
    table(["尝试", "验收项", "预期", "实际", "结果"], rows) : element("p", "等待测试节点运行。"));
}

byId("projectPicker").onchange = event => {
  if (!event.target.value) return;
  openProject(event.target.value).catch(error => {
    notice(error.message, true);
    byId("projectPicker").value = discussion?.id || "";
  });
};
for (const button of document.querySelectorAll("[data-workspace]")) {
  button.onclick = () => page(button.dataset.workspace);
}
byId("resumeDiscussion").onclick = () => {
  if (discussion) page(savedGraph ? "plan" : resumeStage(discussion.status));
};
byId("openSpecImport").onclick = () => {
  page("plan");
  byId("inputDrawer").open = true;
  byId("spec").focus();
};
byId("runTab").onclick = () => page("execution");
byId("modelsTab").onclick = () => {
  page("models");
  loadModelSettings().catch(error => notice(error.message, true));
};
byId("timelineTab").onclick = () => showReviewPanel(false);
byId("compareTab").onclick = () => showReviewPanel(true);
byId("deliveryTab").onclick = () => page("delivery");
bind("refreshDeliveries", refreshHistory);
byId("viewDelivery").onclick = () => page("delivery");
byId("downloadFile").onclick = () => downloadBlob(new Blob([state.run.product.files[state.productFile]],
  {type: "text/plain; charset=utf-8"}), state.productFile);
function exportJson(value, filename) {
  downloadBlob(new Blob([JSON.stringify(value, null, 2) + "\n"], {type: "application/json"}), filename);
}
byId("downloadPrd").onclick = () => exportJson(discussion.prd, "prd.json");
byId("downloadDesign").onclick = () => exportJson(discussion.spec, "design-spec.json");
byId("downloadPlan").onclick = () => {
  const {spec, tasks, wbs, trace} = state.graph;
  exportJson({spec_id: spec.spec_id, revision: state.version?.revision, tasks, wbs, trace}, "workflow.json");
};
byId("downloadPackage").onclick = async () => {
  try {
    const headers = token ? {Authorization: "Bearer " + token} : {};
    const reply = await fetch(`/api/final/runs/${encodeURIComponent(state.run.id)}/delivery`, {headers});
    if (!reply.ok) throw new Error((await reply.json()).error || "无法下载交付包");
    downloadBlob(await reply.blob(), state.run.id + "-delivery.zip");
  } catch (error) {
    notice(error.message, true);
  }
};
byId("onlyIssues").onchange = () => state.run && renderEvents(state.run);
byId("compareBaseline").onchange = () => byId("comparisonResults").replaceChildren();
byId("copyDraft").onclick = () => {
  const graph = structuredClone(state.run.graph);
  if (graph.implementation) delete graph.implementation.files;
  loadSpec(graph.spec, graph.case);
  byId("online").checked = graph.planning_mode === "model";
  if (graph.case && !graph.implementation) {
    page("plan");
    notice("该历史运行使用旧版案例。请重新生成计划以加入源码构建任务。");
    return;
  }
  state.graph = graph;
  state.preview = {waves: getWaves(graph)};
  page("plan");
  renderDraft();
  notice(`已从 v${state.run.revision} 复制草稿。选择节点修改依赖和审批，再冻结后运行。`);
};
byId("spec").addEventListener("input", clearPlan);
byId("online").addEventListener("change", clearPlan);
byId("upload").addEventListener("change", async event => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    if (file.size > 131072) throw new Error("规格文件最多 128 KB");
    const spec = JSON.parse(await file.text());
    if (!spec || typeof spec !== "object" || !Array.isArray(spec.requirements)) throw new Error("规格缺少 requirements");
    loadSpec(spec);
    notice("规格已导入");
  } catch (error) {
    notice(error.message, true);
  } finally {
    event.target.value = "";
  }
});
byId("export").onclick = () => {
  const blob = new Blob([JSON.stringify(state.run, null, 2)], {type: "application/json"});
  downloadBlob(blob, state.run.id + ".json");
};
bind("refresh", refreshHistory);
bind("openRunDiscussion", async () => {
  const id = state.run.graph.spec.context.discussion_id;
  await openProject(id, false);
  if (state.run.graph.spec.context?.discussion_id === id && discussion?.id === id) page("discussion");
});
async function loadModelSettings() {
  const settings = await api("discussion-settings");
  const available = settings.online_available;
  byId("modelConfigured").textContent = available ? "已读取后端配置" : "缺少 LLM_API_KEY";
  byId("modelName").textContent = available ? settings.model : "—";
  byId("checkModel").disabled = !available;
  byId("reworkOnline").disabled = !available;
  byId("reworkOnline").checked = available;
  byId("discussionOnline").disabled = !available;
  if (!available) byId("discussionOnline").checked = false;
  byId("discussionModeHint").textContent = available ?
    "在线讨论会将这句想法和各角色意见发送给已配置的模型。" :
    "当前可用本地规则演示。配置 LLM_API_KEY 后可用在线模型进行逐角色讨论。";
  return settings;
}
bind("reloadModel", loadModelSettings);
byId("downloadEnv").onclick = () => downloadBlob(new Blob([
  "LLM_API_KEY=\nLLM_BASE_URL=\nLLM_MODEL=\n",
], {type: "text/plain; charset=utf-8"}), "taskflow.env.example");
byId("checkModel").onclick = async () => {
  const control = byId("checkModel");
  byId("modelResult").textContent = "正在发送一次最小模型请求…";
  control.disabled = true;
  try {
    const result = await api("model-check", {});
    byId("modelResult").textContent = "模型连接测试通过 · " + result.model;
  } catch (error) {
    byId("modelResult").textContent = error.message;
  } finally {
    control.disabled = false;
  }
};
bind("autoLayout", () => {
  const graph = structuredClone(state.graph);
  for (const task of graph.tasks) delete task.position;
  Object.assign(state, {graph, version: null});
  fitDraft();
  renderDraft();
  notice("已按依赖批次自动排版");
});
bind("zoomIn", () => { state.zoom = Math.min(1.6, state.zoom + .15); drawDraft(); });
bind("zoomOut", () => { state.zoom = Math.max(.45, state.zoom - .15); drawDraft(); });
bind("fitGraph", () => { fitDraft(); drawDraft(); });
bind("compareRun", async () => {
  const candidate = state.activeRun;
  const baseline = byId("compareBaseline").value;
  const params = new URLSearchParams({baseline, candidate});
  const result = await api("compare?" + params);
  if (state.activeRun === candidate && byId("compareBaseline").value === baseline) renderComparison(result);
});
bind("parseBrief", async () => {
  const input = byId("briefText").value;
  const {raw} = await api("intake/parse", {text: input});
  if (byId("briefText").value !== input) return;
  byId("title").value = raw.name.slice(0, 100);
  byId("requirements").value = raw.features.map(item => item.name.replace(/\s+/g, " ")).join("\n");
  byId("criteria").value = raw.features.map(item => item.acceptance.replace(/\s+/g, " ").slice(0, 500)).join("\n");
  byId("criteriaLabel").hidden = false;
  byId("spec").value = "";
  byId("architecture").hidden = true;
  clearPlan();
  notice("已整理功能和验收条件。请核对并编辑，确认后生成规格。");
});

bind("makeSpec", async () => {
  const criteria = byId("criteria").value.split("\n");
  const rows = byId("requirements").value.split("\n")
    .map((value, index) => ({title: value.trim(), criteria: criteria[index]?.trim() || ""}))
    .filter(row => row.title);
  const result = await api("intake", {title: byId("title").value,
    api_resource: byId("apiResource").value.trim(),
    requirements: rows.map(row => row.title), criteria: rows.map(row => row.criteria)});
  loadSpec(result.spec);
  byId("architecture").hidden = false;
  byId("designOutput").textContent = JSON.stringify(result.design, null, 2);
  notice("已生成规格与架构草案，可检查后提交 PM 规划。");
});
async function makePlan() {
  const source = byId("spec").value;
  const mode = byId("online").checked ? "model" : "local";
  const result = await api("plan", {spec: JSON.parse(source), mode});
  if (byId("spec").value !== source || byId("online").checked !== (mode === "model")) return;
  Object.assign(state, result, {version: null, draftNode: result.preview.order[0]});
  byId("inputDrawer").open = false;
  fitDraft();
  renderDraft();
}
bind("plan", makePlan);
bind("preview", async () => {
  state.preview = await api("preview", {graph: state.graph});
  renderDraft();
  notice("试运行通过。执行批次 " + state.preview.waves.map(wave => wave.join("、")).join(" → "));
});
bind("freeze", async () => {
  const graph = state.graph;
  const version = await api("freeze", {graph});
  if (graph !== state.graph) return;
  state.version = version;
  notice("已冻结版本 v" + state.version.revision);
});
bind("saveProjectDraft", async () => {
  const graph = state.graph;
  const id = discussion.id;
  const saved = await api("discussions/" + id + "/draft", {graph, revision: draftRevision});
  if (discussion?.id !== id) return;
  savedGraph = graph;
  draftRevision = saved.revision;
  notice("已保存编排草稿 v" + draftRevision);
});
bind("start", async () => {
  const run = await api("runs", {version_id: state.version.id,
    fixture: byId("fixtureLabel").hidden ? "normal" : byId("fixture").value});
  await openRun(run.id);
});

const initialSection = query.get("section") || location.hash.slice(1);
page(sections.has(initialSection) ? initialSection : "idea");
try {
  const [{cases}, settings, projects] = await Promise.all([api("cases"), loadModelSettings(), refreshProjects(), refreshHistory()]);
  byId("discussionOnline").checked = settings.online_available;
  const chooseCase = async item => {
    notice("");
    loadSpec(item.spec, item.id);
    try { await makePlan(); } catch (error) { notice(error.message, true); }
  };
  byId("cases").replaceChildren(...cases.map(item => {
    const button = element("button");
    button.dataset.case = item.id;
    button.textContent = item.name;
    button.onclick = () => chooseCase(item);
    return button;
  }));
  byId("connection").textContent = "服务已连接";
  byId("connection").classList.add("online");
  try {
    const previous = query.get("project") || localStorage.getItem(discussionIdKey) || projects[0]?.id;
    if (previous && !discussion && !byId("idea").value) {
      await openProject(previous, false);
    }
  } catch (error) { if (query.get("project")) notice(error.message, true); }
  let polling = false;
  setInterval(async () => {
    const id = state.activeRun;
    if (polling || !id || !["execution", "delivery"].includes(document.body.dataset.section) ||
        state.run?.status !== "RUNNING") return;
    polling = true;
    try {
      const updated = await api("runs/" + id);
      if (id !== state.activeRun || updated.events.length <= state.run.events.length) return;
      state.run = updated;
      if (byId("delivery").hidden) renderRun();
      else renderDelivery();
      if (updated.status !== "RUNNING") await refreshHistory();
    } catch (error) {
      notice(error.message, true);
    } finally {
      polling = false;
    }
  }, 450);
} catch (error) {
  byId("connection").textContent = "服务连接失败";
  byId("connection").classList.add("offline");
  notice(error.message, true);
}
