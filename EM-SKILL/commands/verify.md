# 命令: /em verify (步骤验证)

> 通用核负责流程控制、HVR 生成、commit 提议；嵌入式项目自动加载 `plugins/embedded/workflows/verify-embedded.md` 注入编译/烧录/串口子流程。

## 功能
生成人工验证请求 (HVR)，状态推进到验证中，提议 commit。

## 触发
```
/em verify s<编号>    # 如 /em verify s7（用 /em new 分配的 S 编号）
```

## 执行流程
1. **【状态目录】** `get_state_dir()` → `<STATE_DIR>`；读 `project.json.type`
2. **【状态推进（S23）】** 运行
   ```
   python "<SKILL_DIR>/tools/emstate.py" advance S<N> --stage verifying
   ```
   status.json、README 状态卡由程序更新；AI 不手动改
3. **【生成 HVR】** 写 `<STATE_DIR>/features/S<N>-<slug>/hvr.md`（同步骤多份 → hvr-2.md）。模板按 type 选：general → `templates/hvr-template.md`；embedded → `plugins/embedded/templates/hvr-template-embedded.md`（含「嵌入式执行记录」段）。流程细则：`workflows/hvr-workflow.md`
4. **【嵌入式注入】** type == embedded → 加载 verify-embedded 执行三连，结果记入 HVR「嵌入式执行记录」段
5. **【输出验证清单】** 列出待用户确认的检查点
6. **【知识回写（S23-F）】** 验证通过（用户确认）时，对本次用到的每张卡执行
   ```bash
   kb valid <卡> --origin "project=<项目名>,step=S<N>"
   ```
   这是「用过且有效」信号的唯一来源：不做这一步，卡的有效次数不涨，永远不会转正；kb 不可用则列出漏掉的卡提醒下次补
7. **【提议 commit】** 见下

## commit 提议（S10-D）
HVR 完成后 AI **不直接 commit**，输出提议：建议 message（`[S<N>] feat|fix|docs: …`，subject ≤50 字符）+ 待提交文件清单，等用户确认。

| 用户输入 | 行为 |
|----------|------|
| `y` / `确认` | git add + commit |
| `n` | 跳过 |
| `edit: <msg>` | 用新 message 重提议 |
| `amend` | 加入上一次 commit |

## 执行约束
- ✅ 允许 `git status` / `git add` / `git commit`
- ❌ 禁止 `git push`、`--no-verify`、`--force`、改写历史的 `commit --amend`

## 跳过条件
工作区无变更；仅日志/构建产物；用户明确说暂不提交。

## 相关文件
- `workflows/hvr-workflow.md` — HVR 模板与流程图
- `plugins/embedded/workflows/verify-embedded.md` — 嵌入式子流程
- `commands/result.md` — 验证结果记录
