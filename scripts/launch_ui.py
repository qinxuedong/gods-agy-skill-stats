"""
Gods AGY Skill Stats 一键独立浮窗启动器（Windows 优先，跨平台兼容）。
功能：
1. 自动探测本地 Web 面板端口是否已启动；未启动时以无黑框后台模式拉起 scripts/ui.py；
2. 优先使用 Edge / Chrome 的 --app 模式以独立浮窗打开面板（无地址栏与标签页）；
3. 支持 --install-shortcut 一键生成带全局快捷键（默认 Ctrl+Alt+G）的 Windows 快捷方式。
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
UI_SCRIPT = os.path.join(SCRIPT_DIR, "ui.py")


def is_server_running(host="127.0.0.1", port=8765, timeout=0.4):
    """探测本地 Web 看板服务是否已在监听。"""
    url = f"http://{host}:{port}/api/stats"
    try:
        with urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except (URLError, OSError, ValueError):
        return False


def _resolve_background_python():
    """在 Windows 下优先选用 pythonw.exe 以避免弹出黑色命令行窗口。"""
    if sys.platform != "win32":
        return sys.executable
    exe_dir = os.path.dirname(sys.executable)
    pythonw = os.path.join(exe_dir, "pythonw.exe")
    return pythonw if os.path.isfile(pythonw) else sys.executable


def start_ui_background(host="127.0.0.1", port=8765, workspace=None, home=None):
    """在后台无窗口拉起 scripts/ui.py 服务并等待就绪。"""
    cmd = [
        _resolve_background_python(),
        UI_SCRIPT,
        "--host",
        host,
        "--port",
        str(port),
        "--no-open",
    ]
    if workspace:
        cmd.extend(["--workspace", workspace])
    if home:
        cmd.extend(["--home", home])

    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "cwd": os.path.dirname(SCRIPT_DIR),
    }
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True

    subprocess.Popen(cmd, **kwargs)

    # 轮询等待本地端口就绪（最多约 4 秒）
    for _ in range(40):
        if is_server_running(host=host, port=port, timeout=0.2):
            return True
        time.sleep(0.1)
    return False


def find_app_browser():
    """查找支持 --app 独立浮窗模式的 Chromium 浏览器（优先 Edge / Chrome）。"""
    candidates = []
    if sys.platform == "win32":
        roots = [
            os.environ.get("ProgramFiles(x86)", ""),
            os.environ.get("ProgramFiles", ""),
            os.environ.get("LocalAppData", ""),
        ]
        rel_paths = [
            os.path.join("Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join("Google", "Chrome", "Application", "chrome.exe"),
        ]
        for root in roots:
            if not root:
                continue
            for rel in rel_paths:
                candidates.append(os.path.join(root, rel))
    else:
        for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def build_app_window_command(browser_path, url, width=1040, height=780):
    """构造独立应用浮窗启动命令。"""
    return [
        browser_path,
        f"--app={url}",
        f"--window-size={width},{height}",
    ]


def open_floating_window(url):
    """优先以无地址栏独立小窗打开；未找到 Edge/Chrome 时回退到系统默认浏览器。"""
    browser = find_app_browser()
    if browser:
        cmd = build_app_window_command(browser, url)
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"mode": "app", "browser": browser, "url": url}

    webbrowser.open(url)
    return {"mode": "default-browser", "browser": None, "url": url}


def ensure_server_and_open(host="127.0.0.1", port=8765, workspace=None, home=None):
    """确保本地看板运行中，并打开独立浮窗。"""
    already_running = is_server_running(host=host, port=port)
    started = False
    if not already_running:
        started = start_ui_background(
            host=host, port=port, workspace=workspace, home=home
        )
    url = f"http://{host}:{port}/"
    opened = open_floating_window(url)
    return {
        "already_running": already_running,
        "started": started,
        "opened": opened,
    }


def _ps_quote(text):
    return "'" + text.replace("'", "''") + "'"


def install_windows_shortcut(hotkey="Ctrl+Alt+G", port=8765, desktop=False):
    """
    在 Windows 开始菜单程序目录（可选同时放到桌面）创建快捷方式并绑定全局快捷键。
    """
    if sys.platform != "win32":
        raise RuntimeError("--install-shortcut 仅支持 Windows 系统。")

    pythonw = _resolve_background_python()
    script_path = os.path.abspath(__file__)
    work_dir = os.path.dirname(SCRIPT_DIR)
    args = f'"{script_path}" --port {port}' if port != 8765 else f'"{script_path}"'

    programs_dir = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")),
        "Microsoft",
        "Windows",
        "Start Menu",
        "Programs",
    )
    targets = [os.path.join(programs_dir, "Gods AGY Skill Stats.lnk")]
    if desktop:
        desktop_dir = os.path.join(os.path.expanduser("~"), "Desktop")
        targets.append(os.path.join(desktop_dir, "Gods AGY Skill Stats.lnk"))

    created = []
    for lnk_path in targets:
        os.makedirs(os.path.dirname(lnk_path), exist_ok=True)
        ps_script = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$sc = $ws.CreateShortcut({_ps_quote(lnk_path)}); "
            f"$sc.TargetPath = {_ps_quote(pythonw)}; "
            f"$sc.Arguments = {_ps_quote(args)}; "
            f"$sc.WorkingDirectory = {_ps_quote(work_dir)}; "
            "$sc.WindowStyle = 7; "
            f"$sc.Hotkey = {_ps_quote(hotkey)}; "
            "$sc.Description = 'Gods AGY Skill Stats 独立看板浮窗'; "
            "$sc.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        created.append(lnk_path)

    return {
        "hotkey": hotkey,
        "pythonw": pythonw,
        "shortcuts": created,
    }


def build_parser():
    parser = argparse.ArgumentParser(
        description="智能启动 Gods AGY Skill Stats 独立浮窗并支持安装 Windows 快捷键"
    )
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--workspace", type=str, default=None, help="可选工作区路径")
    parser.add_argument("--home", type=str, default=None, help="可选主目录覆写")
    parser.add_argument(
        "--install-shortcut",
        action="store_true",
        help="安装 Windows 快捷方式并绑定全局快捷键",
    )
    parser.add_argument(
        "--hotkey",
        default="Ctrl+Alt+G",
        help="配合 --install-shortcut 使用的全局快捷键（默认 Ctrl+Alt+G）",
    )
    parser.add_argument(
        "--desktop",
        action="store_true",
        help="配合 --install-shortcut 同时在桌面生成快捷方式",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.install_shortcut:
        res = install_windows_shortcut(
            hotkey=args.hotkey, port=args.port, desktop=args.desktop
        )
        print(f"已创建快捷方式并绑定快捷键 [{res['hotkey']}]：")
        for p in res["shortcuts"]:
            print(f"  - {p}")
        return

    ensure_server_and_open(
        host=args.host, port=args.port, workspace=args.workspace, home=args.home
    )


if __name__ == "__main__":
    main()
