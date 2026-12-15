# Taskflow Studio — 前端升级说明

## 启动
在项目根目录运行:
    python -m p6 serve --port 3000 --open

打开 http://127.0.0.1:3000 ，默认进入流程设计工作台；原有新建任务、任务看板、规格确认、执行台、日志、质量和审计页面保留。

## 新增能力
- 标准八节点软件工程模板，节点拖动、增删、自动排布、缩放。
- 检查节点 ID、依赖有效性、环路、角色、产物与优先级，并计算拓扑执行波次。
- JSON 文件导入导出和浏览器本地草稿保存。
- 通过原 P5Adapter 载入当前任务图及已有执行尝试，后端模式下只编辑副本。
- 模型服务商 / Base URL / 模型名称配置；支持导出不含真实密钥的 .env 示例。
- 本地试运行历史与 P6 实际运行历史分开显示；支持读取真实后端运行详情。
- 本地试运行不等于运行 Agent：不访问模型、不执行代码、不伪造测试结果。
- 本版不新增或修改后端启动/控制接口，真实模型执行入口仍需要 P1/P4/P6 共同联调。
- API Key 必须在后端环境变量或 .env 中自行配置，不要保存在浏览器或提交到仓库。

## 合并到现有分支
改动文件严格限定于：
  frontend/index.html
  frontend/css/studio.css
  frontend/js/studio.js
  frontend/tests/studio.test.js
  docs/frontend-studio.md

## 自测
    node --test frontend/tests/*.test.js
原有 16 项及新增 4 项测试全部通过。
