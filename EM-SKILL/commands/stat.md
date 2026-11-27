# 命令: /em stat (项目状态)

## 功能
查看项目状态：默认极简（state.md，≤10 行输出），`-v` 详细全景。

## 触发
```
/em stat              # 默认：读 state.md + project.json
/em stat -v           # 详细：+ 步骤索引 + journal 尾部 + problem-log
/em stat steps        # 只显示步骤状态表（读 features/README.md）
/em stat next         # 只显示下一步动作
```

## 执行流程
1. `get_state_dir()` → `<STATE_DIR>`
2. 按模式加载对应文件（`-v` 逐个读 `features/S<N>-*/README.md` 状态卡 + journal 尾部 + problem-log open 项；旧版项目回退读 memory-log / project-spec，提示 `/em migrate`）
3. 输出对应格式

## 输出格式
```
# 默认
📍 <项目名> — S<N> <状态>
更新: YYYY-MM-DD   下一步:
1. <动作>   …   详情: /em stat -v

# -v：📍 <项目名> (<type>) + 步骤状态表 + 最近 journal 条目 + 最近决策 3-5 条 + 待解决 P0/P1 + 下一步
```

## 设计原则
- 渐进式查询：默认极简，用户主动 `-v` 才详细
- 步骤状态以 `features/*/status.json` 为准；发现索引对不上 → 跑 `python "<SKILL_DIR>/tools/emstate.py" sync-index`（或 doctor）修正

## 相关文件
- `commands/rec.md` / `commands/sessions.md` / `tools/emstate.py`
