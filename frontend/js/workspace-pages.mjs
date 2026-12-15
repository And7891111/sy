export const pageTitles = {
  idea: "项目入口",
  discussion: "Agent 讨论",
  requirements: "需求基线",
  design: "技术设计",
  plan: "任务编排",
  execution: "执行与复盘",
  delivery: "源码与交付",
  models: "模型与 API",
};

export function resumeStage(status) {
  if (status === "AWAITING_APPROVAL") return "requirements";
  if (status === "DESIGN_REVIEW" || status === "APPROVED") return "design";
  return "discussion";
}
