import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from PIL import Image

import materials
import provider
from learning import Report
from sample import example


def fixture(kind="PDF", count=1):
    buf = io.BytesIO()
    img = Image.new("RGB", (200, 250), "white")
    if kind == "PDF":
        img.save(buf, kind, save_all=True, append_images=[img] * (count - 1))
    else:
        img.save(buf, kind)
    buf.seek(0)
    return SimpleNamespace(file=buf)


class FileTests(unittest.TestCase):
    def test_mixed_order(self):
        parts = materials.images(
            [fixture("PDF", 2), fixture("PNG"), fixture()], ["paper", "auto", "answers"]
        )
        self.assertEqual(
            [p["text"] for p in parts[::2]],
            [
                "文件 1 · 试卷 · 第 1 页",
                "文件 1 · 试卷 · 第 2 页",
                "文件 2 · 自动识别 · 第 1 页",
                "文件 3 · 学生答题卡 · 第 1 页",
            ],
        )
        self.assertTrue(
            all(
                p["image_url"]["url"].startswith("data:image/jpeg;base64,")
                for p in parts[1::2]
            )
        )

    def test_invalid_selection(self):
        for files, roles, status in [
            ([fixture()], ["bad"], 422),
            ([fixture()], [], 422),
            ([fixture()] * 10, None, 413),
            ([fixture(count=21)], None, 413),
            (
                [fixture("PNG"), SimpleNamespace(file=io.BytesIO(b"%PDF-1.4 broken"))],
                None,
                422,
            ),
        ]:
            with self.assertRaises(HTTPException) as exc:
                materials.images(files, roles)
            self.assertEqual(exc.exception.status_code, status)

    def test_batches_keep_both_files(self):
        parts = materials.images([fixture(), fixture()], ["answers", "paper"])
        ids = list("123456")

        def call(prompt, content, mode):
            self.assertEqual(content, parts)
            if mode == "full":
                return provider.Index(title="试卷", numbers=ids)
            q = example()["questions"][0]
            return Report(
                title="试卷",
                questions=[dict(q, number=n) for n in ids if '"' + n + '"' in prompt],
            )

        with patch("provider._call", side_effect=call) as request:
            result = provider.ask("grade", parts)
            self.assertEqual(request.call_count, 3)
            self.assertEqual([q.number for q in result.questions], ids)
