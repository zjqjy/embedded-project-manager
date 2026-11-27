# 命令: /em new (新功能开发) — superpower 风格三档分流

## 功能
进入新功能开发流程。三档分流避免轻量需求被重流程拖累；步骤号分配、步骤目录创建、索引与 state.md 记账全部由 `tools/emstate.py` 程序执行，AI 不手动改状态文件。

## 触发
```
/em new <功能描述>            # AI 推荐档位，用户确认
/em new <功能描述> --light|--std|--deep   # 强制轻/中（默认）/重
```

## 三档总览

| 档位 | 适用 | 落盘 | 时长 | 工作流 |
|------|------|------|------|--------|
| 轻 light | <2h、单文件、bugfix、调参 | 0（对话内 quick-plan）| ~5 min | `workflows/new-light.md` |
| 中 standard（默认）| 跨模块特性 | `features/S<N>-<slug>/plan.md`（R3 统一落盘）| ~15 min | `workflows/new-standard.md` |
| 重 deep | 系统级、新外设、协议栈、状态机重构 | `features/S<N>-<slug>/`（阶段5 统一落盘）| ~45 min | `workflows/discussion-flow.md` |

> **三档共用前置**（`workflows/new-clarify.md`）：档位选定后、任何方案输出之前，AI 先一次一问澄清需求（下限：轻 ≥1 / 中 ≥2 / 重每子系统 ≥1；不设上限，意图清晰为退出条件）。理解摘要经用户确认后才进入档位工作流。**写文档永远是最后一步。**

## 档位推荐启发式（默认中档）
- 偏轻：描述 ≤30 字；修复/fix/调整/优化/重命名
- 偏中：实现/接入/集成/添加模块；多个并列名词
- 偏重：架构/系统/协议栈/状态机/重构/新硬件；嵌入式 + 新外设（强制走硬件对齐阶段）

## 执行流程
1. **【状态目录】** 无 `.em/` → 提示 `/em init`
2. **【步骤号分配】** 运行 `python "<SKILL_DIR>/tools/emstate.py" next`（最大号+1，废弃不复用）
3. **【档位选择】** 带参数直接采用；否则按启发式推荐，输出「推荐档位 + 理由 + 其他档位入口」，用户输入 `继续` 或 `轻/中/重` 改档
4. **【加载工作流】** 按档位读对应 workflow 文件（披露式加载，不一次灌入）
5. **【R0 追问轮（三档必经）】** 按 `workflows/new-clarify.md` 执行：一次一问；无真歧义时用确认题满足下限，但理解摘要仍须用户确认；确认前禁止输出方案草稿、禁止写任何文件
6. **【按工作流执行】** 中档 R1/R2 对话、R3 统一落盘；重档 5 阶段对话后统一保存
7. **【创建步骤目录（首个落盘点）】** 运行
   ```
   python "<SKILL_DIR>/tools/emstate.py" create --slug <slug> --goal "<一句话目标>" --grade <light|std|deep>
   ```
   程序自动建 `features/S<N>-<slug>/`（README 状态卡 + status.json）、索引加行、更新 state.md 当前步骤与下一步动作（= `/em verify S<N>`）。轻档不调用（不落盘）。

## 硬闸门（HARD-GATE）
- R0 理解摘要未经用户确认 → 禁止输出完整方案/计划草稿，禁止创建/写入任何文件
- 写文档永远是流程的最后一步（先对话确认，落盘集中在各档末尾统一批次）
- 流程未完成（如重档 5 阶段没走完）禁止 `/em verify` / `/em result`

## 设计原则
- **clarify-first（S18）**：追问在方案之前，一次一问、选择题优先、高影响优先；不设上限，意图清晰即退出（S18.1）
- **write-last（S18）**：写文档永远是最后一步
- **三档分流 + 嵌入式自动加档**：轻量需求不被拖累；硬件相关强制 deep
- **记账交给程序（S23）**：步骤号、目录、索引、state.md 由 emstate.py 强制执行，AI 只跑命令

## 相关文件
- `workflows/new-clarify.md`（R0，三档共用）/ `new-light.md` / `new-standard.md` / `discussion-flow.md`
- `tools/emstate.py`（next / create / advance / archive / sync-index / doctor / projects）
- `docs/LIFECYCLE.md` — 文件生命周期总表
