# 命令: /em help (帮助)

## 功能
显示帮助信息。

## 触发
```
/em help [命令]
```

## 无参数时：命令列表
```
项目管理:
  init <name>        项目初始化（自动识别类型，最小生成 2 文件，自动全局登记）
  si <path>          存量接入（代码审计重建状态）
  rec [name]         恢复项目（只读 state.md；>50 行 doctor 自动压缩，压不下才拒绝）
  stat [-v/steps/next]  状态查看（默认极简）
  migrate            迁移 .emv2/ → .em/
  migrate-state      一键生成 state.md（瘦身）
  logs-clean [-n N]  日志滚动清理（默认保留 10 份）

开发流程（new 三档，追问先行/落盘最后）:
  new <描述> [--light/--std/--deep]
    R0 追问轮: 一次一问澄清 → 理解摘要经用户确认才出方案（轻1/中2/重每子系统1 下限，不设上限）
    轻档不落盘 / 中档 R3 统一落盘（默认）/ 重档 5 阶段 disc；理解未确认禁止写任何文档
  disc [id]          独立触发讨论（重档）
  verify s<N>        验证（emstate advance + HVR + 提议 commit）
  result <步>-<结果>  提交结果（emstate 推进状态 + journal）
  arch [S<N>]        归档（emstate archive；主步骤完成打 tag + CHANGELOG）
  pro <描述>         上报 EM-SKILL 问题到管家项目 problem-log

工具/索引:
  sum / pi / gi / sw <项目> / help [命令]
  状态记账一律走: python <SKILL_DIR>/tools/emstate.py next|create|advance|archive|sync-index|doctor|compact|projects

知识库（可选，无需 Obsidian）:
  vault init [路径] / vault connect <路径> / vault status / vault briefing
  note [标题]        对话知识入 08_快捕/
  ask <问题>         检索 vault（只读，不回写不提交）

插件命令（lazy-load）:
  initem / build / flash / serial   嵌入式
  learn new/verify/status/humanize  学习模式
```

## Git 权限（verify/arch 用）
✅ status / diff / log / add / commit / tag   ❌ push（禁止，用户手动推）

## 有参数时
显示指定命令的详细帮助：读 `commands/<命令>.md` 转述其「功能 / 触发 / 流程」三节即可。

## 工作流与插件
- 工作流：`workflows/new-clarify.md` / `new-light.md` / `new-standard.md` / `discussion-flow.md` / `hvr-workflow.md`
- 插件：`plugins/embedded/PLUGIN.md`（verify 子流程 / 芯片学习 / 嵌入式 HVR 模板）、`plugins/learning/PLUGIN.md`
