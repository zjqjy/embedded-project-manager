# 命令: /em pro (问题上报 - EM-SKILL 插件问题记录)

## 功能
在任意项目使用 EM-SKILL 遇到问题（命令报错/输出异常/缺失功能/文档不清），把**问题详情 + 源项目现场快照**追加到「管家项目」的 problem-log.md，集中处理。
⚠️ 不是通用项目记录器——只用于 EM-SKILL 自身的问题；通用状态用 `/em stat` / `/em rec`。

## 触发
```
/em pro <问题描述>    # 不带描述进入问答模式（最多 5 问）
```

## 执行流程
1. **【定位管家项目】** 优先级：环境变量 `$EM_PROJECT_MANAGER_HOME` → 配置文件 `~/.em-skill/manager-home` → 都没有则**直接问路径**。校验：目录已存在 + 已初始化 EM 项目（`.em/` 或 `.emv2/project.json`）；不允许新建目录，不合格让用户先 `/em init`。确认后写入 `~/.em-skill/manager-home`
2. **【收集问题信息】** 必需：一句话摘要；问答补齐：类别（命令报错/输出异常/缺失功能/文档不清/性能问题/其他）、触发命令、复现步骤、期望/实际行为（可空）。用户参数已写全可跳过部分问答
3. **【自动捕获源项目现场（只读不写）】** 当前 cwd、`<SRC_STATE_DIR>`（`.em/` 优先）、project.json 的 name/type、state.md 的当前步骤/会话、EM-SKILL 版本（CHANGELOG.md 首行 + `git log -1 --format=%h`）、state.md 前 30 行、problem-log 前 30 行（如有）、`git status --short`（截 50 行）+ `git log --oneline -5`
4. **【追加写入管家】** 目标 `<MANAGER_HOME>/.em/project.json` 同级的 `problem-log.md`，段头「## 跨项目问题记录 (EM-SKILL)」首次写入时初始化；每条记录字段：时间/摘要/类别/触发命令/源项目/EM-SKILL 版本/描述/复现/期望/实际/现场快照。追加到文件末尾（先读末尾匹配 `---` 防重复段头），失败回退 shell 追加；不覆盖已有内容，每次是新条目不去重
5. **【反馈】** 一行确认：时间 / 问题 / 管家文件路径 / 后续处理入口

## 边界与降级
| 场景 | 行为 |
|------|------|
| 源项目无 `.em/` | 仍记录，标注「无 state.md」 |
| 源项目无 git | git 段标 N/A |
| 版本不可读 | 标 unknown |
| 管家项目未 init | 报错，提示先 `/em init` |
| 写入失败 | 报错并提示手动检查 |

⚠️ 只读源项目，不修改任何文件；管家路径修改：改 `~/.em-skill/manager-home` 或设环境变量。

## 相关文件
- `templates/problem-log.md` — 字段约定 / `commands/pi.md` — 管家侧浏览入口
