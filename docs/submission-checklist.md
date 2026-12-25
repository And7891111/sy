# 课程送检清单

> 依据 `python -m p6 readiness` 的 7 项门禁逐项核对，标准：`university-software-engineering-capstone`。报告以实跑输出为准。

## 1. 门禁对照

| # | 检查项 | 状态 | 证据 / 说明 |
| --- | --- | --- | --- |
| 1 | 送检文档齐全 | 通过 | `README.md`、`docs/current-architecture.md`、`docs/quality-standard.md`、`docs/p6-demo-script.md`、`docs/test-report.md`、`docs/team-roles.md`、`docs/submission-checklist.md` |
| 2 | README 章节完整 | 通过 | 含 `readiness.py` 要求的全部 10 个章节 |
| 3 | README 无旧版过期口径 | 通过 | 已移除「真实业务 API 联调待完成」等旧骨架表述 |
| 4 | 工作区无真实密钥文件 | 通过 | 本地 `.env` 备份至工作区外，仓库与工作区不留密钥；需要真实模型时按 `.env.example` 临时配置或用环境变量 |
| 5 | 环境变量模板安全 | 通过 | `.env.example` 仅含占位值 `your-api-key-here` |
| 6 | 自动化与浏览器验证证据 | 通过 | `docs/evidence/verification.json`：`status=passed`，`python_tests / node_tests / p6_verify / browser_e2e` 四项 `ok=true` |
| 7 | 浏览器端到端证据 | 通过 | `docs/evidence/browser-e2e.json`：`ok=true`，页面加载、案例输入、流程图渲染、本地校验四项通过 |

## 2. 答辩前复现命令

```powershell
# 启动工作台（默认 http://127.0.0.1:3000）
python -m p6 serve --port 3000 --open

# 自检与送检门禁
python -m p6 verify
python -m p6 readiness

# 自动化测试
python -m pytest -p no:cacheprovider -p no:warnings
node --test tests/*.test.js frontend/tests/*.test.js

# P1–P4 主线演示
python -m orchestrator.p4_assignment3_demo
python -m orchestrator.assignment3_demo
python -m orchestrator.demo

# 发布包（排除 .env、数据库、artifacts）
python -m p6 package
```

## 3. 固定演示主线

按 `docs/p6-demo-script.md` 与 `docs/p6-acceptance-cases.md` 执行：启动与健康检查 → 讨论生成规格（或项目输入载入案例）→ 规格确认与可选真实模型评审 → 流程画布并锁版 → 创建试运行并推进（含人工门禁填写确认人/意见/证据引用）→ 生成并启动可运行交付物 → 历史任务与证据回查。

证据命名模板见 `docs/p6-evidence-templates.md`：`screenshots/P6-TC-<编号>-<场景>.png`、`evidence/P6-TC-<编号>-<类型>.json/.md`。

## 4. 提交前注意

- 不要将 `.env`、`.env.local`、`data/*.sqlite3`、`artifacts/`、`release/` 提交到仓库；`scripts/package_release.py` 已自动排除。
- `npm test` 无参数会扫描 `artifacts/runs/` 下历史生成工作区中的测试文件；验收项目代码请用 `node --test tests/*.test.js frontend/tests/*.test.js`。
- 离线确定性验证与真实模型调用分开陈述；未知用量保留为未知，不按 0 计。详见 `docs/test-report.md` 与 `docs/quality-standard.md` 的已知边界。
