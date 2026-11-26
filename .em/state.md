# state.md — 项目当前状态（rec 默认只读这个）

## Meta
- **项目**: embedded-project-manager（EM-SKILL 元仓库）
- **类型**: general
- **当前步骤**: S23-C 🚧（知识库核心：检索与使用信号，待开工）
- **更新时间**: 2026-11-26
- **会话**: sess-20261126-001

## 下一步动作
1. 开工 S23-C 检索与使用信号。先定关键词检索用哪种实现（三个方案实测差距很小）
2. 依据：`features/S23-dual-core-architecture/plan.md`、`s23-b-report.md`

## 最近 3 条关键决策
- [2026-11-26] S23-B：新卡片统一落在一个目录，分类靠前言属性；提议存进 `.kb/inbox/`，收下才成为卡片；每次写入和状态变化各提交一次
- [2026-11-26] 关键词检索三个方案实测差距很小（现有 18/23、二元组加全文索引 19/22、分词 20/23），实现在 S23-C 定；语义检索作为可选项默认关闭
- [2026-11-26] 入库三道门：AI 按复用性筛 → 用户批量点头 → 用过且有效才生效；项目里的决策、踩坑、验证记录留在项目里

## 阻塞项 / 待办
- [ ] S21、S22 待用户验收（S21 将被 S23-B/C 替代，S22 由 S23-F 接管，建议随 S23-G 归档）
- [ ] github 推送时好时坏，提交后注意补推
- [ ] 模板骨架规则对教程类卡片可能偏严，待用户定

## 详细资料指针
| 内容 | 文件 |
|------|------|
| 步骤全表 | `features/README.md` |
| 决策/会话时间线 | `journal.md` |
| S23 方案与拆分 | `features/S23-dual-core-architecture/plan.md` |
| S23-A 选型报告 | `features/S23-dual-core-architecture/s23-a-report.md` |
| S23-B 实现与验收 | `features/S23-dual-core-architecture/s23-b-report.md` |
| 知识库核心程序 | `kb/`（测试：在 `kb/` 下运行 `python -m pytest`） |
| 调研依据 | `docs/research/2026-11-26-dual-core-architecture.md` |
| S23-A 评测集 | 脚本 `test-runs/s23-a/`；评测集在仓库外 `~/.em/eval/s23-a/` |

<!-- state.md 由 init/new/result/arch 命令自动维护；用户也可直接编辑 -->
