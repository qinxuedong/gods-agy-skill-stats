"""
Antigravity 技能使用率与上下文健康度分析引擎。
通过扫描本地会话审计日志（transcript.jsonl）与各技能目录，统计技能真实调用频次、
划分四梯队、评估上下文预算健康度，并识别零调用僵尸技能。
"""

import argparse
import glob
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone

# 建议的常驻激活技能上限（超出后易触发 Context Budget 截断）
HEALTHY_SKILL_LIMIT = 50
TRUNCATION_WARNING_LIMIT = 60
TIER1_MIN_COUNT = 5

# 匹配读取技能 SKILL.md 的正则（兼容正斜杠与反斜杠路径）
SKILL_PATH_RE = re.compile(r"skills[\\/]+([^\\/]+)[\\/]+SKILL\.md", re.IGNORECASE)
CREATED_AT_RE = re.compile(r'"created_at"\s*:\s*"([^"]+)"')
JSONC_COMMENT_RE = re.compile(r"//.*?$|/\*.*?\*/", re.MULTILINE | re.DOTALL)
JSONC_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")

# 常见的批量角色包前缀，用于僵尸技能分组展示
AGENCY_PREFIXES = (
    "academic-",
    "agency-",
    "design-",
    "engineering-",
    "gis-",
    "healthcare-",
    "marketing-",
    "paid-media-",
    "product-",
    "project-management-",
    "sales-",
    "security-",
    "specialized-",
    "support-",
    "testing-",
    "roblox-",
    "unity-",
    "unreal-",
    "xr-",
)


def _read_plugin_disabled(plugin_dir):
    """读取 plugin.json 中的 disabled 状态，兼容 JSONC 注释与尾随逗号。"""
    manifest_path = os.path.join(plugin_dir, "plugin.json")
    if not os.path.isfile(manifest_path):
        return False
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            raw = f.read()
        cleaned = JSONC_COMMENT_RE.sub("", raw)
        cleaned = JSONC_TRAILING_COMMA_RE.sub(r"\1", cleaned)
        data = json.loads(cleaned)
        return bool(data.get("disabled", False))
    except (OSError, ValueError, TypeError):
        return False


def _register_skill(skills, skill_file, category, enabled=True):
    """将发现的技能写入映射表，先到者保留或记录元数据。"""
    name = os.path.basename(os.path.dirname(skill_file))
    key = name.lower()
    if key in skills:
        return
    skills[key] = {
        "name": name,
        "category": category,
        "path": skill_file,
        "enabled": enabled,
    }


def discover_skills(home=None, workspace=None):
    """
    扫描 Antigravity 四类技能目录：
    1. 系统内置（builtin）
    2. 已安装插件（plugins）——区分是否 disabled
    3. 全局散装技能（standalone）
    4. 工作区私有技能（.agents/skills）
    """
    base_home = os.path.abspath(os.path.expanduser(home or "~"))
    skills = {}

    # 1. 系统内置技能
    builtin_glob = os.path.join(
        base_home, ".gemini", "antigravity", "builtin", "skills", "*", "SKILL.md"
    )
    for f in sorted(glob.glob(builtin_glob)):
        _register_skill(skills, f, "builtin", enabled=True)

    # 2. 插件内技能（排除已显式 disabled 的插件对常驻上下文的占用）
    plugins_root = os.path.join(base_home, ".gemini", "config", "plugins")
    if os.path.isdir(plugins_root):
        for plugin_name in sorted(os.listdir(plugins_root)):
            plugin_dir = os.path.join(plugins_root, plugin_name)
            if not os.path.isdir(plugin_dir):
                continue
            disabled = _read_plugin_disabled(plugin_dir)
            plugin_skills_glob = os.path.join(plugin_dir, "skills", "*", "SKILL.md")
            for f in sorted(glob.glob(plugin_skills_glob)):
                _register_skill(
                    skills,
                    f,
                    f"plugin:{plugin_name}",
                    enabled=not disabled,
                )

    # 3. 全局散装技能
    standalone_glob = os.path.join(
        base_home, ".gemini", "config", "skills", "*", "SKILL.md"
    )
    for f in sorted(glob.glob(standalone_glob)):
        _register_skill(skills, f, "standalone", enabled=True)

    # 4. 工作区私有技能（如有）
    if workspace:
        ws_abs = os.path.abspath(os.path.expanduser(workspace))
        ws_glob = os.path.join(ws_abs, ".agents", "skills", "*", "SKILL.md")
        for f in sorted(glob.glob(ws_glob)):
            _register_skill(skills, f, "workspace", enabled=True)

    return skills


def _parse_iso_dt(ts):
    """将 ISO 8601 时间字符串解析为 naive UTC datetime，失败返回 None。"""
    if not ts:
        return None
    try:
        normalized = ts.strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except ValueError:
        return None


def scan_transcripts(home=None):
    """扫描所有本地会话 transcript.jsonl，统计每个技能的调用频次与时间范围。"""
    base_home = os.path.abspath(os.path.expanduser(home or "~"))
    transcripts_glob = os.path.join(
        base_home,
        ".gemini",
        "antigravity",
        "brain",
        "*",
        ".system_generated",
        "logs",
        "transcript.jsonl",
    )
    transcripts = glob.glob(transcripts_glob)

    stats = defaultdict(
        lambda: {"count": 0, "first_used": None, "last_used": None, "convs": set()}
    )

    for tpath in transcripts:
        # 路径结构: .../brain/<conv_id>/.system_generated/logs/transcript.jsonl
        conv_id = os.path.basename(
            os.path.dirname(os.path.dirname(os.path.dirname(tpath)))
        )
        try:
            with open(tpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if "SKILL.md" not in line:
                        continue
                    matches = SKILL_PATH_RE.findall(line)
                    if not matches:
                        continue

                    ts_match = CREATED_AT_RE.search(line)
                    created_at = ts_match.group(1)[:19] if ts_match else None

                    for raw_name in matches:
                        name_clean = raw_name.lower().strip()
                        # 过滤模板占位符或正文片段误匹配（如 <slug>、{slug}、含空格或引号）
                        if not name_clean or any(
                            ch in "<>{}*`'\"" or ch.isspace() for ch in name_clean
                        ):
                            continue
                        st = stats[name_clean]
                        st["count"] += 1
                        st["convs"].add(conv_id)
                        if created_at:
                            if not st["first_used"] or created_at < st["first_used"]:
                                st["first_used"] = created_at
                            if not st["last_used"] or created_at > st["last_used"]:
                                st["last_used"] = created_at
        except OSError:
            continue

    return stats, len(transcripts)


def _days_since(ts, now_dt):
    """计算指定时间到参考时间的天数差，无法解析时返回 None。"""
    dt = _parse_iso_dt(ts)
    if dt is None:
        return None
    delta = now_dt - dt
    return max(0, delta.days)


def calculate_health(active_budget_count, used_enabled_count):
    """
    计算上下文健康度评分（0~100）与风险状态：
    - 预算控制分（70 分）：常驻技能 <= 50 得满分，超出后按比例衰减
    - 有效利用率分（30 分）：实际使用技能占常驻技能的比例
    """
    if active_budget_count <= HEALTHY_SKILL_LIMIT:
        budget_score = 70.0
    else:
        budget_score = 70.0 * (HEALTHY_SKILL_LIMIT / active_budget_count)

    utilization_rate = used_enabled_count / max(1, active_budget_count)
    utilization_score = 30.0 * utilization_rate
    score = round(min(100.0, max(0.0, budget_score + utilization_score)))

    if active_budget_count <= HEALTHY_SKILL_LIMIT:
        status = "healthy"
    elif active_budget_count <= TRUNCATION_WARNING_LIMIT:
        status = "warning"
    else:
        status = "truncated"

    return {
        "score": score,
        "status": status,
        "healthy_limit": HEALTHY_SKILL_LIMIT,
        "truncation_limit": TRUNCATION_WARNING_LIMIT,
        "utilization_rate_pct": round(utilization_rate * 100, 1),
    }


def analyze(home=None, workspace=None, now=None):
    """执行完整扫描并输出结构化分析结果字典。"""
    now_dt = now or datetime.now(timezone.utc).replace(tzinfo=None)
    installed = discover_skills(home=home, workspace=workspace)
    stats, total_convs = scan_transcripts(home=home)

    active_skills = []
    tier1_skills = []
    tier2_skills = []
    zombie_skills = []
    disabled_skills = []
    orphan_skills = []

    enabled_total = 0
    used_enabled_count = 0

    for key, meta in installed.items():
        st = stats.get(key)
        count = st["count"] if st else 0

        if not meta["enabled"]:
            disabled_skills.append(
                {
                    "name": meta["name"],
                    "category": meta["category"],
                    "path": meta["path"],
                    "count": count,
                }
            )
            continue

        enabled_total += 1
        if count > 0:
            used_enabled_count += 1
            tier = "tier1" if count >= TIER1_MIN_COUNT else "tier2"
            item = {
                "name": meta["name"],
                "category": meta["category"],
                "tier": tier,
                "count": count,
                "first_used": st["first_used"] or "未知",
                "last_used": st["last_used"] or "未知",
                "days_since_last_used": _days_since(st["last_used"], now_dt),
                "conv_count": len(st["convs"]),
            }
            active_skills.append(item)
            if tier == "tier1":
                tier1_skills.append(item)
            else:
                tier2_skills.append(item)
        else:
            zombie_skills.append(
                {
                    "name": meta["name"],
                    "category": meta["category"],
                    "tier": "tier3",
                    "path": meta["path"],
                }
            )

    for key, st in stats.items():
        if key not in installed and st["count"] > 0:
            orphan_skills.append(
                {
                    "name": key,
                    "tier": "orphan",
                    "count": st["count"],
                    "first_used": st["first_used"] or "未知",
                    "last_used": st["last_used"] or "未知",
                    "days_since_last_used": _days_since(st["last_used"], now_dt),
                    "conv_count": len(st["convs"]),
                }
            )

    active_skills.sort(key=lambda x: (-x["count"], x["name"].lower()))
    tier1_skills.sort(key=lambda x: (-x["count"], x["name"].lower()))
    tier2_skills.sort(key=lambda x: (-x["count"], x["name"].lower()))
    orphan_skills.sort(key=lambda x: (-x["count"], x["name"].lower()))
    zombie_skills.sort(key=lambda x: (x["category"], x["name"].lower()))

    health = calculate_health(enabled_total, used_enabled_count)
    standalone_zombies = [z for z in zombie_skills if z["category"] == "standalone"]

    return {
        "total_conversations_scanned": total_convs,
        "total_installed_skills": len(installed),
        "active_budget_skills_count": enabled_total,
        "disabled_plugin_skills_count": len(disabled_skills),
        "active_skills_count": len(active_skills),
        "tier1_count": len(tier1_skills),
        "tier2_count": len(tier2_skills),
        "zombie_skills_count": len(zombie_skills),
        "standalone_zombies_count": len(standalone_zombies),
        "orphan_skills_count": len(orphan_skills),
        "health": health,
        "active_skills": active_skills,
        "tier1_skills": tier1_skills,
        "tier2_skills": tier2_skills,
        "zombie_skills": zombie_skills,
        "disabled_skills": disabled_skills,
        "orphan_skills": orphan_skills,
    }


def format_markdown(result, zombies_only=False, top_n=30):
    """将分析结果字典格式化为可读的 Markdown 报表。"""
    enabled_total = result["active_budget_skills_count"]
    zombie_count = result["zombie_skills_count"]
    health = result["health"]
    zombie_pct = zombie_count / max(1, enabled_total) * 100

    lines = [
        "# Antigravity 技能使用率与健康度分析报表",
        "",
        f"- **已扫描历史会话**：{result['total_conversations_scanned']} 个",
        f"- **常驻激活技能总数**：{enabled_total} 个（另含已停用插件技能 {result['disabled_plugin_skills_count']} 个）",
        f"- **四梯队分布**：核心常用（Tier 1，≥5次）**{result['tier1_count']}** 个 | 偶尔使用（Tier 2，1~4次）**{result['tier2_count']}** 个 | 僵尸技能（Tier 3，0次）**{zombie_count}** 个（占比 {zombie_pct:.1f}%）| 失效遗留（Orphan）**{result['orphan_skills_count']}** 个",
        f"- **上下文健康度评分**：**{health['score']} / 100**（有效利用率 {health['utilization_rate_pct']}%）",
        "",
    ]

    if health["status"] == "truncated":
        lines.append(
            f"> [!WARNING] **上下文预算超标预警**：当前常驻技能达到 {enabled_total} 个，已超出推荐阈值（建议 ≤ {health['healthy_limit']} 个），系统会截断部分技能描述导致自动触发失效，建议瘦身归档。"
        )
    elif health["status"] == "warning":
        lines.append(
            f"> [!IMPORTANT] **上下文接近上限**：当前常驻技能为 {enabled_total} 个（建议 ≤ {health['healthy_limit']} 个），建议定期清理长期零调用的散装技能。"
        )
    else:
        lines.append(
            f"> [!NOTE] **上下文预算健康**：当前常驻技能为 {enabled_total} 个，处于健康阈值（≤ {health['healthy_limit']} 个）以内。"
        )

    active = result["active_skills"]
    if not zombies_only:
        display_count = min(top_n, len(active))
        lines.extend(
            [
                "",
                f"## 活跃技能排行榜 Top {display_count}",
                "",
                "| 排名 | 梯队 | 技能名称 | 类别 | 调用次数 | 首次使用 | 最近使用 | 距今天数 | 关联会话 |",
                "| :--- | :--- | :--- | :--- | ---: | :--- | :--- | ---: | ---: |",
            ]
        )
        for i, item in enumerate(active[:top_n], 1):
            tier_label = "Tier 1" if item["tier"] == "tier1" else "Tier 2"
            days = (
                f"{item['days_since_last_used']} 天"
                if item["days_since_last_used"] is not None
                else "未知"
            )
            lines.append(
                f"| {i} | {tier_label} | `{item['name']}` | {item['category']} | {item['count']} | {item['first_used']} | {item['last_used']} | {days} | {item['conv_count']} |"
            )

    zombies = result["zombie_skills"]
    z_agency = [z for z in zombies if z["name"].startswith(AGENCY_PREFIXES)]
    z_other = [z for z in zombies if z not in z_agency]

    lines.extend(
        [
            "",
            f"## 零调用僵尸技能清单（共 {zombie_count} 个，其中可安全归档的散装技能 {result['standalone_zombies_count']} 个）",
            "",
            "> 这些常驻技能在所有历史会话中调用次数为 0；其中 `standalone` 散装技能可通过 `slimmer.py` 安全移入停用归档插件。",
            "",
            f"- **Agency 泛角色类（共 {len(z_agency)} 个）**：建议通过归档脚本整体移入 `archived-skills` 插件。",
            f"- **其他未调用技能（共 {len(z_other)} 个）**：",
        ]
    )

    for z in z_other[:50]:
        lines.append(f"  - `{z['name']}` ({z['category']})")
    if len(z_other) > 50:
        lines.append(
            f"  - ... 其余 {len(z_other) - 50} 个未列出，可使用 `--json` 查看完整名单"
        )

    if result["orphan_skills"]:
        lines.extend(
            [
                "",
                f"## 历史遗留失效技能（Orphan，共 {len(result['orphan_skills'])} 个）",
                "",
                "| 技能名称 | 历史调用次数 | 最近使用时间 | 关联会话数 |",
                "| :--- | ---: | :--- | ---: |",
            ]
        )
        for o in result["orphan_skills"][:20]:
            lines.append(
                f"| `{o['name']}` | {o['count']} | {o['last_used']} | {o['conv_count']} |"
            )

    return "\n".join(lines)


def build_parser():
    """构造 CLI 参数解析器。"""
    parser = argparse.ArgumentParser(
        description="扫描 Antigravity 会话日志并分析技能使用频次与上下文健康度"
    )
    parser.add_argument(
        "--json", action="store_true", help="以结构化 JSON 格式输出完整分析结果"
    )
    parser.add_argument(
        "--zombies", action="store_true", help="仅聚焦展示零调用僵尸技能清单"
    )
    parser.add_argument(
        "--top",
        type=int,
        default=30,
        help="限制活跃技能排行榜显示数量（默认 30）",
    )
    parser.add_argument(
        "--workspace",
        type=str,
        default=None,
        help="可选工作区路径，用于一并扫描 <workspace>/.agents/skills/",
    )
    parser.add_argument(
        "--home",
        type=str,
        default=None,
        help="可选用户主目录覆写（默认读取系统 ~，主要用于测试）",
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    result = analyze(home=args.home, workspace=args.workspace)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(
            format_markdown(
                result, zombies_only=args.zombies, top_n=max(1, args.top)
            )
        )


if __name__ == "__main__":
    main()
