"""Export real demo responses without connecting to an external service."""

import json
import os
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from main import app, today
from sample import example


def write(name, value):
    Path(name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, MATH_DEMO="1", MATH_DB=tmp + "/tmp.db"),
        TestClient(app, headers={"Authorization": "Bearer demo"}) as c,
    ):
        write("openapi.json", c.get("/openapi.json").raise_for_status().json())
        student = (
            c.post("/students", json={"name": "小林（示例）"}).raise_for_status().json()
        )
        base = "/students/" + student["id"]
        items = []
        for i, mode in enumerate(
            ["independent", "independent", "correction", "retest"]
        ):
            rid = str(uuid4())
            path = base + "/records/" + rid
            body = dict(
                day=(today() - timedelta(days=12 - i * 3)).isoformat(),
                mode=mode,
                confirmed=True,
                version=0,
                report=example(i),
            )
            saved = c.put(path, json=body).raise_for_status().json()
            items.append(
                dict(
                    path=path,
                    request=body,
                    response=saved,
                    detail=c.get(path).raise_for_status().json(),
                )
            )
        analysis = c.get(base + "/analysis").raise_for_status().json()
        assert (
            analysis["total"] == 3
            and analysis["hits"] == 1
            and len(analysis["plan"]) == 1
        )
        write(
            "fixtures.json",
            dict(
                meta=c.get("/meta").json(),
                students=c.get("/students").json(),
                grade=items[0]["detail"]["report"],
                records=items,
                history=c.get(base + "/records").json(),
                analysis=analysis,
            ),
        )
