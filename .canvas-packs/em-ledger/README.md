# EM 账本工作流包（画布声明包）

> S17-E 产物 · 2026-12-03 · 与 `dsh-deepboard`（画布核心）的 `.canvas-packs` 约定对齐
> 规范：`dsh-deepboard-dev/docs/PACK-MANIFEST.zh.md`（manifest v2 四件套 + brand/theme）

## 这是什么

把 **EM 项目账本**挂到画布上的工作流包声明。绑上它，画布就变成 EM 项目工作台：

- 侧栏品牌 = **EM / 项目账本工作台**（不再是媒体的「Studio / 自媒体工作台」）
- 工具条出现 **+ EM 项目卡** / **+ EM 步骤卡**（只读账本投影；不出现媒体的「导入逐字稿」等入口）
- AI 卡发起处理时，prompt 最顶自动注入 **【工作流剧本】**，让 AI 按 `/em` 技能规程走
- 无阶段流水线（EM 的主线是账本自己的 `S<N>` 步骤，侧栏不显示假阶段）

## 装在哪（两级，推荐全局）

画布扫包分两级，同一份 `pack.json` 放哪决定「哪个项目能用」：

| 级别 | 路径 | 可见范围 | 适合 |
|------|------|---------|------|
| **全局级（推荐）** | `~/.dsh/canvas-packs/em-ledger/pack.json` | **任意项目**都能绑 | EM 管多个项目——装一次，所有项目可用 |
| 项目级 | `<某项目>/.canvas-packs/em-ledger/pack.json` | 只有打开那个目录才看得见 | 只给某个项目特殊定制 |

Windows 上全局路径是 `C:\Users\<你>\.dsh\canvas-packs\em-ledger\pack.json`。

**安装 = 把本目录的 `pack.json` 复制到上面任一位置**（目录名 `em-ledger` 即包 id 后缀，
改成 `global:em-ledger` / `project:em-ledger`）。本仓库的这份是**上游源文件**，改动后同步一次即可。

## 怎么用

1. 打开画布工作台（`dsh-deepboard` / `dsh-deepboard-dev` 插件）
2. 打开**你要用 EM 管的那**个项目目录（不是 EM 仓库！EM 管的是别的项目）
3. 工具条【📦 工作流包】→ 找到「全局 → em-ledger」→ 点绑定
   - 或空画布时在空态页点这张包卡片
4. 绑定后：侧栏品牌变「EM / 项目账本工作台」，点【+ EM 项目卡】→ 选 EM 项目目录（需含 `.em/state.md`）

## 文件

```
.canvas-packs/em-ledger/pack.json     # 包声明（本目录）
```

只改这一个 JSON 即可调整包行为，无需改插件代码。

## 字段说明（本包实际用到的）

| 字段 | 作用 |
|------|------|
| `brand` | 侧栏品牌：`name` 大字 + `sub` 副标题 |
| `elements` | 工具条新建入口白名单：`em_project` / `em_step` 卡种 |
| `capabilities` | 能力 palette 里的能力组（挂到 AI 卡时显示），`skill` 指向使用该能力的技能 |
| `playbook.skill` | AI 剧本：引用现成 `/em` 技能——**不重造流程逻辑**（EM 的 HVR/verify/收账全在技能里） |
| `theme` | 包皮肤：把品牌强调色统一成 EM 绿（解绑自动回落） |

不声明 `stages` = 侧栏不显示阶段列表（EM 用账本步骤，不用阶段流水线）。

## 边界（明确不做）

- **只读投影**：画布只显示账本状态，**不在画布上走 EM 记账流程**（verify / HVR / state.md 更新仍在会话里用 `/em` 做）
- 不替代 EM 的命令行/skill，不复制账本数据（卡面活取，账本一改卡片跟着变）
- 不在画布上自动推进 `S<N>` 步骤

## 后续（L1 插件形态）

当前是 **L2 声明包**（纯 JSON，靠画布核心的通用投影组件显示 EM 卡）。
把 `em_project` / `em_step` 卡种组件本身搬进 EM 独立的 DSH 插件（L1，随包发代码）是下一步——
届时本仓库会多一个 `plugin/em-canvas/`（DSH 插件骨架），画布核心不再内置 EM 卡种。

## 与 S24 账本对齐

S24 定调「一切能力皆 DSH 插件」「EM/媒体=可拖入工作流能力包」——本包是该定调的第一个**跨仓库**落地件：
包的声明与知识住在 EM 仓库（账本的家），画布核心只提供装载机制。
账本：`.em/features/S24-canvas-core-eval/report.md`