# state.md — 项目当前状态（rec 默认只读这个）

## Meta
- **项目**: embedded-project-manager（EM-SKILL 元仓库）
- **类型**: general
- **当前步骤**: S23 🔄 验证中（代码完成，已对真实环境安装并迁移；等用户用一阵子验收）
- **更新时间**: 2026-11-27
- **会话**: sess-20261126-001

## 下一步动作
1. 用户验收：新开终端确认 `kb status` 能跑；Claude Code 和 ZCode 里 `/em rec`、`/em new` 走一遍
2. ZCode 的 MCP 配置查不到格式，要用户手动把 `kb-mcp` 注册成工具
3. vault 的 13 个本地提交等用户同步（Obsidian Git 或手动推）

## 最近 3 条关键决策
- [2026-11-27] 旧的冷卡归档规则去掉：检索不再回写「被搜到次数」之后它会把 87 张快捕卡满 30 天整批收走，和「旧快捕卡留作候选」相反。转正只走 kb（有效满 3 次，人执行 promote）
- [2026-11-27] 补领域只认白名单（嵌入式、自媒体、项目、运维）；「快捕」「方法论」是来源或体裁，不是领域，留空比填错强
- [2026-11-27] EM 的记账规则交给 `EM-SKILL/tools/emstate.py`（步骤号、建步骤、推进、归档、体检、全局登记）；命令文档从 1661 行减到 569 行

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
