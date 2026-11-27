"""
Antigravity 散装技能安全瘦身与归档工具。
绝不物理删除任何技能，而是将长期零调用的全局散装技能（~/.gemini/config/skills/）
安全迁移至默认停用（disabled: true）的归档插件 ~/.gemini/config/plugins/archived-skills/ 中。
"""

import argparse
import json
import os
import shutil
import sys

# 允许直接作为脚本运行或作为包导入
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import analyzer

ARCHIVE_PLUGIN_DIR_NAME = "archived-skills"


def _archive_plugin_root(base_home):
    return os.path.join(
        base_home, ".gemini", "config", "plugins", ARCHIVE_PLUGIN_DIR_NAME
    )


def _standalone_root(base_home):
    return os.path.join(base_home, ".gemini", "config", "skills")


def _ensure_archive_manifest(plugin_root):
    """确保 archived-skills 归档插件拥有有效的 plugin.json（默认 disabled: true）。"""
    os.makedirs(os.path.join(plugin_root, "skills"), exist_ok=True)
    manifest_path = os.path.join(plugin_root, "plugin.json")
    if os.path.exists(manifest_path):
        return manifest_path
    manifest = {
        "name": ARCHIVE_PLUGIN_DIR_NAME,
        "displayName": "Archived Skills",
        "version": "1.0.0",
        "description": "Archived zero-usage standalone skills (disabled by default to save context budget).",
        "disabled": True,
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return manifest_path


def select_archive_candidates(
    home=None,
    skills_filter=None,
    prefixes=None,
    zombies_only=True,
):
    """
    筛选可安全归档的全局散装技能清单（仅限 ~/.gemini/config/skills/ 下目录）。
    返回按名称排序的待归档条目列表。
    """
    base_home = os.path.abspath(os.path.expanduser(home or "~"))
    standalone_dir = _standalone_root(base_home)
    if not os.path.isdir(standalone_dir):
        return []

    target_set = {s.lower() for s in skills_filter} if skills_filter else None
    prefix_tuple = tuple(p.lower() for p in prefixes) if prefixes else None

    if zombies_only and not target_set:
        report = analyzer.analyze(home=base_home)
        pool = [
            z["name"]
            for z in report["zombie_skills"]
            if z["category"] == "standalone"
        ]
    else:
        pool = [
            name
            for name in os.listdir(standalone_dir)
            if os.path.isfile(os.path.join(standalone_dir, name, "SKILL.md"))
        ]

    candidates = []
    for name in sorted(pool, key=str.lower):
        lower = name.lower()
        if target_set and lower not in target_set:
            continue
        if prefix_tuple and not lower.startswith(prefix_tuple):
            continue
        src = os.path.join(standalone_dir, name)
        if os.path.isdir(src):
            candidates.append({"name": name, "src": src})
    return candidates


def archive_skills(
    home=None,
    skills_filter=None,
    prefixes=None,
    zombies_only=True,
    execute=False,
):
    """
    归档零调用散装技能至 archived-skills 停用插件。
    默认仅返回预览计划（execute=False），传入 execute=True 时才执行目录移动。
    """
    base_home = os.path.abspath(os.path.expanduser(home or "~"))
    plugin_root = _archive_plugin_root(base_home)
    archive_skills_dir = os.path.join(plugin_root, "skills")

    candidates = select_archive_candidates(
        home=base_home,
        skills_filter=skills_filter,
        prefixes=prefixes,
        zombies_only=zombies_only,
    )

    moved = []
    skipped = []

    if execute and candidates:
        _ensure_archive_manifest(plugin_root)

    for item in candidates:
        dest = os.path.join(archive_skills_dir, item["name"])
        if os.path.exists(dest):
            skipped.append(
                {
                    "name": item["name"],
                    "src": item["src"],
                    "dest": dest,
                    "reason": "destination_already_exists",
                }
            )
            continue

        if execute:
            shutil.move(item["src"], dest)
        moved.append({"name": item["name"], "src": item["src"], "dest": dest})

    return {
        "mode": "execute" if execute else "dry-run",
        "archive_plugin_dir": plugin_root,
        "planned_or_moved_count": len(moved),
        "skipped_count": len(skipped),
        "items": moved,
        "skipped": skipped,
    }


def restore_skills(skills_names, home=None, execute=False):
    """将已归档的技能从 archived-skills/skills/ 还原回 ~/.gemini/config/skills/。"""
    base_home = os.path.abspath(os.path.expanduser(home or "~"))
    archive_skills_dir = os.path.join(_archive_plugin_root(base_home), "skills")
    standalone_dir = _standalone_root(base_home)

    restored = []
    skipped = []

    if execute:
        os.makedirs(standalone_dir, exist_ok=True)

    for name in skills_names:
        src = os.path.join(archive_skills_dir, name)
        dest = os.path.join(standalone_dir, name)
        if not os.path.isdir(src):
            skipped.append(
                {"name": name, "src": src, "dest": dest, "reason": "not_found_in_archive"}
            )
            continue
        if os.path.exists(dest):
            skipped.append(
                {
                    "name": name,
                    "src": src,
                    "dest": dest,
                    "reason": "destination_already_exists",
                }
            )
            continue
        if execute:
            shutil.move(src, dest)
        restored.append({"name": name, "src": src, "dest": dest})

    return {
        "mode": "execute" if execute else "dry-run",
        "restored_count": len(restored),
        "skipped_count": len(skipped),
        "items": restored,
        "skipped": skipped,
    }


def _format_summary(res, action):
    is_dry = res["mode"] == "dry-run"
    title = "预览（Dry-Run，未改动磁盘）" if is_dry else "已执行完成"
    count_key = "planned_or_moved_count" if action == "archive" else "restored_count"
    lines = [
        f"# 散装技能{'归档' if action == 'archive' else '还原'}结果 — {title}",
        "",
        f"- **处理数量**：{res[count_key]} 个",
        f"- **跳过数量**：{res['skipped_count']} 个",
    ]
    if action == "archive":
        lines.append(f"- **归档插件目录**：`{res['archive_plugin_dir']}`")
    for item in res["items"][:30]:
        lines.append(f"  - `{item['name']}`: `{item['src']}` -> `{item['dest']}`")
    if len(res["items"]) > 30:
        lines.append(f"  - ... 其余 {len(res['items']) - 30} 个已省略，可加 `--json` 查看")
    if res["skipped"]:
        lines.append("- **跳过项**：")
        for s in res["skipped"]:
            lines.append(f"  - `{s['name']}` ({s['reason']})")
    if is_dry and res[count_key] > 0:
        lines.append("\n> 如确认无误，请追加 `--execute` 参数正式执行。")
    elif not is_dry and action == "archive" and res[count_key] > 0:
        lines.append(
            "\n> 已移入默认停用的归档插件，如需临时启用可在自定义页面管理：[archived-skills](customization://archived-skills)"
        )
    return "\n".join(lines)


def build_parser():
    parser = argparse.ArgumentParser(
        description="安全归档或还原 Antigravity 全局散装技能（~/.gemini/config/skills/）"
    )
    parser.add_argument(
        "--skills", nargs="+", default=None, help="指定要归档的技能名称列表"
    )
    parser.add_argument(
        "--prefix",
        nargs="+",
        default=None,
        help="按目录前缀筛选待归档的零调用散装技能（如 --prefix engineering- design-）",
    )
    parser.add_argument(
        "--agency",
        action="store_true",
        help="选中全部内置 Agency 角色系列前缀（engineering-、design-、marketing- 等）的零调用散装技能",
    )
    parser.add_argument(
        "--all-zombies",
        action="store_true",
        help="选择全部零调用散装技能进行归档（默认安全预览，需配合 --execute 生效）",
    )
    parser.add_argument(
        "--restore",
        nargs="+",
        default=None,
        help="从 archived-skills 插件还原指定的技能回全局散装目录",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="实际执行文件迁移；不传此参数时仅做 dry-run 预览",
    )
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    parser.add_argument(
        "--home", type=str, default=None, help="可选用户主目录覆写（主要用于测试）"
    )
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.restore:
        res = restore_skills(args.restore, home=args.home, execute=args.execute)
        action = "restore"
    elif args.skills or args.prefix or args.agency or args.all_zombies:
        prefixes = list(args.prefix or [])
        if args.agency:
            prefixes.extend(analyzer.AGENCY_PREFIXES)
        res = archive_skills(
            home=args.home,
            skills_filter=args.skills,
            prefixes=prefixes or None,
            zombies_only=not bool(args.skills),
            execute=args.execute,
        )
        action = "archive"
    else:
        # 未指定任何过滤条件时，默认按 --all-zombies 做安全预览（强制 dry-run）
        res = archive_skills(home=args.home, zombies_only=True, execute=False)
        action = "archive"

    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(_format_summary(res, action))


if __name__ == "__main__":
    main()
