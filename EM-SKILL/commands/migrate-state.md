# 命令: /em migrate-state (一键生成 state.md)

## 功能
从旧版 `memory-log.md` + `project-spec.md` 提取关键信息，生成 ≤50 行的 `state.md`。

## 触发
```
/em migrate-state
```

## 何时用
- 第一次升级到瘦身版 rec（一次性）；或 state.md 与实际偏离严重时重新生成
- 注意：它和 state.md 超线的自动压缩**不是一回事**——migrate-state 是从旧版 memory-log.md/project-spec.md 重新生成 state.md；现在的 state.md 超线由 `emstate.py doctor` 自动压缩（挪进 journal.md，只挪不删），不需要来这里

## 执行流程
1. **【检测】** 须存在 `memory-log.md` 或 `project-spec.md`，否则提示先 `/em init`
2. **【提取】** 项目名 ← project-spec 标题；类型 ← project.json.type（无则按芯片特征检测）；当前步骤 ← project-spec Meta；更新时间/会话/下一步 ← memory-log 最近会话；最近 3 条决策 ← 关键决策倒序；阻塞项 ← problem-log open 的 P0/P1 标题
3. **【写入】** 生成 `state.md`（先写 `.tmp` 再 rename，不留半成品）；已存在时询问：覆盖 / 备份后覆盖（`.bak`）/ 取消
4. **【生成 project.json】** 不存在则按检测结果生成（用户可改）
5. **【报告】** 输出 state.md 全文让用户检查 + 提取统计

## 安全性
- ✅ 只读旧文件，原样保留不修改
- ✅ 旧版深度迁移（sessions/decisions 合并入 journal）走 `/em migrate`，不在这里做

## 相关文件
- `templates/state.md` / `commands/rec.md` / `commands/migrate.md`
