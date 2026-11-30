# S24-A 双侧现状盘点（2026-11-30）

> 验证标准：每条事实带出处（文件/代码路径）。本文件是评估报告第①章的素材底稿。
> 侧一作者=本会话（dsh-studio 即本会话所开发，引仓内路径）；侧二以 embedded-project-manager 仓库文件为锚。

## 侧一：dsh-studio（媒体画布，v0.3.11，registry latest 实锚 2026-11-30）

### 运行形态
- DSH 原生插件：bundle=dsh.bundle.patch（host index.js）+ client（React Flow v13，dist/client.js）；发布私有源 npm.embedai.top（scripts/release.mjs 门禁）
- 数据落 `<项目>/.studio/{episode.json, canvas.json}`，rev 乐观锁（`plugin/dsh-studio/lib/episode.js` store.write/readCanvas/saveCanvas）

### 卡种（节点类型，现 10 种）
ai / shot / asset / artifact（text/transcript/image/video/audio/html/file）/ sticky / text / link / group / deliverable / unknown
（组件导出 `client/src/nodes.jsx`；画布⇄文档往返 flowToCanvas/deriveFlow/mergeCanvas 在 `client/src/canvas.jsx` + `client/src/graph.js`）

### AI 协作链（核心可复用资产）
- 组包：assembleAiNode → collectAiMaterials（每路 wire+本路要求+批注摘要 mergeWireNote）→ buildAiNodePrompt（图卡/总要求/技能/输入块/资产包三段/回写定位/既有产物最近 5）（`client/src/bridge.js`）
- 发送：sendViaBridge（绑定失效回退当前会话，sessionTarget）；B1 push-reply：会话空闲双保险后最终回复自动落文本产物卡（`index.js` /studio/api/push-reply，0.3.8 起）
- AI 回写工具自动连线发起元素 + 谱系 derivedFrom（studio_write_artifact，`index.js` toolDefinitions）

### 批注体系
- 四件套 删/换/评/亮（`client/src/annotate.jsx`）；镜头卡划选 composer；产物批注走阶段视图（`client/src/stage-view.jsx`）；未决批注随挂回/输入复用进 prompt（mergeWireNote）

### host 能力
- 工具 6 个：studio_get_canvas / get_episode / write_card / write_artifact / layout_node / import_script（`index.js`）
- 端点（`/studio/api/*`，`index.js`）：canvas GET/PUT、episode/bootstrap/import-script、file（围栏读）、upload/import-asset、annotations、conversations/session、script-blocks、canvas-graph（50 节点预算+focus 邻域+便签全文字段）、push-reply、latest-version、diff/rollback/promote/organize-artifact、open-path/pick-*
- 同步：client 2s 轮询 fetchCanvas + mergeCanvas（本地优先并集）+ 删除墓碑防 host 旧态复活；拖拽中只改本地、松手 commitCanvas（`client/src/canvas.jsx`）

### 阶段机制（媒体语义，核心化时要下沉）
- STAGES 十段 + 阶段资产包（`lib/stage_packs.js`，B2 瘦身后每轮三段）

### 单项目假设（核心化的坎，见缺口清单）
- cwd 单项目锚定（一期=一个目录）；卡种硬编码无注册接缝；媒体语义贯穿核心层

## 侧二：EM/kb（embedded-project-manager 仓库）

### .em 账本形态（v4 六类）
- `state.md`（≤50 行唯一活状态）/ `project.json` / `journal.md`（append-only）/ `problem-log.md`（只留 open）/ `features/` + `history/` + `logs/`（EM-SKILL/SKILL.md「状态目录布局」）
- 步骤单元：`features/S<N>-<slug>/{README 状态卡, plan.md, hvr.md, status.json}`；索引=`features/README.md`（现存 S21/S22/S23 验证中 + S24 本步骤）

### 工作流形态（会话命令驱动）
- 22 个通用命令：/em rec / stat / new（三档：R0 一次一问→R1 方案对比→R2 拆分→R3 唯一落盘批次）/ verify（HVR）/ result / arch / sw / note / ask / vault / digest / setup …（EM-SKILL/SKILL.md）
- 「先对话后落盘」硬闸门（workflows/new-clarify.md HARD-GATE）
- 记账程序化：`EM-SKILL/tools/emstate.py`（步骤号/建步骤/推进/归档/体检/全局登记）+ project_profile.py / setup.py（tools 目录实锚）

### kb 知识核（Python）
- 模块 13 个：card/checks/cli/config/frontmatter/gitutil/install/mcp_server/migrate/search/signals/store（`kb/src/kb/` 实锚）；测试 15 文件（168 用例，state.md 指针行）
- 命令：search(--variants 换说法) / read(--section) / note / propose / review(--accept/--reject) / valid(--origin 出处回链) / install / migrate（`skills/kb/SKILL.md`）；MCP kb-mcp 同能力（search/read/note/propose/review）
- 卡片语义：状态=卡片自述（生效中/候选），目录不定状态；转正=有效满 3 次人点头（S23 README 决策行）；领域白名单 嵌入式/自媒体/项目/运维（state.md 决策行）
- vault：Obsidian 目录树（08_快捕 等），87 张旧快捕待补领域（state.md 阻塞项）；vault git 由 gitutil.py 管

## 对照初稿（画布元素 ←→ 域数据；映射假设，S24-B 定稿）

| 域数据 | 画布元素候选 | 读写起点 | 出处 |
|--------|-------------|---------|------|
| `.em/features/S<N>` 步骤 | 步骤卡（状态徽章：计划/执行/验证中/完成） | 只读映射 | features/README.md |
| `state.md` 阻塞项 | 阻塞便签（黄） | 只读 | state.md |
| `state.md` 关键决策 / journal 条目 | 决策卡 | 只读 | state.md / journal.md |
| `.em/problem-log.md` open 项 | 问题卡 | 只读 | problem-log.md |
| vault 知识卡（生效中/候选） | 知识卡（绿系）+ 出处回链即现成谱系 | kb search/read 只读 | skills/kb/SKILL.md |
| 项目本身 | 项目卡/容器（点开=下钻该域） | — | 本次 R0 定义 |
| 媒体一期 | 一期卡（现 Studio 能力整体收进媒体适配器） | — | dsh-studio |
| DSH 会话 | AI 卡绑定机制**完全复用** | — | bridge.js sessionTarget |

## 缺口清单（核心化要补的坎 → S24-B 输入）
1. **卡种注册接缝不存在**：现卡种散硬编码于 nodes.jsx/graph.js/canvas.jsx 的 switch/分支——适配器架构第一步=抽「卡种注册表」
2. **host 单项目 cwd 假设**：端点按 cwd 取 store；核心画布跨域聚合（.em+vault+媒体三源）需多源端点或按适配器前缀路由
3. **媒体概念在核心层**：episode/stages/script/rows 需下沉进媒体适配器（连同 stage_packs）
4. **.em 是 markdown+json 混合**（state.md 是 markdown）：映射成结构化卡需解析器——emstate.py 的步骤枚举可复用扩展
5. vault 无需新解析器：kb 的 store.py/frontmatter.py 已有卡解析，直接复用

## 盘点结论（给 B/C/D 的输入）
- **可复用资产充足**：画布运行时全套、工具回写+自动连线、批注体系、2s 并屏、谱系、push-reply、kb 卡解析与检索 API、emstate 记账——两侧都有程序化接口，「域=元素」的数据基础成立
- **三处硬坎**：卡种注册接缝（重构）、多源端点（host 扩展）、markdown→卡解析（复用 emstate 扩展）
- **D 章关键问号素材**：EM 工作流里「人」的环节集中在 R0-R3 确认、verify 验收、阻塞处理三处——画布可视化对这三处的真实价值待论证
