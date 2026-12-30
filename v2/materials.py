"""Keep each submission ordered and all-or-nothing across files and pages."""

import base64
import io
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from fastapi import HTTPException
from PIL import Image, ImageOps

MiB = 1024**2
MAX_PAGES = 20
MAX_RENDERED = 18 * MiB
ROLES = {"auto": "自动识别", "paper": "试卷", "answers": "学生答题卡"}
_RENDER = BoundedSemaphore(1)


def pdf_pages(raw, remaining, budget, idx):
    with TemporaryDirectory() as directory:
        try:
            # Isolate PDFium's process-global state from concurrent FastAPI requests.
            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(Path(__file__).with_name("pdf_pages.py")),
                    directory,
                    str(remaining),
                    str(budget),
                ],
                input=raw,
                timeout=35,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env={
                    k: os.environ[k]
                    for k in (
                        "SYSTEMROOT",
                        "PATH",
                        "TEMP",
                        "TMP",
                        "LANG",
                        "LD_LIBRARY_PATH",
                        "FONTCONFIG_PATH",
                    )
                    if k in os.environ
                },
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(
                422, f"文件 {idx} 的 PDF 处理超时，请压缩后再试"
            ) from None
        if result.returncode == 3:
            raise HTTPException(422, f"文件 {idx} 的 PDF 有密码，请先解除密码保护")
        if result.returncode == 4:
            raise HTTPException(413, "试卷和答题卡合计最多 20 页，图片按一页计算")
        if result.returncode == 5:
            raise HTTPException(413, "渲染后页面过大，请压缩扫描件或减少页数")
        files = sorted(Path(directory).glob("*.jpg"))
        if result.returncode or not files:
            raise HTTPException(
                422, f"文件 {idx} 的 PDF 无法读取，请检查文件或重新导出"
            )
        for file in files:
            yield file.read_bytes()


def photo(raw, idx):
    try:
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as im:
            if im.width * im.height > 24000000:
                raise HTTPException(413, "单张超过2400万像素")
            im.thumbnail((2400, 2400))
            rgba = ImageOps.exif_transpose(im).convert("RGBA")
            bg = Image.new("RGB", rgba.size, "white")
            bg.paste(rgba, mask=rgba.getchannel("A"))
            buf = io.BytesIO()
            bg.save(buf, "JPEG", quality=90)
            return buf.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(
            422, f"文件 {idx} 无法读取，请上传 JPG、PNG 或 PDF"
        ) from None


def images(files, roles=None):
    if len(files) > 9:
        raise HTTPException(413, "最多上传 9 个文件")
    if roles is None:
        roles = ["auto"] * len(files)
    if len(roles) != len(files) or any(r not in ROLES for r in roles):
        raise HTTPException(422, "请为每份文件选择有效的用途")
    parts = []
    size = pages = rendered = 0
    with _RENDER:
        for idx, (f, role) in enumerate(zip(files, roles), 1):
            raw = f.file.read(24 * MiB + 1)
            size += len(raw)
            if len(raw) > 24 * MiB or size > 32 * MiB:
                raise HTTPException(413, "单份 PDF 最多 24 MB，所有文件合计最多 32 MB")
            is_pdf = raw.startswith(b"%PDF-")
            if not is_pdf and len(raw) > 8 * MiB:
                raise HTTPException(413, "每张图片最多 8 MB")
            if pages >= MAX_PAGES:
                raise HTTPException(413, "文件合计最多 20 页")
            stream = (
                pdf_pages(raw, MAX_PAGES - pages, MAX_RENDERED - rendered, idx)
                if is_pdf
                else [photo(raw, idx)]
            )
            for n, jpeg in enumerate(stream, 1):
                pages += 1
                rendered += len(jpeg)
                if rendered > MAX_RENDERED:
                    raise HTTPException(413, "渲染后页面过大，请压缩文件")
                if is_pdf or len(files) > 1 or role != "auto":
                    parts.append(
                        dict(
                            type="text", text=f"文件 {idx} · {ROLES[role]} · 第 {n} 页"
                        )
                    )
                url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
                parts.append(dict(type="image_url", image_url=dict(url=url)))
    return parts
