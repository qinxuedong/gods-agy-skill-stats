# Gods AGY Skill Stats (`gods-agy-skill-stats`)

轻量级、纯本地、零外部依赖的 **Antigravity 技能调用频次分析与安全瘦身插件**。

## 为什么需要它？

当本地积累了大量 Antigravity 技能（如数百个散装或角色类技能）时，系统提示词会触发 **Context Budget** 截断保护——大量技能只剩名称而失去描述，导致语义自动触发失效。

`gods-agy-skill-stats` 基于本地会话审计日志（`transcript.jsonl`）统计真实调用频次，帮你识别长期零调用的“僵尸技能”，并将全局散装技能安全归档至默认停用的插件包中，做到**即拔即插、可随时还原、绝不物理删除**。

## 核心功能

- **真实调用频次排行**：扫描 `~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl`，统计调用次数、首次/最近使用时间、距今天数与关联会话数。
- **四梯队自动分级**：
  - **Tier 1（核心常用）**：调用 ≥ 5 次
  - **Tier 2（偶尔使用）**：调用 1 ~ 4 次
  - **Tier 3（僵尸技能）**：调用 0 次
  - **Orphan（失效遗留）**：历史调用过但当前目录已不存在
- **上下文健康度评估**：自动排除已 `disabled` 的插件技能，按 `≤ 50` 健康阈值输出 0~100 健康评分与截断预警。
- **安全瘦身归档（Dry-Run 优先）**：将 `~/.gemini/config/skills/` 中的零调用散装技能迁移至 `~/.gemini/config/plugins/archived-skills/`（自动生成 `"disabled": true` 的 `plugin.json`），支持随时一键还原。

## 安装为 Antigravity 插件

1. 克隆本仓库到本地：
   ```bash
   git clone https://github.com/qinxuedong/gods-agy-skill-stats.git
   ```
2. 将插件目录部署到 Antigravity 全局插件目录（Windows 实测目录联接 Junction 不会被加载，请直接复制目录）：
   ```powershell
   # Windows PowerShell 示例
   $dest = "$env:USERPROFILE\.gemini\config\plugins\gods-agy-skill-stats"
   New-Item -ItemType Directory -Path $dest -Force | Out-Null
   Copy-Item plugin.json, README.md, LICENSE, assets, scripts, skills -Destination $dest -Recurse -Force
   ```
   ```bash
   # macOS / Linux 示例
   mkdir -p ~/.gemini/config/plugins/gods-agy-skill-stats
   cp -r plugin.json README.md LICENSE assets scripts skills ~/.gemini/config/plugins/gods-agy-skill-stats/
   ```
3. 之后直接在 Antigravity 对话中提问，例如：
   - “分析我当前的 Antigravity 技能使用排行与上下文健康度”
   - “排查从未调用过的僵尸技能并生成瘦身建议”

## CLI 与本地 Web 面板快速上手

纯 Python 3 标准库实现，无需安装任何第三方依赖，**本地直接运行不消耗任何模型 Token**：

### 方式一：独立小窗 + 全局快捷键（推荐，Windows）

通过 [launch_ui.py](scripts/launch_ui.py) 可自动完成：**探测 `127.0.0.1:8765` 是否运行 → 未运行则用 `pythonw.exe` 无黑框后台拉起 → 以 Edge / Chrome `--app` 模式打开无地址栏独立小窗**。

1. **安装快捷方式与快捷键（仅需执行一次）**：
   ```powershell
   # 在插件目录或仓库下运行（默认在开始菜单创建快捷方式，并绑定全局快捷键 Ctrl+Alt+G）
   python "$env:USERPROFILE\.gemini\config\plugins\gods-agy-skill-stats\scripts\launch_ui.py" --install-shortcut
   ```
   可选参数：
   - `--hotkey "Ctrl+Alt+K"`：自定义全局快捷键；
   - `--desktop`：同时在桌面也放一份快捷方式；
   - `--port 9000`：自定义监听端口（默认 `8765`）。

2. **日常怎么用？**
   - 直接按 **`Ctrl + Alt + G`**，即可从任何窗口秒弹「Gods AGY Skill Stats」独立浮窗；
   - 或者按 `Win` 键搜索 `Gods AGY Skill Stats` 打开（也可右键「**固定到任务栏**」，以后点任务栏图标一键呼出）；
   - 快捷方式位置：`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Gods AGY Skill Stats.lnk`（删除或右键属性可随时改键）。

### 方式二：手动命令行启动

```bash
# 直接启动本地 Web 看板（默认 http://127.0.0.1:8765/ ，自动打开默认浏览器）
python scripts/ui.py

# 自定义端口且不自动打开浏览器
python scripts/ui.py --port 9000 --no-open

# 查看技能排行与健康度报表（CLI）
python scripts/analyzer.py --top 25

# 仅聚焦零调用僵尸技能
python scripts/analyzer.py --zombies

# 一并扫描当前工作区的 .agents/skills/ 并输出 JSON
python scripts/analyzer.py --workspace . --json

# 预览将全部 Agency 系列前缀的零调用散装技能归档（默认 dry-run，不改动文件）
python scripts/slimmer.py --agency

# 确认后正式执行归档
python scripts/slimmer.py --agency --execute

# 也可按自定义目录前缀预览或归档
python scripts/slimmer.py --prefix engineering- design-

# 如需还原指定技能回 ~/.gemini/config/skills/
python scripts/slimmer.py --restore some-skill --execute
```

## 运行测试

```bash
python -m unittest discover -s tests -v
```

## 开源协议

基于 [MIT License](LICENSE) 开源。
