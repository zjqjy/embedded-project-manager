# state.md — 项目当前状态（rec 默认只读这个）

## Meta
- **项目**: embedded-project-manager（EM-SKILL 元仓库）
- **类型**: general
- **当前步骤**: S23-A 🚧（选型与基线，未开始）
- **更新时间**: 2026-11-26
- **会话**: sess-20261126-001

## 下一步动作
1. 开工 S23-A 选型与基线（闸门，八项：轮子对照表、底座选型、三项实测、skills 支持核实、基线与评测集、宪法清单、对照主流、EM 插件调研）
2. 依据：`features/S23-dual-core-architecture/plan.md`、`docs/research/2026-11-26-dual-core-architecture.md`

## 最近 3 条关键决策
- [2026-11-26] 知识库独立成一个程序（命令行 + MCP），EM 保留项目管理；知识库不依赖 EM
- [2026-11-26] 入库三道门：AI 按复用性筛 → 用户批量点头 → 用过且有效才生效
- [2026-11-26] 默认用现成轮子，自己写必须说明现成的为什么不行；A 是闸门

## 阻塞项 / 待办
- [ ] S21、S22 待用户验收（S21 将被 S23-B/C 替代，S22 由 S23-F 接管，建议随 S23-G 归档）
- [ ] github 推送时好时坏，提交后注意补推

## 详细资料指针
| 内容 | 文件 |
|------|------|
| 步骤全表 | `features/README.md` |
| 决策/会话时间线 | `journal.md` |
| S23 方案与拆分 | `features/S23-dual-core-architecture/plan.md` |
| S23 调研依据 | `docs/research/2026-11-26-dual-core-architecture.md` |

<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->
