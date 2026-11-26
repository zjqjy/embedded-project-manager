# state.md — 项目当前状态（rec 默认只读这个）

## Meta
- **项目**: embedded-project-manager（EM-SKILL 元仓库）
- **类型**: general
- **当前步骤**: S23-D 🚧（知识库核心：命令行已就绪，待做 MCP 接口与做法晋升，未开工）
- **更新时间**: 2026-11-27
- **会话**: sess-20261126-001

## 下一步动作
1. 开工 S23-D：给检索和读卡加上 MCP 接口；做法卡晋升为技能的流程
2. 依据：`features/S23-dual-core-architecture/plan.md`、`s23-c-report.md`

## 最近 3 条关键决策
- [2026-11-27] S23-C：检索以小节为单位，命中词不少于三分之一才算答案；没到门槛的归为「相近」并标明不是答案。评测 19/24，没答案的问题不再被乱答
- [2026-11-27] 旧快捕卡按「候选」对待，目录不决定状态；生效中和候选一起参与排序
- [2026-11-26] S23-B：新卡片统一落在一个目录，分类靠前言属性；提议存进 `.kb/inbox/`，收下才成为卡片

## 阻塞项 / 待办
- [ ] S21、S22 待用户验收（S21 将被 S23-B/C 替代，S22 由 S23-F 接管，建议随 S23-G 归档）
- [ ] github 推送时好时坏，提交后注意补推
- [ ] 模板骨架规则对教程类卡片可能偏严，待用户定
- [ ] S23-C 的覆盖门槛和验收标准是 AI 自己定的、中途调过，待用户过目（见 s23-c-report.md 第八节）

## 详细资料指针
| 内容 | 文件 |
|------|------|
| 步骤全表 | `features/README.md` |
| 决策/会话时间线 | `journal.md` |
| S23 方案与拆分 | `features/S23-dual-core-architecture/plan.md` |
| S23-A 选型报告 | `features/S23-dual-core-architecture/s23-a-report.md` |
| S23-B 实现与验收 | `features/S23-dual-core-architecture/s23-b-report.md` |
| S23-C 实现与验收 | `features/S23-dual-core-architecture/s23-c-report.md` |
| 知识库核心程序 | `kb/`（测试：在 `kb/` 下运行 `python -m pytest`，约 4 分钟） |
| 调研依据 | `docs/research/2026-11-26-dual-core-architecture.md` |
| S23-A 评测集 | 脚本 `test-runs/s23-a/`；评测集在仓库外 `~/.em/eval/s23-a/` |

<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->
