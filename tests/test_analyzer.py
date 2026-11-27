"""
gods-agy-skill-stats 单元测试套件。
使用临时目录模拟 Antigravity 目录结构与 transcript.jsonl 日志，验证只读分析与安全归档逻辑。
"""

import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from urllib.request import Request, urlopen

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(ROOT_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import analyzer
import launch_ui
import slimmer
import ui


def _touch_skill(base_dir, rel_parts, content="# dummy\n"):
    """在指定目录创建 SKILL.md 文件。"""
    skill_dir = os.path.join(base_dir, *rel_parts)
    os.makedirs(skill_dir, exist_ok=True)
    path = os.path.join(skill_dir, "SKILL.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


class TestAnalyzerAndSlimmer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.workspace = os.path.join(self.tmp.name, "workspace")
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.workspace, exist_ok=True)

        # 构造内置技能、插件技能（含一个 disabled 插件）、散装技能、工作区技能
        _touch_skill(self.home, [".gemini", "antigravity", "builtin", "skills", "core-builtin"])

        enabled_plugin = os.path.join(self.home, ".gemini", "config", "plugins", "my-plugin")
        os.makedirs(enabled_plugin, exist_ok=True)
        with open(os.path.join(enabled_plugin, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "my-plugin", "disabled": False}, f)
        _touch_skill(enabled_plugin, ["skills", "plugin-active"])

        disabled_plugin = os.path.join(self.home, ".gemini", "config", "plugins", "archived-skills")
        os.makedirs(disabled_plugin, exist_ok=True)
        with open(os.path.join(disabled_plugin, "plugin.json"), "w", encoding="utf-8") as f:
            f.write('// JSONC comment\n{"name": "archived-skills", "disabled": true,}\n')
        _touch_skill(disabled_plugin, ["skills", "already-archived"])

        _touch_skill(self.home, [".gemini", "config", "skills", "agency-unused"])
        _touch_skill(self.home, [".gemini", "config", "skills", "frequent-tool"])
        _touch_skill(self.workspace, [".agents", "skills", "ws-skill"])

        # 构造两个会话的 transcript.jsonl
        for conv_id, entries in [
            (
                "conv-1",
                [
                    {"created_at": "2026-11-01T10:00:00Z", "path": "C:\\x\\skills\\frequent-tool\\SKILL.md"},
                    {"created_at": "2026-11-02T10:00:00Z", "path": "C:\\x\\skills\\frequent-tool\\SKILL.md"},
                    {"created_at": "2026-11-03T10:00:00Z", "path": "C:\\x\\skills\\frequent-tool\\SKILL.md"},
                    {"created_at": "2026-11-04T10:00:00Z", "path": "C:\\x\\skills\\frequent-tool\\SKILL.md"},
                    {"created_at": "2026-11-05T10:00:00Z", "path": "C:\\x\\skills\\frequent-tool\\SKILL.md"},
                    {"created_at": "2026-11-06T10:00:00Z", "path": "/x/skills/plugin-active/SKILL.md"},
                    # 通配符与占位符/脏路径片段应被忽略
                    {"created_at": "2026-11-06T10:00:00Z", "path": "/x/skills/*/SKILL.md"},
                    {"created_at": "2026-11-06T10:00:00Z", "path": "/x/skills/agency-<slug>/SKILL.md"},
                    {"created_at": "2026-11-06T10:00:00Z", "path": "/x/skills/bad name/SKILL.md"},
                ],
            ),
            (
                "conv-2",
                [
                    {"created_at": "2026-11-20T08:00:00Z", "path": "/ws/.agents/skills/ws-skill/SKILL.md"},
                    {"created_at": "2026-11-21T08:00:00Z", "path": "/old/skills/removed-skill/SKILL.md"},
                ],
            ),
        ]:
            log_dir = os.path.join(
                self.home, ".gemini", "antigravity", "brain", conv_id, ".system_generated", "logs"
            )
            os.makedirs(log_dir, exist_ok=True)
            with open(os.path.join(log_dir, "transcript.jsonl"), "w", encoding="utf-8") as f:
                for row in entries:
                    f.write(json.dumps(row) + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_analyze_tiers_and_disabled_exclusion(self):
        now = datetime(2026, 11, 27, 12, 0, 0)
        res = analyzer.analyze(home=self.home, workspace=self.workspace, now=now)

        # 常驻技能共 5 个（排除 disabled 的 already-archived）
        self.assertEqual(res["total_conversations_scanned"], 2)
        self.assertEqual(res["active_budget_skills_count"], 5)
        self.assertEqual(res["disabled_plugin_skills_count"], 1)
        self.assertEqual(res["tier1_count"], 1)  # frequent-tool (5)
        self.assertEqual(res["tier2_count"], 2)  # plugin-active (1), ws-skill (1)
        self.assertEqual(res["zombie_skills_count"], 2)  # core-builtin, agency-unused
        self.assertEqual(res["standalone_zombies_count"], 1)  # agency-unused
        self.assertEqual(res["orphan_skills_count"], 1)  # removed-skill
        self.assertEqual(res["health"]["status"], "healthy")

        top = res["tier1_skills"][0]
        self.assertEqual(top["name"], "frequent-tool")
        self.assertEqual(top["first_used"], "2026-11-01T10:00:00")
        self.assertEqual(top["last_used"], "2026-11-05T10:00:00")
        self.assertEqual(top["days_since_last_used"], 22)

    def test_slimmer_dry_run_execute_and_restore(self):
        # 1. dry-run 不移动文件
        dry = slimmer.archive_skills(home=self.home, prefixes=["agency-"], execute=False)
        self.assertEqual(dry["mode"], "dry-run")
        self.assertEqual(dry["planned_or_moved_count"], 1)
        self.assertTrue(
            os.path.isdir(os.path.join(self.home, ".gemini", "config", "skills", "agency-unused"))
        )

        # 2. execute 正式归档到 disabled 插件
        done = slimmer.archive_skills(home=self.home, prefixes=["agency-"], execute=True)
        self.assertEqual(done["mode"], "execute")
        self.assertEqual(done["planned_or_moved_count"], 1)
        self.assertFalse(
            os.path.isdir(os.path.join(self.home, ".gemini", "config", "skills", "agency-unused"))
        )
        self.assertTrue(
            os.path.isfile(
                os.path.join(
                    self.home,
                    ".gemini",
                    "config",
                    "plugins",
                    "archived-skills",
                    "skills",
                    "agency-unused",
                    "SKILL.md",
                )
            )
        )

        # 归档后，常驻技能从 5 变为 4，停用插件技能变为 2
        after = analyzer.analyze(home=self.home, workspace=self.workspace)
        self.assertEqual(after["active_budget_skills_count"], 4)
        self.assertEqual(after["disabled_plugin_skills_count"], 2)

        # 3. restore 还原回全局散装目录
        restored = slimmer.restore_skills(["agency-unused"], home=self.home, execute=True)
        self.assertEqual(restored["restored_count"], 1)
        self.assertTrue(
            os.path.isdir(os.path.join(self.home, ".gemini", "config", "skills", "agency-unused"))
        )

        # 4. 验证 CLI --agency 预设也能命中 agency-unused
        slimmer.main(["--home", self.home, "--agency", "--json"])

    def test_web_ui_endpoints(self):
        server = ui.create_server(host="127.0.0.1", port=0, home=self.home, workspace=self.workspace)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/") as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read().decode("utf-8")
                self.assertIn("Gods AGY Skill Stats", html)

            with urlopen(f"http://127.0.0.1:{port}/api/stats") as resp:
                stats = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(stats["active_budget_skills_count"], 5)
                self.assertEqual(stats["standalone_zombies_count"], 1)

            # 通过 API 预览并执行归档
            req_preview = Request(
                f"http://127.0.0.1:{port}/api/archive",
                data=json.dumps({"agency": True, "execute": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req_preview) as resp:
                preview = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(preview["mode"], "dry-run")
                self.assertEqual(preview["planned_or_moved_count"], 1)

            req_exec = Request(
                f"http://127.0.0.1:{port}/api/archive",
                data=json.dumps({"agency": True, "execute": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req_exec) as resp:
                done = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(done["mode"], "execute")
                self.assertEqual(done["planned_or_moved_count"], 1)

            # 通过 API 还原
            req_restore = Request(
                f"http://127.0.0.1:{port}/api/restore",
                data=json.dumps({"skills": ["agency-unused"], "execute": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req_restore) as resp:
                restored = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(restored["restored_count"], 1)
        finally:
            server.shutdown()
            server.server_close()

    def test_launch_ui_detection_and_app_command(self):
        # 未启动端口返回 False
        self.assertFalse(launch_ui.is_server_running(port=59991, timeout=0.1))

        # 构造 --app 命令格式正确
        cmd = launch_ui.build_app_window_command(
            "C:\\Edge\\msedge.exe", "http://127.0.0.1:8765/"
        )
        self.assertEqual(cmd[0], "C:\\Edge\\msedge.exe")
        self.assertIn("--app=http://127.0.0.1:8765/", cmd)

        # 端口已在运行时，is_server_running 返回 True
        server = ui.create_server(host="127.0.0.1", port=0, home=self.home)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.assertTrue(launch_ui.is_server_running(host="127.0.0.1", port=port))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
