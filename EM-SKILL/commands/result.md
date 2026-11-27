# 命令: /em result (提交结果)

## 功能
提交验证结果：程序推进步骤状态，AI 更新 HVR、写 journal、必要时建 problem 条目。

## 触发
```
/em result <步骤>-<结果>     # 如 /em result s1-通过 / s1-a-失败
```

## 执行流程

### 通过时
1. 解析结果 → 提取步骤编号
2. 🟢 **状态推进（S23）**：`python "<SKILL_DIR>/tools/emstate.py" advance S<N> --stage completed [--note "验证要点"]`
   - 无下一子步骤 → 主步骤完成 → 提示 `/em result s<N>-通过` 收尾后再 `/em arch S<N>`
3. 🟢 更新 HVR 验证结果段（「通过」+ 用户口述要点）
4. 追加 journal.md 条目（`## [日期 时间] 会话: <一句话>` + 产出/下一步 ≤3 行）
5. 如有闭环问题 → 更新 problem-log.md 闭环
6. 提示 `/em arch`（主步骤完成时触发 tag + CHANGELOG）

### 失败时
1. 解析失败信息 → 提取步骤编号
2. 🔴 **状态回退**：`python "<SKILL_DIR>/tools/emstate.py" advance S<N> --stage in_progress --note "返工"`
3. 📖 **先更新 HVR 文件**（验证结果段 → 失败 + 日志摘要 + 可观察现象），再进入讨论
4. 自动读最新日志（`<STATE_DIR>/logs/` 最新一份；嵌入式串口/编译，通用测试输出）
5. 创建 problem-log.md 条目（错误分析 + 引用 HVR）
6. 追加 journal.md 条目（失败现象 / 下一步排查方向）
7. 可选 `/em disc` 分析根因，结论记 journal

## 关键提醒
- ⚠️ 失败时必须先更新 HVR，再进入讨论模式
- ⚠️ 状态字段一律走 emstate.py，AI 不手改 status.json / README 状态卡 / 索引

## 相关文件
- `workflows/hvr-workflow.md` — HVR 模板
- `commands/verify.md` / `commands/arch.md` / `tools/emstate.py`
