const NS = "http://www.w3.org/2000/svg";
const WIDTH = 162;
const LIMIT = 40000;

export function defaultPositions(waves) {
  return new Map(waves.flatMap((wave, column) => wave.map((id, row) =>
    [id, {x: 24 + column * 215, y: 38 + row * 112}])));
}

export function connectTasks(graph, source, destination) {
  const next = structuredClone(graph);
  const target = next.tasks.find(task => task.task_id === destination);
  if (source === destination || !target || !next.tasks.some(task => task.task_id === source)) {
    throw new Error("请选择两个不同的任务");
  }
  if (target.dependencies.includes(source)) throw new Error("这条依赖已经存在");
  target.dependencies.push(source);
  return next;
}

function svg(tag, attributes) {
  const node = document.createElementNS(NS, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function curve(from, to) {
  const bend = Math.max(36, Math.abs(to.x - from.x) * 0.42);
  return `M ${from.x} ${from.y} C ${from.x + bend} ${from.y} ${to.x - bend} ${to.y} ${to.x} ${to.y}`;
}

function point(event, board, zoom) {
  const origin = board.getBoundingClientRect();
  return {x: (event.clientX - origin.left) / zoom, y: (event.clientY - origin.top) / zoom};
}

function pointerDrag(handle, event, move, end, cancel) {
  if (event.button !== 0) return;
  const {pointerId} = event;
  handle.setPointerCapture(pointerId);
  const cleanup = () => {
    handle.removeEventListener("pointermove", onMove);
    handle.removeEventListener("pointerup", onEnd);
    handle.removeEventListener("pointercancel", onCancel);
    handle.removeEventListener("lostpointercapture", onCancel);
  };
  const onMove = next => { if (next.pointerId === pointerId) move(next); };
  const onEnd = next => {
    if (next.pointerId !== pointerId) return;
    cleanup();
    end(next);
  };
  const onCancel = next => {
    if (next.pointerId !== pointerId) return;
    cleanup();
    cancel();
  };
  handle.addEventListener("pointermove", onMove);
  handle.addEventListener("pointerup", onEnd);
  handle.addEventListener("pointercancel", onCancel);
  handle.addEventListener("lostpointercapture", onCancel);
}

export function renderCanvas(target, graph, waves, options) {
  const zoom = options.zoom || 1;
  const positions = defaultPositions(waves);
  const board = document.createElement("div");
  board.className = "flow-board";
  board.style.zoom = String(zoom);
  const edgeLayer = svg("svg", {"aria-hidden": "true"});
  const lines = svg("g", {});
  const markerId = "edge-arrow-" + target.id;
  const marker = svg("marker", {id: markerId, viewBox: "0 0 10 10", refX: 9, refY: 5,
    markerWidth: 7, markerHeight: 7, orient: "auto"});
  marker.append(svg("path", {d: "M0 1 L9 5 L0 9", fill: "none", stroke: "#7d95b1"}));
  const defs = svg("defs", {});
  defs.append(marker);
  edgeLayer.append(defs, lines);
  board.append(edgeLayer);
  const cards = new Map();
  const edges = [];
  let source;
  let guide;

  const update = () => {
    let width = Math.max(target.clientWidth / zoom, 300);
    let height = Math.max(target.clientHeight / zoom, 200);
    for (const [id, {shell}] of cards) {
      const {x, y} = positions.get(id);
      shell.style.left = x + "px";
      shell.style.top = y + "px";
      width = Math.max(width, x + WIDTH + 34);
      height = Math.max(height, y + shell.offsetHeight + 35);
    }
    board.style.width = width + "px";
    board.style.height = height + "px";
    edgeLayer.setAttribute("width", width);
    edgeLayer.setAttribute("height", height);
    for (const {from, to, path} of edges) path.setAttribute("d", curve(anchor(from, true), anchor(to, false)));
  };
  const anchor = (id, right) => {
    const position = positions.get(id);
    return {x: position.x + (right ? WIDTH : 0), y: position.y + cards.get(id).shell.offsetHeight / 2};
  };
  function setSource(id) {
    source = id;
    for (const [key, {outlet}] of cards) outlet?.setAttribute("aria-pressed", String(key === source));
    board.classList.toggle("linking", !!source);
  }
  function link(to) {
    const from = source;
    setSource(null);
    if (from) options.link(from, to);
  }
  board.addEventListener("keydown", event => {
    if (event.key === "Escape") setSource(null);
  });

  for (const task of graph.tasks) {
    const id = task.task_id;
    if (task.position) positions.set(id, {...task.position});
    const status = options.statuses?.[id]?.status || "";
    const shell = document.createElement("div");
    shell.className = "flow-card";
    shell.dataset.role = task.role;
    const button = document.createElement("button");
    button.type = "button";
    button.className = `node ${status} ${options.selected === id ? "active" : ""}`;
    const label = document.createElement("small");
    label.textContent = `${id} · ${status ? options.translate(status) : task.role}${task.human_gate ? " · 审批" : ""}`;
    const title = document.createElement("span");
    title.textContent = task.title;
    button.append(label, title);
    button.onclick = () => options.select(id);
    shell.append(button);
    const port = (side, caption) => {
      const control = document.createElement("button");
      control.type = "button";
      control.className = "flow-port " + side;
      control.title = control.ariaLabel = `${id} ${caption}`;
      shell.append(control);
      return control;
    };
    const inlet = options.move && port("inlet", "输入端口");
    const outlet = options.move && port("outlet", "输出端口");
    cards.set(id, {shell, outlet});
    board.append(shell);
    if (!options.move) continue;
    inlet.dataset.inlet = id;
    inlet.onclick = () => link(id);
    outlet.setAttribute("aria-pressed", "false");
    outlet.onclick = event => {
      if (event.detail === 0) setSource(source === id ? null : id);
    };
    outlet.addEventListener("pointerdown", event => {
      if (event.button !== 0) return;
      const previous = source;
      const start = point(event, board, zoom);
      let moved = false;
      setSource(id);
      pointerDrag(outlet, event, next => {
        const end = point(next, board, zoom);
        if (!moved && Math.hypot(end.x - start.x, end.y - start.y) < 4) return;
        moved = true;
        if (!guide) {
          guide = svg("path", {class: "flow-guide"});
          edgeLayer.append(guide);
        }
        guide.setAttribute("d", curve(anchor(id, true), end));
      }, next => {
        guide?.remove();
        guide = null;
        if (!moved) {
          if (previous === id) setSource(null);
          return;
        }
        const destination = document.elementFromPoint(next.clientX, next.clientY)?.closest("[data-inlet]");
        if (destination && board.contains(destination)) link(destination.dataset.inlet);
        else setSource(null);
      }, () => {
        guide?.remove();
        guide = null;
        setSource(null);
      });
    });
    shell.classList.add("movable");
    button.addEventListener("pointerdown", event => {
      let moved = false;
      const original = {...positions.get(id)};
      const start = point(event, board, zoom);
      pointerDrag(button, event, next => {
        const at = point(next, board, zoom);
        const dx = at.x - start.x;
        const dy = at.y - start.y;
        if (!moved && Math.hypot(dx, dy) < 4) return;
        moved = true;
        shell.classList.add("dragging");
        positions.set(id, {x: Math.round(Math.max(12, Math.min(LIMIT, original.x + dx))),
          y: Math.round(Math.max(12, Math.min(LIMIT, original.y + dy)))});
        update();
      }, () => {
        shell.classList.remove("dragging");
        if (moved) {
          button.onclick = null;
          options.move(id, positions.get(id));
        }
      }, () => {
        shell.classList.remove("dragging");
        positions.set(id, original);
        update();
      });
    });
  }
  for (const task of graph.tasks) {
    for (const from of task.dependencies) {
      const path = svg("path", {class: "flow-edge", "marker-end": `url(#${markerId})`});
      lines.append(path);
      edges.push({from, to: task.task_id, path});
    }
  }
  const scroll = [target.scrollLeft, target.scrollTop];
  target.replaceChildren(board);
  update();
  [target.scrollLeft, target.scrollTop] = scroll;
}
