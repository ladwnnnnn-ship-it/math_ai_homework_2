"""Render one untrusted PDF in a short-lived process; never run embedded scripts."""

import math
import sys
from contextlib import closing
from pathlib import Path


def render(output, remaining, byte_budget):
    import pypdfium2 as pdf
    from pypdfium2 import raw

    try:
        doc = pdf.PdfDocument(sys.stdin.buffer.read())
    except pdf.PdfiumError as ex:
        return 3 if ex.err_code == raw.FPDF_ERR_PASSWORD else 2
    with closing(doc):
        if not len(doc):
            return 2
        if len(doc) > remaining:
            return 4
        doc.init_forms()
        for i in range(len(doc)):
            with closing(doc[i]) as page:
                w, h = page.get_size()
                if not all(math.isfinite(x) and x > 0 for x in (w, h)):
                    return 2
                scale = min(2048 / max(w, h), 4)
                with closing(page.render(scale=scale, draw_annots=True)) as bitmap:
                    with bitmap.to_pil() as im:
                        dest = output / f"{i:03}.jpg"
                        im.convert("RGB").save(dest, "JPEG", quality=88)
                        byte_budget -= dest.stat().st_size
                        if byte_budget < 0:
                            return 5
    return 0


if __name__ == "__main__":
    sys.exit(render(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])))
