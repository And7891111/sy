const test = require("node:test");
const assert = require("node:assert/strict");

class CanvasElement {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.style = {};
    this.dataset = {};
    this.handlers = {};
    this.classList = {add() {}, remove() {}, toggle() {}};
    this.offsetHeight = 72;
    this.clientWidth = 650;
    this.clientHeight = 258;
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute() {}
  addEventListener(key, callback) { this.handlers[key] = callback; }
  removeEventListener(key) { delete this.handlers[key]; }
  setPointerCapture() {}
  getBoundingClientRect() { return {left: 0, top: 0}; }
  contains() { return true; }
  remove() {}
  closest() { return this; }
  pointer(event, x, y) { this.handlers[event]?.({pointerId: 1, button: 0, clientX: x, clientY: y}); }
}

test("dragging cards moves them and dragging ports creates a directed link", async () => {
  const {renderCanvas, connectTasks} = await import("../js/workflow-canvas.mjs");
  let hit;
  const oldDocument = global.document;
  global.document = {
    createElement: tag => new CanvasElement(tag),
    createElementNS: (_namespace, tag) => new CanvasElement(tag),
    elementFromPoint: () => hit,
  };
  try {
    const graph = {tasks: [
      {task_id: "A", title: "Build", role: "developer", dependencies: []},
      {task_id: "B", title: "Review", role: "reviewer", dependencies: []},
    ]};
    const target = new CanvasElement("div");
    const moves = [];
    let linked;
    renderCanvas(target, graph, [["A", "B"]], {zoom: .8, select() {}, translate: value => value,
      move: (...args) => moves.push(args), link: (from, to) => { linked = connectTasks(graph, from, to); }});
    const [, first, second] = target.children[0].children;
    const [button,, outlet] = first.children;
    hit = second.children[1];
    button.pointer("pointerdown", 80, 75);
    button.pointer("pointermove", 144, 95);
    button.pointer("pointerup", 144, 95);
    assert.deepEqual(moves, [["A", {x: 104, y: 63}]]);
    outlet.pointer("pointerdown", 250, 94);
    outlet.pointer("pointermove", 40, 186);
    outlet.pointer("pointerup", 40, 186);
    assert.deepEqual(linked.tasks[1].dependencies, ["A"]);
    assert.deepEqual(graph.tasks[1].dependencies, []);
    assert.throws(() => connectTasks(linked, "A", "B"), /已经存在/);
  } finally {
    global.document = oldDocument;
  }
});
