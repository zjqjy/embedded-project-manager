# 命令: /em digest (手动蒸馏 + 快捕区自维护)

## 功能
S21 手动入口：跳过时间门控，立即清积压 + 跑一轮自维护。与自动管线共用同一套 distill.py。

## 触发
```
/em digest          # 手动触发
整理一下积压 / 蒸馏一下 / 跑一轮自维护   # 同义触发
看队列 / 积压了什么                      # 只看不蒸
```

## 看队列（不蒸馏）
```bash
python "<SKILL_DIR>/tools/vault/distill.py" --queue
```
AI 把 JSON 转述成人话：积压 N 条、每条的角色/摘要/入队时间、末次蒸馏时间；有 `.bak`（熔断转存）时提醒用户。

## 执行流程
1. **【跑管线】** `python "<SKILL_DIR>/tools/vault/distill.py" --run`
   一次做完：sweep 多源入队 → 取队列 → 书签±k 回读 → headless AI 蒸馏 → NEW/UPDATE/NONE → 落卡 → commit → 清队列 → 自维护
2. **【报告】** 转述 JSON：新卡 / 过程卡更新 / 查重跳过 / 归档（冷卡+待确认积压）/ 转正建议（读 `~/.em/promotion_suggestions.md`）
3. **【新卡质量】** 逐张列标题；用户不满意当场删卡/改卡
4. **【错误汇报】** error 时读 `~/.em/distill.log` 尾部 5 行给用户看

## 自动管线（同一机制，供参照）
| 环节 | 触发 | 行为 |
|------|------|------|
| 入队 | ZCode Stop / Claude Code SessionEnd hook | triage.py 提取书签 → `~/.em/pending_lines.jsonl`，零 token |
| 蒸馏 | SessionStart hook（后台） | 距上次 ≥ `distill_min_hours` 且有积压才跑 |
| 自维护 | 每天最多一次 | 待确认积压/冷卡归档 + 转正建议报告 |

- hook 注册由 `/em setup` 自动完成（`tools/setup.py`，改前备份，不覆盖既有 hook），不再手改配置
- 可配项（`~/.em/config.json`，均有默认）：`ai_cmd`（headless 蒸馏命令）、`distill_min_hours`=6、`archive_min_days`=30、`backlog_days`=30、`queue_cap`=80、`transcript_sources`（sweep 源列表）

零产出时：`✅ 本轮零产出（材料无可复用知识）——这是正常结果，宁少勿多`

## 相关文件
- `tools/vault/distill.py` / `triage.py` / `hook_session_start.py` / `capture.py` / `tools/setup.py`
