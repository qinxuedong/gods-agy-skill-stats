---
name: skill-stats
description: 分析 Antigravity 技能（Skills）的真实调用频次、四梯队排行与上下文健康度，排查从未调用过的僵尸技能，并安全归档散装技能以释放上下文预算。当用户询问“技能使用排行”、“哪些技能有用”、“僵尸技能排查”、“上下文超标”或“技能瘦身/归档”时使用。
---

# 技能统计与安全瘦身 (`skill-stats`)

本技能通过扫描本地会话日志（`~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl`），统计已安装技能的真实调用频率与上下文健康度，并提供可逆的散装技能归档方案。

## 执行流程

### 1. 运行分析脚本

优先定位当前 `skill-stats` 所属插件根目录下的 `scripts/analyzer.py`（通常是 `~/.gemini/config/plugins/gods-agy-skill-stats/scripts/analyzer.py` 或当前工作区 `./scripts/analyzer.py`），通过 `run_command` 执行：

```bash
python "<plugin_dir>/scripts/analyzer.py" --top 25
```

按用户需求可选参数：
- `--zombies`：聚焦零调用僵尸技能清单；
- `--workspace "<workspace_path>"`：一并扫描工作区 `<workspace>/.agents/skills/`；
- `--json`：输出完整结构化 JSON 供进一步筛选；
- 若用户希望打开可视化面板浏览或交互归档，可运行 `python "<plugin_dir>/scripts/launch_ui.py"` 启动无地址栏独立浮窗（默认 `http://127.0.0.1:8765/`），或使用 `--install-shortcut` 绑定全局快捷键 `Ctrl+Alt+G`。

### 2. 呈现分析报表

向用户清晰总结以下关键事实：
1. **常驻激活技能总数**与**上下文健康度评分**（健康阈值 `≤ 50` 个，超过 `60` 个存在截断风险）；
2. **四梯队分布**：Tier 1（核心常用 ≥5 次）、Tier 2（偶尔使用 1~4 次）、Tier 3（零调用僵尸技能）、Orphan（历史遗留失效技能）；
3. **Top 活跃榜单**与可归档的散装技能（`standalone`）规模。

### 3. 安全瘦身与归档（仅在用户要求时执行）

**严禁物理删除技能**，也不要直接手改 `~/.gemini/config/config.json`。按以下两步操作：

1. **先预览（Dry-Run）**：执行 `slimmer.py` 预览待迁移的零调用散装技能，例如：
   ```bash
   python "<plugin_dir>/scripts/slimmer.py" --agency
   ```
   或按前缀 / 指定技能筛选：`python "<plugin_dir>/scripts/slimmer.py" --prefix engineering-` 或 `--skills skill-a skill-b`。
2. **确认后再执行**：将预览清单告知用户并获得确认后，追加 `--execute` 执行安全归档（迁移至 `~/.gemini/config/plugins/archived-skills/skills/` 且默认 `"disabled": true`）。
3. **提供管理入口**：归档完成后，给出可点击链接 `[archived-skills](customization://archived-skills)`，告知用户可随时在 Customizations 页面开启、关闭或用 `--restore` 还原。
