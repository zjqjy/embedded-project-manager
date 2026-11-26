# state.md — 项目当前状态（rec 默认只读这个）

## Meta
- **项目**: embedded-project-manager（EM-SKILL 元仓库）
- **类型**: general
- **当前步骤**: S23-B 🚧（知识库核心：存储与入库，待开工）
- **更新时间**: 2026-11-26
- **会话**: sess-20261126-001

## 下一步动作
1. 开工 S23-B 存储与入库。开工前先读 agent-memory 的存储和检索源码，确认要借的部分
2. 依据：`features/S23-dual-core-architecture/plan.md`、`s23-a-report.md`

## 最近 3 条关键决策
- [2026-11-26] 知识库以 agent-memory（MIT）为参考实现；三道门、批量确认、文体检查、EM 互通自己写
- [2026-11-26] 检索第一版只做分词加全文索引（实测 24 题 20/23）；语义检索作为可选项默认关闭
- [2026-11-26] 入库三道门：AI 按复用性筛 → 用户批量点头 → 用过且有效才生效；宪法旧转正规则废弃

## 阻塞项 / 待办
- [ ] S21、S22 待用户验收（S21 将被 S23-B/C 替代，S22 由 S23-F 接管，建议随 S23-G 归档）
- [ ] github 推送时好时坏，提交后注意补推

## 详细资料指针
| 内容 | 文件 |
|------|------|
| 步骤全表 | `features/README.md` |
| 决策/会话时间线 | `journal.md` |
| S23 方案与拆分 | `features/S23-dual-core-architecture/plan.md` |
| S23-A 选型报告 | `features/S23-dual-core-architecture/s23-a-report.md` |
| 调研依据 | `docs/research/2026-11-26-dual-core-architecture.md` |
| 评测集与实测脚本 | 脚本 `test-runs/s23-a/`；评测集在仓库外 `~/.em/eval/s23-a/` |

<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->
