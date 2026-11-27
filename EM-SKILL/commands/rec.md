# 命令: /em rec (恢复项目)

## 功能
最小代价加载项目当前状态。只读 `state.md`（≤50 行）+ `project.json`，按需查详情。

## 触发
```
/em rec [项目名称|路径]
```

## 执行流程
1. **【状态目录】** `.em/` 不存在 → 提示 `/em init`；非 EM 项目报错（旧版 `.emv2/` 项目先 `/em migrate`）
2. **【体检（S23）】** 运行 `python "<SKILL_DIR>/tools/emstate.py" doctor --dry-run`：
   - 程序管的字段（status.json 缺失、索引缺行/状态不一致）→ 去掉 `--dry-run` 让程序修，转述修复清单
   - `state.md` 行数 >50 → 也去掉 `--dry-run`，doctor 会自动压缩：把旧决策/已完成待办/资料指针挪进 `journal.md`（只挪不删），然后转述「压到了多少行、下沉了什么」
   - 压缩之后仍然超线（剩下的 Meta/下一步动作/未完成待办本身就超）→ **硬闸门，拒绝继续**，输出：
     ```
     ❌ state.md 已 <N> 行，压缩后仍超 ≤50 行预算，剩下的都是不能动的内容，rec 拒绝加载
        请人工处理后重新 /em rec
     ```
3. **【最小加载】** 读 `state.md` + `project.json`；旧版项目（无 state.md）回退读 `memory-log.md` 前 ~30 行，并提示 `/em migrate-state`
4. **【知识检索（S23-F）】** 用 `kb search "<项目名> <当前步骤关键词>"` 检索相关卡；把命中的小节正文（含「候选」卡的未转正提示）并入恢复摘要给 AI；kb 不可用或库未初始化 → 静默跳过，不报错
5. **【嵌入式插件】** `project.json.type == "embedded"` → 提示 `plugins/embedded/PLUGIN.md`（仅文件名，不展开）
6. **【摘要】** 输出 5 行内恢复摘要；`journal.md` >500 行 → 提示 `/em arch` 截出
7. **【vault briefing（可选）】** 已配置 vault 时附带一行：
   ```bash
   python "<SKILL_DIR>/tools/vault/search.py" briefing
   ```
   「近 7 天入库 N 张（快捕 a / 待确认 b）」；未配置则静默跳过
8. **【交互】** 提示下一步可选动作；用户问详情再读详情文件

## 摘要格式
```
📂 项目恢复完成 — <项目名>
状态目录: <STATE_DIR>  (general | embedded)
当前步骤: S<N> — <状态>
下一步:   <state.md 第 1 条 next-action>
详情命令: /em stat -v   /em sessions   /em pi
```

## 设计原则
- rec 只回答「我现在该做什么」，详情按需查；不灌 memory-log/project-spec 全文，不解析会话历史
- 记账体检交给 emstate.py doctor：程序管的字段自动修并告知，人写内容不动

## 相关文件
- `templates/state.md` / `docs/LIFECYCLE.md` / `commands/stat.md` / `commands/migrate-state.md` / `commands/migrate.md`
