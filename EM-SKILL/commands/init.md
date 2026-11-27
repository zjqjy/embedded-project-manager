# 命令: /em init (项目初始化)

## 功能
从零开始新项目，生成 `<STATE_DIR>/`（`.em/`）最小结构；类型先选，能力按需加载。

## 触发
```
/em init <项目名称>                 # 自动检测类型，给推荐
/em init <项目名称> --type=general|embedded
```

## 执行流程
1. **【目录检测】** 已有 `.em/` → 提示「项目已初始化」+ 建议 `/em rec`；旧版 `.emv2/` 项目先 `/em migrate`
2. **【类型判定】** 带参数直接采用；否则扫描启发式信号给推荐，用户确认（输入 `继续` 或改选）：
   - embedded：`*.uvprojx`(Keil) / `*.ioc`(CubeMX) / `sdkconfig`+`main/CMakeLists.txt`(ESP-IDF) / `platformio.ini` / `*.ino`(Arduino) / `*.eww`(IAR) / `system_<stm32|gd32|ch32>f?xx.c`、`startup_*.s` / Makefile 含 `arm-none-eabi-`
   - 上述均无 → general
3. **【最小生成（S17-A，只建 2 文件）】** `state.md`（≤50 行，当前步骤 S0，下一步 `/em new <描述>`）+ `project.json`；`features/`、`history/`、`logs/` 空目录骨架。journal/problem-log/索引等首次写入时才创建
4. **【按类型分支】**
   - general → 输出完成报告
   - embedded → 加载 `plugins/embedded/commands/initem.md`（工具初始化）+ `workflows/chip-learning.md`（芯片选择 + chips.json 学习），写 `project.json.embedded = { chip, toolchain, interface }`，完成后回到这里出报告
5. **【全局登记（S23）】** 运行任一 `python "<SKILL_DIR>/tools/emstate.py" projects`（或任意子命令）即自动登记到 `~/.em/projects.json`，无需手动维护索引文件

## 输出格式
```
✅ <通用|嵌入式>项目初始化完成
项目: <名称>  路径: <绝对路径>  类型: <general|embedded>
状态目录: .em/  （最小生成: state.md + project.json + 空目录骨架）
[embedded 另有: 芯片/工具链 + 已加载插件 plugins/embedded/]
下一步: /em new <功能描述>
```

## 设计原则
- 类型先选、能力按需加载（披露式）：通用项目零嵌入式负担
- 最小生成：文件吝啬，防项目目录膨胀；状态目录解析统一 `.em/`（旧版回退见 `/em migrate`）

## 相关文件
- `commands/rec.md` / `commands/migrate.md` / `docs/LIFECYCLE.md`
- `plugins/embedded/PLUGIN.md` / `plugins/embedded/commands/initem.md` / `plugins/embedded/workflows/chip-learning.md`
