# 命令: /em gi (全局索引)

## 功能
显示所有项目的全局状态。

## 触发
```
/em gi
```

## 执行流程
1. 全局项目登记查询（S23，取代旧 `~/.claude/embedded-projects-index.md`）：
   ```bash
   python "<SKILL_DIR>/tools/emstate.py" projects
   ```
2. 转述程序输出：所有登记过的项目（路径 / 名称 / idle 天数，按最近活跃排序）
3. 附全局统计：项目总数、最久没动的项目
