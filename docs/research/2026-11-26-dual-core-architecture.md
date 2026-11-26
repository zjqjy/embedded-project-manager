# 调研：双核架构重设计（S23）——现状审计 + 已核实的参考

> 2026-11-26，S23-dual-core-architecture R0 与讨论阶段完成。
> 数据均为当日实测；外部项目的星数和更新时间为当日 GitHub 查询结果。
> 未核实到的条目在文末单列，方案不依赖它们。

## 一、EM-SKILL 现状

### 开发历史

71 个提交，2026-02 起步。每次回来都先做一轮瘦身：

| 阶段 | 时间 | 内容 |
|------|------|------|
| v0.x | 2026-02 ~ 04 | 单文件起步 → 拆命令 → 归档 → 串口 MCP |
| v3.0 | 2026-06 | S11：拆出通用核，嵌入式变插件 |
| v3.2 | 2026-10-01 | S17：「11 类收敛到 6 类、活文件 2 个」 |
| S18 | 2026-10-10 | new 改先追问再落盘 |
| S19 ~ S22 | 2026-10-26 ~ 30 | 知识库三命令 → 自动蒸馏 → 环境自检 |

提交集中在 4 月（25 个）和 10 月（25 个），8、9 月为空。

### 规模

| 目录 | 文件数 | 行数 |
|------|--------|------|
| plugins（embedded + learning） | 84 | 6688 |
| tools | 20 | 2381 |
| commands | 25 | 1802 |
| workflows | 5 | 653 |
| docs | 4 | 582 |
| templates | 13 | 513 |

- `commands/migrate.md` 单文件 322 行
- `docs/LIFECYCLE.md` 仍列着 v4 已废弃的 `project-spec.md`、`decisions.md`、`memory-log.md`、`sessions/`
- `plugins/INDEX.md` 写的是按 `project.json.type` 启用，与 SKILL.md 的「按需加载、不看 type」不一致

### 项目状态

- `state.md` 32 行，更新时间停在 2026-10-30；11 月的 2 次提交没有回写
- `features/README.md` 只有 S21、S22 两行，S1 到 S20 的记录留在旧目录和 git log
- `journal.md` 30 行，只有 10-30 一天的 4 条
- 仓库根下 `.em/` 与 `.emv2/`（112 个 md 文件）并存
- **走一遍 `/em new` 要读的说明**：SKILL.md 123 + rec.md 67 + new.md 84 + new-clarify.md 77 + discussion-flow.md 189 = **540 行**

## 二、vault 现状

- 486 个文件、252 MB；md 253 篇只有 0.95 MB；视频音频 220 MB（30 个）；图片 112 张 30 MB
- `.git` 仅 34.8 MB，视频被 `.gitignore` 排除；未用 LFS；远端是 GitHub
- md 按顶层目录：`08_快捕` 86、`20_自媒体` 85、`30_方法论` 34、`10_嵌入式` 5
- vault 自带 133 行的「宪法」和 15 个脚本，与 EM-SKILL 的 `tools/vault` 是两套互不知晓的系统
- `daily_archive.ps1` 里的 vault 路径指向已弃用的位置，脚本实际不会跑
- 每月新增 md：9 月 65、10 月 59、11 月 111

### 快捕卡的量化

87 张，其中 77 张自动蒸馏、8 张对话快捕。

| 指标 | 结果 |
|------|------|
| 状态分布 | 快捕 85，待确认 0，生效中 1 |
| 被翻阅过 | 自动蒸馏的卡全部 `surfaced_count: 0` |
| 标题长度 | 中位数 47 字，p90 61 字，最长 91 字；66 张超过 40 字 |
| 套话（值得注意的是、总的来说、综上、赋能等） | 几乎为 0 |
| 破折号「——」 | 37 张 |
| 固定小节（现象、根因、解法、注意） | 每种 10 张左右 |
| 卡正文 | 中位数 672 字，p90 1094，最大 6077 |
| 卡内小节 | 中位数 129 字，p90 511，最大 1705 |
| 11 月新增 | 75 张（S21 于 10-30 上线） |

### 现有检索的行为

`search.py query`，三次真实查询：

| 查询 | 返回 | 输出大小 |
|------|------|----------|
| 内网穿透 | 5 条 | 1440 字符 |
| 笔记本合盖远程黑屏 | 5 条 | 1315 字符 |
| sub2api 额度 | 5 条 | 1620 字符 |

每条是路径、标题、分数、一行片段。片段不可靠（有一次为 0 字符），路径占了大部分篇幅。`commands/ask.md` 第 23 行写明「snippet 不够时 Read 原文件」，所以 AI 几乎总会去读整张卡。

## 三、本机环境

| 项 | 值 |
|----|----|
| Python | 3.14.2（另有 3.11） |
| uv | 0.11.2 |
| SQLite | 3.50.4 |
| codex / claude | codex-cli 0.151.0 / Claude Code 2.1.325 |
| EM-SKILL 已装在 | `.dsh/skills`、`.claude/skills`、`.zcode/skills`；Codex 的技能目录里没有 |
| 全局已装的相关包 | jieba 0.42.1、markdown-it-py 4.2.0、mcp 1.27.0、numpy 2.4.2、onnxruntime 1.30.0、pymupdf 1.28.2、pypdf 6.19.0、PyYAML 6.0.3、RapidFuzz 3.14.6、scipy 1.17.0、torch 2.11.0 |

### 实测：数据库自带全文检索对中文的盲区

SQLite FTS5（trigram 分词）：

| 查询 | 结果 |
|------|------|
| 内网穿透（4 字） | 命中 |
| frp | 命中 |
| 虚拟显示器（5 字） | 命中 |
| 合盖（2 字） | **无结果** |
| 断供（2 字） | **无结果** |

结论：不能直接用于中文，需要配分词（本机已有 jieba）。

### 实测：设备连接

- 台式机 → 阿里云服务器：直连
- 台式机 → 笔记本：四次 ping 全部经中继（`bj-embedai`），约 100 ms，直连未建立
- 用户自己的卡里记着「台式机和笔记本之间传大文件卡死」

## 四、已核实的参考项目

| 项目 | 规模 | 与本方案的关系 |
|------|------|----------------|
| [basic-memory](https://github.com/basicmachines-co/basic-memory) | 4713 ★，当日有提交 | 形态最接近：一份 Python 程序，命令行 + MCP，Markdown 存储加本地 SQLite 索引。**AGPL-3.0**。README 确认它也是「先接 MCP，再装薄插件」。候选底座，需在选型闸门评估 |
| [skills](https://github.com/vercel-labs/skills)（`npx skills add`） | 40963 ★ | 一条命令把技能装到多个平台；官方称支持 Claude Code、Codex 等 78 个 agent。MIT。**是否支持 DSH、ZCode 未核实** |
| [spec-kit](https://github.com/github/spec-kit) | 151437 ★ | GitHub 官方的规格驱动开发工具，与 EM 的 new 三档同类。没有「恢复项目」和嵌入式插件 |
| [lieflat-less-ai-tone](https://github.com/larashero3-dotcom/lieflat-less-ai-tone) | 8797 ★ | 中文 AI 味检测，约 520 万字对照语料、100 多项指标，带检测脚本。**CC BY-NC 4.0（非商业）**。决定只借指标和阈值，不调用其脚本 |
| [claude-mem](https://github.com/thedotmack/claude-mem) | 119819 ★ | 10 月已调研（当时 4.6 万 ★）。现在描述为支持 Claude Code、Codex、Gemini、Copilot 等多家 |
| [cognee](https://github.com/topoteretes/cognee) 33622 ★、[mem0](https://github.com/mem0ai/mem0) 69487 ★、[graphiti](https://github.com/getzep/graphiti) 33100 ★、[letta](https://github.com/letta-ai/letta) 25550 ★ | — | 成熟，但存储是数据库和向量库，不是可直接读的 Markdown。借鉴机制，不照搬存储 |
| [silverbullet](https://github.com/silverbulletmd/silverbullet) | 6639 ★ | Markdown 知识库，规则用程序写。可借鉴「规则程序化」的做法 |
| [syncthing](https://github.com/syncthing/syncthing) | 90848 ★ | P2P 文件同步，附件同步的可选项 |
| [zhlint](https://github.com/zhlint-project/zhlint) | 1014 ★ | 中文文本 lint 工具，文体检査的候选 |

## 五、已核实的论文

| 论文 | 出处 | 对本方案的启发 |
|------|------|----------------|
| Agentic Context Engineering（ACE） | [arXiv:2510.04618](https://arxiv.org/abs/2510.04618)，ICLR 2026 | 指出「简洁偏差」和「上下文坍缩」：反复改写会磨掉细节。改成逐条增量更新。对应：重复的内容合并进已有卡，不新建 |
| Dynamic Cheatsheet | [arXiv:2504.07952](https://arxiv.org/abs/2504.07952) | 模型自己维护一份备忘单，只留可迁移的简短片段。对应：少而精、自我整理 |
| Agent Workflow Memory | [arXiv:2409.07429](https://arxiv.org/abs/2409.07429) | 从历史轨迹归纳可复用的流程，网页任务成功率相对提升 24.6% 和 51.1%。对应：经验沉淀成「做法」 |
| Memento | [arXiv:2508.16153](https://arxiv.org/abs/2508.16153) | 成功和失败的案例都存并打分。对应：记录卡被用到后的有效与可疑 |
| MIRIX / MIRIX-2.0 | [arXiv:2507.07957](https://arxiv.org/abs/2507.07957)、[arXiv:2611.12068](https://arxiv.org/abs/2611.12068) | 六类记忆；2.0 的检索在固定预算内运行，「问题要看的东西不随历史增长」。对应：按知识性质分类、固定返回数量 |
| Voyager | [arXiv:2305.16291](https://arxiv.org/abs/2305.16291) | 验证通过的程序才进技能库，可复用可组合。对应：做法卡晋升为技能 |
| Generative Agents | [arXiv:2304.03442](https://arxiv.org/abs/2304.03442) | 记忆流加定期反思，检索综合近期、重要、相关。对应：主题总览卡 |
| 自进化智能体综述 | [arXiv:2507.21046](https://arxiv.org/abs/2507.21046)，TMLR 2026 | 按「进化什么、何时、怎么」整理领域。背景参考 |
| LongMemEval | [arXiv:2410.10813](https://arxiv.org/abs/2410.10813)，ICLR 2025 | 历史一长，现成记忆系统准确率下降约 30%。有效的改进：按粒度拆细、补关键词、按时间缩小范围。对应：检索单元是小节 |
| RAPTOR | [arXiv:2401.18059](https://arxiv.org/abs/2401.18059) | 逐层归纳成摘要树，先命中上层再下钻。对应：主题总览卡 |
| HippoRAG 2 | [arXiv:2502.14802](https://arxiv.org/abs/2502.14802)，ICML 2025 | 向量检索外加关联结构，关联任务比最好的嵌入模型高 7%。对应：重排时沿双链加分 |

其他：

- [Evergreen notes](https://notes.andymatuschak.org/Evergreen_notes)（Andy Matuschak）：值得长期维护的笔记应原子化、面向概念、密集链接，用关联式分类而非层级分类。支持「目录不动，分类靠属性」
- EM-SKILL 已有的 `plugins/learning/STYLE.md` 和 `HUMANIZE.md`：七类 AI 痕迹模式，目前只管讲解类文档，本次扩展到知识卡

## 六、AI 味：外部实测结论与本库数据的对照

| lieflat-less-ai-tone 的结论 | 本库 87 张卡 |
|----------------------------|--------------|
| 强信号：「不是 A 而是 B」对举、同义换词、结构切得太碎太整齐、句长太均匀 | 骨架雷同（固定四段）、每张卡四到五个小节 |
| 禁用词表基本无效（赋能、闭环、抓手与人类写作无差别；首先、其次、总之已失效） | 套话几乎为零，印证了这一点 |
| 破折号因模型而异，有的模型比人用得少 | 37 张含破折号，需按来源模型判断 |
| 改写要防止过头：把句子硬拆得忽长忽短比不改更糟 | 作为文体检查的设计约束 |

该项目的局限（其自述）：语义层是单模型判断，抽样复核误判 15~30%；比喻贴切度只能人审。

## 七、前沿扫描：主流方法对照（2026-11-26 追加）

用户要求：对照前沿论文和项目，检查方案是否合理、有没有落后。

### 最接近的现成项目

| 项目 | 规模 | 说明 |
|------|------|------|
| [OpenViking](https://github.com/volcengine/OpenViking)（火山引擎） | 42841 ★，2026-01 创建，当日有更新 | 「自我进化的上下文数据库：统一 Agent 记忆、知识 RAG 和技能」。**定位与 S23 几乎重合**，且已带 DSH 插件。底座首选候选 |
| [WeKnora](https://github.com/Tencent/WeKnora)（腾讯） | 38271 ★ | 知识平台，「原始文档变成可查询的知识库和自我维护的 Wiki」，带 DSH 插件。偏文档问答，存储不是 Markdown |
| [agent-memory](https://github.com/tigerless-labs/agent-memory) | 4291 ★，2026-09 创建 | Markdown 为唯一事实、本地排序检索、Claude Code 和 Codex 共用一个库、无需 API 密钥。形态与本项目接近 |
| [xerj](https://github.com/xerj-org/xerj) | 21567 星，2026-06 创建 | 单个可执行文件，关键词加向量的混合检索，自带 MCP。检索引擎候选，中文分词效果待测 |
| [Trail-Code](https://github.com/trailhq/Trail-Code)、[aoci-code](https://github.com/aoci-spec/aoci-code) | 11498 ★、3057 ★ | 给编码智能体共享「代码地图和过去的决策」。对应的是项目记录那一半 |

### 最近十天的论文与主流做法

| 主流做法 | 出处 | 本方案 |
|----------|------|--------|
| 更新进入持久状态前先检验 | [DoppelVet](https://arxiv.org/abs/2611.29306) | 有（用户点头）；没有回放对比式的自动检验 |
| 两层知识表示，经验层保留适用条件 | [OpenKAGE](https://arxiv.org/abs/2611.24302) | 有（做法卡、技能）；**原缺「适用条件」，已补** |
| 技能当外部补丁，按效果收不收 | [EvoMem](https://arxiv.org/abs/2611.25889) | 有（用过有效才晋升） |
| 两个时间尺度：平时积累，空闲时归纳 | EvoNav（2611.22321）、OpenKAGE | **原缺，已补「主题总览卡」** |
| 记忆保持简单，让智能体自己写检索程序 | [VideoJSON](https://arxiv.org/abs/2611.28167) | 部分有；检索漏斗固定，未留自定义查询的口子 |
| 诊断失败后同时修订工具、技能、记忆组织 | Space-X（2611.24004） | 未做（用户选择暂不改系统自己的规则） |

结论：方向没有落后。另有一项记下不做：回放对比式自动检验，等三道门跑稳后再评估。

### EM 插件相关

DSH 插件机制（读自本机安装的官方文档）：

- 一个插件是一个包目录，经插件管理器安装；MCP 接入只需纯配置的包，内置客户端支持 stdio 和 HTTP
- 扩展点包括斜杠命令、侧栏面板、工具、系统提示段落、会话事件钩子
- DSH 自带定时任务，可替代 S21 用系统钩子加后台脚本实现的后台蒸馏

社区同类（embedded）：

| 项目 | 规模 | 说明 |
|------|------|------|
| [embedded-debugger-mcp](https://github.com/Adancurusul/embedded-debugger-mcp) | 222 ★，Rust | 调试烧录，支持 probe-rs 和 OpenOCD |
| [serial-mcp-server](https://github.com/Adancurusul/serial-mcp-server) | 97 ★，Rust | 串口，带可定时宏自动化 |
| [Serial-Agent](https://github.com/Rance-OwO/Serial-Agent) | 52 ★ | 编译到烧录到读串口的闭环 |
| [dsh-keil-mcp](https://github.com/ZMC1011/dsh-keil-mcp) | 18 ★ | 专为 DSH 做的 Keil 闭环 |

判断：没有能直接替换的成熟轮子，现有 embedded 工具覆盖面更广。保持自维护，借鉴「做成 MCP 服务」和调试闭环流程。learning 插件未查到对应项目。

## 八、未核实

- Karpathy 的「LLM wiki」设想原文：两次抓取失败。方案不依赖
- GitHub 对单文件大小和 LFS 免费额度的具体数字：文档页被截断。按已知值口头提及（100 MB 拒收、50 MB 警告、LFS 每月 1 GB），落规则前需复核
- `skills` 是否支持 DSH、ZCode
- basic-memory 的默认嵌入模型是否适合中文
- 中文 AI 味检测除 lieflat 之外是否还有可直接调用的开源工具
- beads（git 原生的 agent 问题跟踪器）：GitHub 搜索未找到主仓库
- OpenViking、WeKnora、agent-memory 的存储格式、许可、中文检索效果、是否支持 Markdown 目录作为存储
- learning 插件的同类现成方案
- `dsh-plugin` 标签下是否还有项目管理类的插件
