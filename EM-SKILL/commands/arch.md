# 命令: /em arch (归档)

## 功能
归档已完成步骤与过期记录：步骤目录整目录移入 history 由 `emstate.py archive` 程序执行；journal 过长截头、problem-log 过期 closed 条目剪切由 AI 按本页规则做。

## 触发
```
/em arch             # 检查并归档所有到期项
/em arch S<N>        # 归档指定主步骤
```

## 执行流程
1. **【步骤归档（S23）】** 主步骤 result 通过后运行
   ```
   python "<SKILL_DIR>/tools/emstate.py" archive S<N>
   python "<SKILL_DIR>/tools/emstate.py" sync-index
   ```
   程序把 `features/S<N>-<slug>/` 整目录移到 `history/features/`、更新索引、status.json 标 archived。AI 不手动 mv。
2. **【problem-log 过期条目】** 扫描 `### [日期] …` 条目，`状态: ✅ closed` 且关闭 >30 天的整段（标题到下一个 `---`）剪切到 `<STATE_DIR>/history/<年>/<月>/problem-log-closed.md`（追加式），原文件只留 open。单次 >20 条先列清单请用户确认
3. **【journal 截头】** journal.md >500 行 → 头部条目截出到 `history/journal-<date>.md`，尾部保留
4. **【logs】** 超份数 → 引导 `/em logs-clean`
5. **【主步骤归档收尾】** tag + CHANGELOG，见下

## 主步骤归档：tag + CHANGELOG（S10-D）
仅主步骤归档时执行；子步骤归档、手动带参数归档、非 git 仓库都跳过。

1. tag 名：默认 `v0.<主步骤号>.0`（init 时用户可选 `em-s<n>-final` 策略，未选则默认）
2. 生成 CHANGELOG：
   ```bash
   python EM-SKILL/tools/git-changelog/changelog_gen.py --repo . --output ./CHANGELOG.md \
       --from <上一tag> --to HEAD --version <TAG_NAME>
   ```
3. 打 annotated tag：`git tag -a <TAG_NAME> -m "EM-SKILL 主步骤 <n> 归档完成"`
4. 提议 commit（message `[S<n>] chore: update CHANGELOG for <TAG_NAME>`），用户确认后执行

⚠️ **绝不自动 push**：归档完成后必须提示用户手动 `git push origin <branch>` + `git push origin <TAG_NAME>`。推送涉及远端权限，时机由用户决定。

## 设计原则
- 归档单位 = 整个 feature 目录（程序 mv，不再逐文件清理）；规则总表见 `docs/LIFECYCLE.md`
- state.md >50 行不归档：由 `emstate.py doctor` 自动压缩（挪进 journal），压不下去才 rec 拒绝

## 相关文件
- `tools/emstate.py`（archive / sync-index）/ `docs/LIFECYCLE.md` / `commands/logs-clean.md` / `tools/git-changelog/`
