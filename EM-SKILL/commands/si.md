# 命令: /em si (存量接入)

## 功能
分析现有代码，重建项目状态（不跑流程、不写业务文档，只恢复「做到哪了」）。

## 触发
```
/em si [路径]     # 不带路径用当前目录
```

## 执行流程
1. **【代码审计】** 识别芯片型号（`system_xxx.c` / `startup_xxx.s`）、已初始化外设（gpio/usart/i2c/spi/timer）、驱动层、应用层主循环、调试接口（printf 重定向/LED）、git 最近提交
2. **【芯片学习】** 检测芯片（正则提取）→ 识别厂商（ST/GigaDevice/WCH）→ 检测外设关键词 → 写入 `~/.claude/chips.json`（不存在则创建；已存在则更新 lastUsed）
3. **【创建 `.em/`】** v3.1+ 统一 `.em/`，不再生成 `.emv2/`；旧 `.emv2/` 项目提示先 `/em migrate`（不要两套叠加）
4. **【生成状态】** 写 `state.md`（≤50 行：当前步骤推测 / 下一步）+ `project.json`（类型按审计结果）
5. **【全局登记（S23）】** 跑 `python "<SKILL_DIR>/tools/emstate.py" projects` 即自动登记
6. **【输出审计报告】**

## 报告格式
```
🔍 代码审计完成
📟 芯片: <型号>   ✅ 已完成: <步骤: 描述>   ⚠️ 部分完成: <…>
🔄 当前推测: 步骤 <S<N>> / 问题 <…> / 上次提交 <git log 一行>
```

## 相关文件
- `plugins/embedded/workflows/chip-learning.md` — 芯片学习机制
- `commands/init.md` / `commands/migrate.md`
