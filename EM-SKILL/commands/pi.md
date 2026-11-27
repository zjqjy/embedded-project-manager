# 命令: /em pi (项目索引)

## 功能
显示当前项目状态。

## 触发
```
/em pi
```

## 执行流程
1. 读当前项目 `state.md` + `project.json`（输出当前步骤 / 下一步）
2. 全局登记查询（S23）：
   ```bash
   python "<SKILL_DIR>/tools/emstate.py" projects
   ```
   程序列出所有登记过的项目和多久没动，转述与本项目相关的行
