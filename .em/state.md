# state.md — 项目当前状态（rec 默认只读这个）

## Meta
- **项目**: embedded-project-manager（EM-SKILL 元仓库）
- **类型**: general
- **当前步骤**: S24 ✅ 完成（无限画布核心化可行性评估，报告验收通过，HVR 归档）；S21/S22/S23 均在验证中挂账
- **更新时间**: 2026-11-30
- **会话**: sess-20261126-001

## 下一步动作
1. 一期实施（EM 能力包试点，见 `features/S24-canvas-core-eval/report.md` 第⑤章）用户点头后 `/em new` 另开步骤
2. S21/S22/S23 的验证中项仍等用户验收；87 张快捕卡领域补齐待点头

## 最近 3 条关键决策
- [2026-11-27] EM 的记账规则交给 `EM-SKILL/tools/emstate.py`（步骤号、建步骤、推进、归档、体检、全局登记）；命令文档从 1661 行减到 569 行
- [2026-11-30] S24 评估最终定调（方案 A v3）：能力编排画布——EM/媒体=可拖入的工作流能力包（借 n8n 交互范式，执行核=AI 会话而非 DAG 引擎）；知识库=AI 查询/记录能力层横切；三期起能力包 palette
- [2026-11-30] S24 生态定调：三层能力包生态（官方/私有自用/社区贡献进正式版）+ 借力 DSH 插件市场/SKILL 格式/MCP 标准/模型层——不自建生态，做 DSH 生态一等公民

## 阻塞项 / 待办
- [ ] 87 张旧快捕卡的领域程序推不出（都在 `08_快捕/`），要让 AI 读内容补，待用户点头
- [ ] `EM-SKILL/tools/sync-to-install.cmd` 实际跑不起来：文件是 UTF-8，cmd 按 GBK 读，中文注释被当成命令；这次是手工跑它那条 robocopy 完成的同步
- [ ] `kb install` 的 pip 那一步从已安装的包里跑时，会把 site-packages 当成源码目录；这次用 `--pip skip` 绕过
- [ ] S23-A 报告说的「133 行宪法」在 vault 里没找到；`AGENTS.md` 只有 40 行却引用「宪法 §三」
- [ ] D 到 G 四步没有各自的报告（A、B、C 有）
- [ ] S21、S22 待用户验收（建议随 S23 归档）
- [ ] 备份分支 `backup/master-before-rewrite-20261126` 还在，待用户决定删不删
- [ ] 模板骨架规则对教程类卡片可能偏严，待用户定

## 详细资料指针
| 内容 | 文件 |
|------|------|
| 步骤全表 | `features/README.md` |
| 决策/会话时间线 | `journal.md` |
| S23 方案与拆分 | `features/S23-dual-core-architecture/plan.md` |
| S23-A/B/C 报告 | `features/S23-dual-core-architecture/s23-{a,b,c}-report.md` |
| 知识库核心程序 | `kb/`（测试：在 `kb/` 下运行 `python -m pytest`，168 个，约 4 分钟） |
| EM 记账程序 | `EM-SKILL/tools/emstate.py`（测试：仓库根 `python -m pytest EM-SKILL/tools/tests`，27 个） |
| 真跑前的核对脚本 | `test-runs/s23-f/`（安装 dry-run）、`test-runs/s23-g/`（迁移 dry-run、归档验证、vault 调查） |
| 调研依据 | `docs/research/2026-11-26-dual-core-architecture.md` |

<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->
