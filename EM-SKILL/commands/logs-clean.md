# 命令: /em logs-clean (日志滚动清理)

> S17-A 新增。背景：logs/ 长期累积编译/串口日志，无清理机制。

## 功能
按「保留最新 N 份」滚动清理 `<STATE_DIR>/logs/`（可选 `cache/`）。

## 触发
```
/em logs-clean              # 预览 + 确认后清理（默认保留 10 份）
/em logs-clean -n 5         # 保留 5 份
/em logs-clean --dry-run    # 只预览不删除
/em logs-clean --all        # 连同 cache/ 一起清（loader 会自动重建）
```

## 规则
- `logs/*.log` 按 mtime 排序保留最新 N 份，其余删除；子目录不递归只提示
- 保护约束：不删 logs/ 目录本身；只匹配 `*.log` / `*.txt`，拿不准的列出来问；被 HVR / problem-log 引用的日志（grep 到文件名）默认保留并标注「被引用」；删除前列完整清单等用户确认

## 执行流程
1. `logs/` 不存在 → 提示「无日志可清理」退出
2. 扫描 `logs/*.log`（mtime 倒序）→ 引用检查 → 输出预览（保留 / 删除 / 被引用回保三组 + 释放估计）→ 用户确认后删除并报实际释放统计
3. journal 记一行；不写 problem-log（例行维护）

| 边界场景 | 行为 |
|----------|------|
| 日志总数 ≤ N | 提示「无需清理」退出 |
| 用户全拒绝 | 不做任何删除 |
| 非 EM 项目 | 报错退出 |

## 相关文件
- `docs/LIFECYCLE.md` — 生命周期总表 / `commands/arch.md`
