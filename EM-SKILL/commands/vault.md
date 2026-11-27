# 命令: /em vault (知识库初始化 / 连接 / 状态)

## 功能
把项目连接到知识库 vault（一次配置全局生效）；用户还没有知识库时，初始化一个再连接。

## 触发
```
/em vault init [路径] [--git]   # 新建/接管目录为知识库，并连接
/em vault connect <路径>        # 连接已有 vault
/em vault status                # 连接状态
/em vault briefing              # 近 7 天入库摘要
```

## init（无库用户的入口）
1. **【问路】** 用户没给路径时一次一问，两个选项：A 选一个目录（现有笔记目录或新建均可）；B 没有笔记体系 → 先走 Obsidian 安装指引再回到 A。Obsidian 非必需：任何本地 Markdown 目录都能当 vault，装 OB 只是多双链/图谱/移动端
2. **【初始化】** `python "<SKILL_DIR>/tools/vault/em_config.py" --init <路径> [--git]`（幂等）：
   - 生成 `AGENTS.md`（知识库宪法）——已存在则不覆盖；生成快捕区 `08_快捕/`
   - 探测检索目录（排除点目录 / `06_归档` / node_modules）→ 写 `vault_dirs`
   - 写 `~/.em/config.json`（`vault_path` + `vault_dirs`）；`--git` 时非仓库才 `git init`（在仓库内则跳过，不碰父仓库）
   - 是否要 git 问一句：新库建议要（落卡即 commit 可回溯）；已有笔记目录默认不要
3. **【报告】** 原样转述脚本输出，补一句下一步

## Obsidian 安装指引（B 路线）
1. 下载安装 <https://obsidian.md/download>（个人免费）
2. 首次启动选「Open folder as vault」（已有笔记目录直接选；没有先建空目录再选）
3. 回到对话 `/em vault init <目录>`；OB 里直接看到 `08_快捕/` 卡片，无需装插件
   > 已装过 OB 只没连过 → 直接 `/em vault connect <路径>`，不必 init

## connect / status / briefing
- connect：脚本自检（目录含 `AGENTS.md` 或 `30_方法论/`，不合格提示改用 init）→ `em_config.py --set <路径>` → 报告快捕区卡数与检索目录
- status：读 `~/.em/config.json` 校验路径存活；未配置提示 init/connect；附各 status 卡数
- briefing：`python "<SKILL_DIR>/tools/vault/search.py" briefing`——近 7 天入库 + 计数 + 最近 commit

## 设计原则
- 配置只存 `vault_path` + `vault_dirs`，多机各自 connect 本机路径，不写死在仓里
- 用户资产优先：只补缺失骨架，绝不覆盖已有 `AGENTS.md`，不删改用户笔记

## 相关文件
- `tools/vault/em_config.py` / `tools/vault/search.py` / `tools/vault/capture.py`
