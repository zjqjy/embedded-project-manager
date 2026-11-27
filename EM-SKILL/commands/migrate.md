# 命令: /em migrate (迁移 .emv2/ → .em/)

## 功能
把存量项目的 `.emv2/` 状态目录迁移到 `.em/`。非强制：旧项目按需执行，EM 启动只提示不自动执行。

## 触发
```
/em migrate [项目路径]     # 不带路径用当前目录
```

## 预检状态机
| 情况 | 行为 |
|------|------|
| `.emv2/` 不存在、`.em/` 不存在 | 提示「无需迁移」，建议 `/em init` |
| `.emv2/` 存在、`.em/` 不存在 | 直接迁移 |
| 两者都存在 | 问「是否强制覆盖？」`[y/N]` 默认否，拒绝则退出保留现状 |
| 只有 `.em/` | 提示「已是新格式」 |

## 迁移步骤
1. 递归复制 `.emv2/` → `.em/`（保留元数据），统计文件/目录数
2. 处理 `.emv2/` 最终形态：能建软链接（Windows 需管理员/开发者模式）→ 删目录建 `.emv2 → .em` 链接；建不了 → 保留为独立副本（回退模式）
3. 失败回滚：权限不足提示管理员重试；磁盘满（errno 28）删除已复制的 `.em/`，原目录不动
4. 输出迁移报告（复制统计 / 软链接模式 / 保留情况），提示 `/em rec` 验证；观察 1-2 个版本后再手动删 `.emv2/`

## v4 结构收敛迁移（S17-D）
> v3→v4 一次 breaking 变更：活文件收敛到 state.md + journal.md。目标结构见 `docs/LIFECYCLE.md §三`。

**执行条件（缺一不可）**：已是 v3；git 工作区干净（迁移前提议一次基线 commit）；用户对迁移映射预览逐项确认。

**迁移映射**：

| v3 | v4 | 动作 |
|----|----|------|
| `state.md` | `state.md` | 重写瘦身 ≤50 行（复用 migrate-state 逻辑）|
| `sessions/sess-*.md` | `journal.md` | 每会话压一条追加；原文件移 history |
| `decisions.md` / 旧 `memory-log.md` | `journal.md` | 各压条目追加；原文件移 history |
| `discussion/<date>-<slug>/` | `features/S<N>-<slug>/` | 改名搬入；brainstorm+milestones 合并为 plan.md；生成 README 状态卡 |
| `checkpoints/HVR-*.md` | `features/S<N>-<slug>/hvr.md` | 按步骤号归并（多份 → hvr-2.md）|
| `project-spec.md` | `features/README.md` | 步骤表转目录索引表；原文件移 history |
| `problem-log.md` | 原地 | closed 条目按 LIFECYCLE 先归档，只留 open |

**流程**：预检 → 映射预览逐项确认 → 先纯搬移（提议 commit）→ 再合并改写（提议 commit）→ 重写 state.md（提议 commit）→ 输出报告 + 提示 `/em rec`。

**错误处理**：目录无 S<N> 前缀 → 从 README/brainstorm 首行提取，提取不到问用户；同号多目录 → `-a/-b` 后缀；HVR 无对应 feature → `features/_orphan/` 收容；任一步 commit 被拒 → 停在该步不继续（保证回滚边界清晰）。

## 相关文件
- `docs/LIFECYCLE.md` — 生命周期总表（v4 目标结构）
- `commands/migrate-state.md` / `templates/em-migration.md`
