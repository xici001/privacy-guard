"""命令行入口。

常用：
    python -m privacy_guard                 正常启动（托盘常驻）
    python -m privacy_guard --check         环境自检，不启动监控
    python -m privacy_guard --demo 视频/图片目录   用素材回放验证判定逻辑
    python -m privacy_guard --enroll-images DIR    用一组照片登记主人
"""

from __future__ import annotations

import argparse
import ctypes
import logging
import logging.handlers
import sys
from pathlib import Path

from . import __version__, paths
from .config import Config

log = logging.getLogger("privacy_guard")

_MUTEX = None  # 保持句柄存活，防止被回收


def setup_logging(cfg: Config, console: bool = True) -> None:
    paths.ensure_dirs()
    level = getattr(logging, str(cfg.log_level).upper(), logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)
    try:
        file_handler = logging.handlers.RotatingFileHandler(
            paths.LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except Exception:
        pass
    if console and sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(fmt)
        root.addHandler(stream)


def acquire_single_instance() -> bool:
    """同一登录会话只允许一个实例（摄像头不能被两个进程同时占用）。"""
    global _MUTEX
    try:
        kernel32 = ctypes.windll.kernel32
        _MUTEX = kernel32.CreateMutexW(None, False, "Local\\PrivacyGuard_SingleInstance")
        if not _MUTEX:
            return True
        return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


def show_message(text: str, title: str = "Privacy Guard") -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)
    except Exception:
        print(text, file=sys.stderr or sys.stdout)


def check_environment(cfg: Config) -> int:
    """返回 0 表示自检通过；结果同时写入 exe/项目目录下的 check_report.txt。"""
    from .detector import DETECTOR_MODEL, RECOGNIZER_MODEL, FaceEngine
    from .camera import open_camera
    from .overlay import grab_virtual_screen

    ok = True
    lines: list[str] = []

    def emit(text: str) -> None:
        lines.append(text)
        if sys.stdout is not None:
            print(text)

    def report(name: str, passed: bool, detail: str = "") -> None:
        nonlocal ok
        ok = ok and passed
        mark = "[ OK ]" if passed else "[FAIL]"
        emit(f"{mark} {name}{(' — ' + detail) if detail else ''}")

    emit(f"Privacy Guard {__version__} 环境自检")
    emit("-" * 52)
    report("Python", True, sys.version.split()[0] + f" @ {sys.executable}")
    report("运行方式", True, "打包 exe" if getattr(sys, "frozen", False) else "源码")
    for model in (DETECTOR_MODEL, RECOGNIZER_MODEL):
        path = paths.MODELS_DIR / model
        report(f"模型 {model}", path.exists(), str(path) + ("" if path.exists() else "（缺失）"))
    try:
        FaceEngine(cfg, paths.MODELS_DIR)
        report("OpenCV 人脸引擎", True, "YuNet + SFace 已加载")
    except Exception as exc:
        report("OpenCV 人脸引擎", False, str(exc))

    cap = open_camera(cfg.camera_index, cfg.frame_width, cfg.frame_height, 10)
    if cap is None:
        report(f"摄像头 #{cfg.camera_index}", False, "无法打开（可能被占用或被遮挡）")
    else:
        try:
            ok_read, frame = cap.read()
            report("摄像头读帧", bool(ok_read), f"{frame.shape[1]}x{frame.shape[0]}" if ok_read else "读取失败")
        finally:
            cap.release()

    try:
        shot = grab_virtual_screen()
        report("屏幕捕获", shot is not None, f"{shot.shape[1]}x{shot.shape[0]}" if shot is not None else "失败")
    except Exception as exc:
        report("屏幕捕获", False, str(exc))

    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        root.destroy()
        report("Tk 图形界面", True, f"Tk {tk.TkVersion}")
    except Exception as exc:
        report("Tk 图形界面", False, str(exc))

    try:
        import pystray  # noqa: F401

        report("系统托盘", True)
    except Exception as exc:
        report("系统托盘", False, str(exc))

    report("主人档案", True, "已登记" if paths.PROFILE_PATH.exists() else "未登记（启动后会引导采集）")
    emit("-" * 52)
    emit("结论：环境可用。" if ok else "结论：存在失败项，请按上面提示修复。")

    try:
        paths.HOME.mkdir(parents=True, exist_ok=True)
        paths.CHECK_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception:
        log.debug("写入自检报告失败", exc_info=True)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="privacy_guard", description="摄像头防偷窥监控（Windows）")
    parser.add_argument("--config", type=Path, default=paths.CONFIG_PATH, help="配置文件路径")
    parser.add_argument("--check", action="store_true", help="环境自检后退出")
    parser.add_argument("--demo", type=Path, help="用视频或图片目录回放，验证判定逻辑（不显示遮罩）")
    parser.add_argument("--enroll-images", type=Path, help="用一组照片登记主人面部")
    parser.add_argument("--preview", action="store_true", help="启动时显示监控预览窗口")
    parser.add_argument("--simulate-alert", action="store_true", help="启动后模拟一次告警，预览遮挡效果")
    parser.add_argument("--calibrate", action="store_true", help="启动后打开阈值校准窗口（用真实画面调 owner_threshold）")
    parser.add_argument("--low-power", action="store_true", help="低占用模式：更省 CPU/内存（等同把 cpu_threads 设为 1）")
    parser.add_argument("--version", action="version", version=f"Privacy Guard {__version__}")
    args = parser.parse_args(argv)

    from .winutil import make_dpi_aware

    make_dpi_aware()

    if args.check:
        cfg = Config.load(args.config)
        setup_logging(cfg)
        return check_environment(cfg)

    if not acquire_single_instance():
        show_message("Privacy Guard 已在运行，请查看系统托盘图标。")
        return 0

    cfg = Config.load(args.config)
    if not args.config.exists():
        try:
            cfg.save(args.config)
            log.info("已生成默认配置：%s", args.config)
        except Exception:
            log.warning("写入默认配置失败", exc_info=True)
    if args.preview:
        cfg.show_preview = True
    if args.low_power:
        cfg.cpu_threads = 1
        cfg.low_power_mode = True
        cfg.idle_fps_limit = 1.0
        cfg.detector_input_px = 256
        cfg.preview_fps = 3.0
        log.info("已启用低占用模式")
    setup_logging(cfg)
    limits = cfg.apply_runtime_limits()
    log.info(
        "资源限制：Python 可用核心 %s，OpenCV 线程限制为 %s（config.cpu_threads）",
        limits["python_cores"],
        limits["opencv_threads"],
    )
    log.info("使用配置文件：%s", args.config)

    if args.enroll_images:
        from .demo import enroll_from_images

        return enroll_from_images(cfg, args.enroll_images)

    if args.demo:
        from .demo import run_demo

        return run_demo(cfg, args.demo)

    # 延迟导入：--check / --demo 不需要创建任何窗口
    from .app import App, bootstrap_startup_flag

    bootstrap_startup_flag(cfg)
    app = App(
        cfg,
        args.config,
        suppress_enrollment=args.simulate_alert or args.calibrate,
        simulate_alert=args.simulate_alert,
        calibrate=args.calibrate,
    )
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
