# 命令: /em sum (上下文摘要)

## 功能
生成结构化摘要（会话交接用）。

## 触发
```
/em sum
```

## 执行流程
1. `get_state_dir()` → `<STATE_DIR>`（无 → 提示 `/em init`）
2. 读 `state.md` + `journal.md` 尾部（旧版项目回退读 memory-log / project-spec）
3. 生成结构化摘要

## 输出格式
```
## 会话摘要 [YYYY-MM-DD HH:MM]
### 当前目标     - 芯片/项目：…  - 问题：…  - 进度：…
### 已验证配置   - <列表>
### 待解决事项   1. …
### 下一步计划   - <state.md 第 1 条 next-action>
```
