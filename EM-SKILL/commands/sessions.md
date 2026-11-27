# 命令: /em sessions (会话历史浏览)

## 功能
按需浏览历史会话。与 rec 解耦：rec 不加载会话历史，需要时用这个。

## 触发
```
/em sessions             # 列最近 10 个会话标题（不展开内容）
/em sessions <id>        # 展开指定会话
/em sessions latest      # 展开最近一个
/em sessions search <kw> # 关键字搜索
```

## 文件布局
- v4：会话以条目形式追加在 `<STATE_DIR>/journal.md`（`## [日期 时间] 会话: …`），列表/搜索直接扫 journal 条目
- v3 旧项目：`sessions/sess-*.md` 每会话一文件，归档滚到 `history/<YYYY>/<MM>/sessions/`
- 更旧（无 sessions/）：从 memory-log.md「会话历史」段按 `### sess-...` 切分虚拟条目。只读不写，不破坏旧文件

## 执行流程
- 列表：扫 journal 条目（或 sessions/*.md）→ 输出「ID / 日期 / 主题摘要」表，标注当前会话
- 带 ID / latest：读对应条目或文件全文展示
- search：grep 会话内容，输出命中行 + 上下文

## 相关文件
- `templates/journal.md` / `templates/session.md` / `commands/arch.md` / `docs/LIFECYCLE.md`
