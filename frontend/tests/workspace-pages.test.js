const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

test("前置阶段各自承载独立操作", async () => {
  const {pageTitles, resumeStage} = await import("../js/workspace-pages.mjs");
  const html = fs.readFileSync(path.join(__dirname, "../workbench.html"), "utf8");
  const stages = [...html.matchAll(/<section[^>]*data-stage="([^"]+)"/g)];
  assert.deepEqual(stages.map(stage => stage[1]), ["idea", "discussion", "requirements", "design", "plan"]);
  const controls = ["ideaForm", "discussionTranscript", "approveDiscussion", "confirmDesign", "draftGraph"];
  for (let index = 0; index < stages.length; index++) {
    const htmlForStage = html.slice(stages[index].index, stages[index + 1]?.index ?? html.indexOf('<section id="execution"'));
    assert.ok(pageTitles[stages[index][1]]);
    for (const control of controls) {
      assert.equal(htmlForStage.includes('id="' + control + '"'), control === controls[index]);
    }
  }
  assert.equal(resumeStage("CRITIQUING"), "discussion");
  assert.equal(resumeStage("AWAITING_APPROVAL"), "requirements");
  assert.equal(resumeStage("DESIGN_REVIEW"), "design");
  assert.equal(resumeStage("APPROVED"), "design");
});
