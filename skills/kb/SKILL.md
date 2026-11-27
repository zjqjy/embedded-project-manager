---
name: kb
description: 本机知识库（Markdown 知识卡）。检索先于记忆：答问题、恢复项目、动手之前先搜库。
---

# kb 知识库（薄说明）

只讲什么时候调哪个命令；规则（状态流转、四项检查、转正条件）都在程序里，不用背。

| 时候 | 命令 |
|------|------|
| 恢复项目、回答问题、动手前查先例 | `kb search "问题"`；搜不到时换说法再搜（--variants 加同义词、英文术语、报错原文） |
| search 给的小节不够用 | `kb read <卡> --section <小节>`；确需全文加 --full |
| 用户主动说「记一下」 | `kb note --in 草稿.json`（UTF-8 JSON：title body kind domain tags origin） |
| 对话里出现可复用结论而用户没提 | `kb propose --in 草稿.json`，之后请用户 `kb review` 批量点头 |
| 批量确认提议 | `kb review` 看；`kb review --accept <序号>` 收、`--reject <序号>` 丢 |
| 验证通过、确认某条知识这次确实有用 | `kb valid <卡> --origin "project=<项目名>,step=S<N>"` |

EM 项目里调用 note / propose / valid 一律带 `origin=project=<名>,step=S<N>`（出处回链）。
装了 MCP（kb-mcp）的平台同样能力以工具提供：search / read / note / propose / review。
