"""构建 Windows 安装包（自解压安装器，不依赖 Inno Setup）。

产出：
    dist/inst/PrivacyGuard-Setup.exe

安装器在运行时：
    1. 显示欢迎与目标目录（默认 %LOCALAPPDATA%\\Programs\\Privacy Guard，可改）；
    2. 解压自带项目（exe + _internal + 模型）到该目录；
    3. 可选创建桌面快捷方式、可选写入开机自启；
    4. 可选立即启动程序；
    5. 同时写入卸载信息（设置 → 应用 → 卸载 里能看到），并提供 uninstall.exe。

安装器本身就是构建时那个 dist\\PrivacyGuard 目录的压缩版 + 这个脚本，
所以首次运行安装器约需 10~20 秒解压 230MB。
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAYLOAD_DIR = ROOT / "dist" / "PrivacyGuard"
OUT_DIR = ROOT / "dist" / "inst"
OUT_EXE = OUT_DIR / "PrivacyGuard-Setup.exe"
ICON = ROOT / "assets" / "privacy_guard_round.ico"
SELF_PYW = "PrivacyGuard-Installer.pyw"


# ---------------------------------------------------------------------- 安装器代码
INSTALLER_PYW = r'''# -*- coding: utf-8 -*-
"""Privacy Guard 安装器（由构建脚本生成，勿手改）。"""

import ctypes
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

APP_NAME = "Privacy Guard"
APP_VERSION = "1.4.0"
APP_ID = "{8E4C1A52-7B3D-4F09-9C3E-2A6D5B18E7F1}"
EXE_NAME = "PrivacyGuard.exe"
UNINSTALL_KEY = r"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\PrivacyGuard"


def resource_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))


def payload_zip() -> Path:
    return resource_dir() / "payload.zip"


def default_target() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Programs" / "Privacy Guard"


def shortcut(lnk: Path, target: Path, workdir: Path, icon: Path | None = None) -> None:
    try:
        import win32com.client  # type: ignore
        shell = win32com.client.Dispatch("WScript.Shell")
        s = shell.CreateShortcut(str(lnk))
        s.TargetPath = str(target)
        s.WorkingDirectory = str(workdir)
        if icon:
            s.IconLocation = f"{icon},0"
        s.Description = APP_NAME
        s.Save()
        return
    except Exception:
        pass
    # 没有 pywin32 时用 PowerShell 兜底
    ps = (
        f"$ws=New-Object -ComObject WScript.Shell; "
        f"$s=$ws.CreateShortcut('{lnk}'); $s.TargetPath='{target}'; "
        f"$s.WorkingDirectory='{workdir}'; "
        + (f"$s.IconLocation='{icon},0'; " if icon else "")
        + "$s.Description='" + APP_NAME + "'; $s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)


def write_registry(key: str, name: str, value: str, uninstall: bool = False) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)


def read_resource(name: str, default: str = "") -> str:
    try:
        return str(getattr(sys, name))
    except Exception:
        return default


def build_uninstaller(target: Path) -> None:
    """在安装目录写一个 uninstall.pyw + uninstall.bat（不依赖第三方库）。"""
    script = target / "uninstall.pyw"
    script.write_text(
        "# -*- coding: utf-8 -*-\n"
        "import ctypes, os, shutil, sys, tempfile\n"
        "from pathlib import Path\n"
        f"APP = {APP_NAME!r}\n"
        "here = Path(__file__).resolve().parent\n"
        f"key = {UNINSTALL_KEY!r}\n"
        "def reg_del():\n"
        "    import winreg\n"
        "    try:\n"
        "        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)\n"
        "    except Exception:\n"
        "        pass\n"
        "    try:\n"
        "        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Run', 0, winreg.KEY_SET_VALUE) as k:\n"
        "            winreg.DeleteValue(k, 'PrivacyGuard')\n"
        "    except Exception:\n"
        "        pass\n"
        "def main():\n"
        "    if ctypes.windll.user32.MessageBoxW(0, '确定要卸载 ' + APP + ' 吗？\\n\\n配置与主人档案会保留在安装目录，如需彻底删除请手动删除该文件夹。', '卸载 ' + APP, 0x40 | 0x1) != 1:\n"
        "        return\n"
        "    reg_del()\n"
        "    # 自删：把自己复制到临时目录再删原目录\n"
        "    tmp = Path(tempfile.gettempdir()) / '_pg_uninstall.pyw'\n"
        "    shutil.copy2(Path(__file__), tmp)\n"
        "    subprocess_target = str(here)\n"
        "    ctypes.windll.shell32.ShellExecuteW(None, 'open', sys.executable, f'\\'{tmp}\\' \\'{subprocess_target}\\'', None, 0)\n"
        "if __name__ == '__main__':\n"
        "    import subprocess\n"
        "    import sys as _sys\n"
        "    if len(_sys.argv) > 1:\n"
        "        tgt = _sys.argv[1]\n"
        "        import time, shutil as _sh\n"
        "        time.sleep(1.0)\n"
        "        try:\n"
        "            _sh.rmtree(tgt, ignore_errors=True)\n"
        "        except Exception:\n"
        "            pass\n"
        "        ctypes.windll.user32.MessageBoxW(0, APP + ' 已卸载。', '完成', 0x40)\n"
        "    else:\n"
        "        main()\n",
        encoding="utf-8",
    )
    bat = target / "uninstall.bat"
    bat.write_text(
        "@echo off\r\nstart \"\" pythonw \"%~dp0uninstall.pyw\"\r\n",
        encoding="utf-8",
    )
    # 卸载信息注册到 HKCU，卸载程序路径指向 uninstall.bat
    write_registry(UNINSTALL_KEY, "DisplayName", APP_NAME + " " + APP_VERSION)
    write_registry(UNINSTALL_KEY, "DisplayVersion", APP_VERSION)
    write_registry(UNINSTALL_KEY, "Publisher", "xici001")
    write_registry(UNINSTALL_KEY, "DisplayIcon", str(target / EXE_NAME))
    write_registry(UNINSTALL_KEY, "InstallLocation", str(target))
    write_registry(UNINSTALL_KEY, "NoModify", "1")
    write_registry(UNINSTALL_KEY, "NoRepair", "1")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ, f'"{target / "uninstall.bat"}"')
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ, f'"{target / "uninstall.bat"}"')


def run_install(target: Path, desktop: bool, autostart: bool, launch: bool, log) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(payload_zip()) as zf:
        members = zf.infolist()
        for i, info in enumerate(members):
            zf.extract(info, target)
            if i % 40 == 0:
                log(f"解压 {i + 1}/{len(members)} …")
    log("解压完成，正在创建快捷方式…")
    exe = target / EXE_NAME
    icon = target / "assets" / "privacy_guard_round.ico"
    if not icon.exists():
        icon = exe
    if desktop:
        try:
            d = Path(os.environ["USERPROFILE"]) / "Desktop"
        except KeyError:
            d = Path.home() / "Desktop"
        shortcut(d / "Privacy Guard.lnk", exe, target, icon)
    try:
        start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        grp = start_menu / "Privacy Guard"
        grp.mkdir(parents=True, exist_ok=True)
        shortcut(grp / "Privacy Guard.lnk", exe, target, icon)
    except Exception:
        pass
    if autostart:
        write_registry(r"Software\\Microsoft\\Windows\\CurrentVersion\\Run", "PrivacyGuard", f'"{exe}"')
    build_uninstaller(target)
    log("安装完成。")
    if launch:
        try:
            subprocess.Popen([str(exe)], cwd=str(target), close_fds=True)
        except Exception:
            pass


class Installer:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(APP_NAME + " 安装程序")
        try:
            self.root.iconbitmap(str(resource_dir() / "app.ico"))
        except Exception:
            pass
        self.root.geometry("620x430")
        self.root.resizable(False, False)
        self.target = tk.StringVar(value=str(default_target()))
        self.desktop = tk.BooleanVar(value=True)
        self.autostart = tk.BooleanVar(value=False)
        self.launch = tk.BooleanVar(value=True)
        self._build()
        self._center()

    def _center(self):
        self.root.update_idletasks()
        w, h = 620, 430
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")

    def _build(self):
        wrap = tk.Frame(self.root, padx=22, pady=16)
        wrap.pack(fill="both", expand=True)
        tk.Label(wrap, text=APP_NAME, font=("Microsoft YaHei UI", 22, "bold")).pack(anchor="w")
        tk.Label(wrap, text=f"版本 {APP_VERSION} · 摄像头防偷窥监控", fg="#666666",
                 font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(2, 12))
        tk.Label(
            wrap,
            text="检测到陌生人正对屏幕时，程序会弹出提示并模糊整个屏幕。\n"
                 "全部在本地运行：不联网、不上传画面、不使用 GPU。",
            justify="left", fg="#333333", font=("Microsoft YaHei UI", 10),
        ).pack(anchor="w", pady=(0, 14))

        tk.Label(wrap, text="安装位置", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        row = tk.Frame(wrap)
        row.pack(fill="x", pady=(2, 12))
        tk.Entry(row, textvariable=self.target, font=("Consolas", 10)).pack(side="left", fill="x", expand=True)
        tk.Button(row, text="浏览…", command=self._browse, width=8).pack(side="left", padx=6)

        tk.Label(wrap, text="附加选项", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        tk.Checkbutton(wrap, text="创建桌面快捷方式", variable=self.desktop).pack(anchor="w", pady=2)
        tk.Checkbutton(wrap, text="开机自动启动（静默运行）", variable=self.autostart).pack(anchor="w", pady=2)
        tk.Checkbutton(wrap, text="安装完成后立即启动", variable=self.launch).pack(anchor="w", pady=2)

        self.status = tk.StringVar(value="首次安装约需 10~20 秒（约 230 MB 程序文件）。")
        tk.Label(wrap, textvariable=self.status, fg="#555555", font=("Microsoft YaHei UI", 9),
                 anchor="w", justify="left").pack(fill="x", pady=(12, 6))
        self.bar = tk.Canvas(wrap, height=8, bg="#e6e6e6", highlightthickness=0)
        self.bar.pack(fill="x")
        self.bar.bind("<Configure>", lambda _e: self._draw_bar())

        btns = tk.Frame(wrap)
        btns.pack(fill="x", pady=(14, 0))
        self.install_btn = tk.Button(btns, text="开始安装", command=self._install, width=14,
                                     bg="#2d8a4e", fg="white", activebackground="#256f40",
                                     activeforeground="white", font=("Microsoft YaHei UI", 10, "bold"))
        self.install_btn.pack(side="right")
        tk.Button(btns, text="退出", command=self.root.destroy, width=8).pack(side="right", padx=8)

    def _draw_bar(self, ratio: float = 0.0):
        self.bar.delete("all")
        w = max(20, self.bar.winfo_width())
        self.bar.create_rectangle(0, 0, int(w * ratio), 8, fill="#2d8a4e", outline="")

    def _browse(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(initialdir=str(Path(self.target.get()).parent))
        if d:
            self.target.set(str(Path(d) / "Privacy Guard"))

    def _install(self):
        target = Path(self.target.get().strip())
        try:
            target.mkdir(parents=True, exist_ok=True)
            probe = target / "._write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
        except Exception as exc:
            from tkinter import messagebox
            messagebox.showerror("无法写入", f"目标目录不可写：\\n{target}\\n\\n{exc}")
            return
        self.install_btn.configure(state="disabled", text="安装中…")

        def worker():
            try:
                run_install(target, self.desktop.get(), self.autostart.get(), self.launch.get(),
                            lambda msg: self.root.after(0, lambda: self.status.set(msg)))
                self.root.after(0, self._done)
            except Exception as exc:
                err = str(exc)
                self.root.after(0, lambda: self._failed(err))

        threading.Thread(target=worker, daemon=True).start()

    def _done(self):
        from tkinter import messagebox
        self._draw_bar(1.0)
        self.status.set("安装完成，可以关闭此窗口。")
        messagebox.showinfo("安装完成",
                            "Privacy Guard 已安装。\\n\\n首次启动会引导你登记主人面部（约 10 秒）。\\n"
                            "之后从系统托盘图标管理程序。")
        self.root.destroy()

    def _failed(self, err: str):
        from tkinter import messagebox
        self.status.set("安装失败：" + err)
        self.install_btn.configure(state="normal", text="重试")
        messagebox.showerror("安装失败", err)

    def run(self):
        self.root.mainloop()


def main():
    import tkinter as tk
    globals()["tk"] = tk
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    Installer().run()


if __name__ == "__main__":
    main()
'''


def build() -> int:
    if not (PAYLOAD_DIR / "PrivacyGuard.exe").exists():
        print(f"缺少 {PAYLOAD_DIR / 'PrivacyGuard.exe'}，请先运行 build_exe.bat")
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    work = OUT_DIR / "_build"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    # 1) 生成安装器脚本与图标
    (work / SELF_PYW).write_text(INSTALLER_PYW, encoding="utf-8")
    shutil.copy2(ICON, work / "app.ico")

    # 2) 打包被安装的程序
    payload = work / "payload.zip"
    print("压缩程序文件…")
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in PAYLOAD_DIR.rglob("*"):
            if path.is_file():
                zf.write(path, path.relative_to(PAYLOAD_DIR))
    print(f"	payload.zip {payload.stat().st_size / 1048576:.1f} MB")

    # 3) 用 PyInstaller 把安装器打成单文件 exe
    from PyInstaller.__main__ import run as pyinstaller_run

    print("打包安装器…")
    pyinstaller_run([
        str(work / SELF_PYW),
        "--name", "PrivacyGuard-Setup",
        "--distpath", str(OUT_DIR),
        "--workpath", str(work / "pyi"),
        "--specpath", str(work),
        "--add-data", f"{payload};.",
        "--add-data", f"{work / 'app.ico'};.",
        "--icon", str(ICON),
        "--windowed",
        "--onefile",
        "--noconfirm",
        "--clean",
        "--exclude-module", "pytest",
        "--exclude-module", "numpy",
        "--exclude-module", "cv2",
        "--exclude-module", "PIL",
    ])
    exe = OUT_DIR / "PrivacyGuard-Setup.exe"
    if exe.exists():
        print(f"完成：{exe}  {exe.stat().st_size / 1048576:.1f} MB")
        return 0
    print("失败：未生成 exe")
    return 1


if __name__ == "__main__":
    raise SystemExit(build())

