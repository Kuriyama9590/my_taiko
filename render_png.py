"""用本机 Chrome / Edge 的无头模式把 HTML 渲染成高清 PNG。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

BROWSER_PATHS = (
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
)


def find_browser() -> Path:
    """返回可用的浏览器路径，优先 Chrome，其次 Edge。"""
    for path in BROWSER_PATHS:
        if path.is_file():
            return path
    for name in ("chrome", "chrome.exe", "msedge", "msedge.exe"):
        if found := shutil.which(name):
            return Path(found)
    raise FileNotFoundError("找不到 Chrome 或 Edge，无法渲染 PNG。")


def render_html_to_png(
    html_content: str,
    output_path: Path,
    width: int,
    height: int,
    scale: int = 2,
    *,
    max_bytes: int | None = None,
) -> Path:
    """把 HTML 字符串渲染成 width×height 的 PNG，像素尺寸为 width*scale × height*scale。

    HTML 中的相对路径按 output_path 所在目录解析。可用 max_bytes 限制产物大小。
    """
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    browser = find_browser()
    # 临时 HTML 放在输出目录，相对路径才能找到 assets/ 下的图片；截图先落在系统临时目录。
    source = output_path.parent / f".render_png_{os.getpid()}.html"
    workdir = Path(tempfile.mkdtemp(prefix="render_png_"))
    try:
        source.write_text(_with_charset(html_content), encoding="utf-8")
        shot = workdir / "shot.png"
        command = [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--allow-file-access-from-files",
            "--virtual-time-budget=3000",
            f"--force-device-scale-factor={scale}",
            f"--window-size={width},{height}",
            f"--user-data-dir={workdir / 'profile'}",
            f"--screenshot={shot}",
            source.as_uri(),
        ]
        result = subprocess.run(command, capture_output=True, timeout=120)
        if result.returncode != 0 or not shot.is_file():
            message = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
            raise RuntimeError(f"浏览器渲染失败（退出码 {result.returncode}）。{message[-800:]}")
        _verify(shot, width * scale, height * scale)
        size = shot.stat().st_size
        if max_bytes is not None and size > max_bytes:
            raise RuntimeError(f"{output_path.name} 有 {size} 字节，超过上限 {max_bytes} 字节。")
        shutil.move(str(shot), output_path)
    finally:
        source.unlink(missing_ok=True)
        shutil.rmtree(workdir, ignore_errors=True)

    return output_path


def _with_charset(html: str) -> str:
    """缺少 charset 声明时补上 UTF-8，避免中文变成乱码。"""
    if "charset" in html.lower():
        return html
    for tag in ("<head>", "<HEAD>"):
        if tag in html:
            return html.replace(tag, f'{tag}<meta charset="utf-8">', 1)
    return '<meta charset="utf-8">' + html


def _verify(path: Path, width: int, height: int) -> None:
    """校验输出非空且像素尺寸正确。没有 Pillow 时只做体积检查。"""
    if path.stat().st_size == 0:
        raise RuntimeError(f"{path} 是空文件。")
    try:
        from PIL import Image
    except ImportError:
        if path.stat().st_size < 1024:
            raise RuntimeError(f"{path} 体积异常（{path.stat().st_size} 字节）。")
        return
    with Image.open(path) as image:
        if image.size != (width, height):
            raise RuntimeError(f"{path.name} 尺寸为 {image.size}，应为 {(width, height)}。")
