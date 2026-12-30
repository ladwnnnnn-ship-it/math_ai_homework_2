import json
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import coach
from main import app
from sample import example


class CoachTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(
            os.environ,
            MATH_TEST_SQLITE="1",
            MATH_DB=tmp.name + "/test.db",
            MATH_DEMO="1",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app, headers={"Authorization": "Bearer demo"})
        self.addCleanup(self.client.close)
        self.student = self.profile("A")
        self.other = self.profile("B")
        self.put(self.other, 1, secret=True)
        self.put(self.student, 0)
        self.put(self.student, 1)
        self.put(self.student, 2, confirmed=False)
        self.token = self.client.post(self.student + "/access").json()["token"]

    def profile(self, name):
        return (
            "/students/"
            + self.client.post("/students", json={"name": name}).json()["id"]
        )

    def put(self, path, i, confirmed=True, secret=False):
        body = example(i)
        if secret:
            body["questions"][0]["problem"] = "PRIVATE OTHER RECORD"
        if i == 1:
            body["questions"][0]["rubric"][0]["earned"] = 1
        self.client.put(
            path + "/records/" + str(uuid4()),
            json=dict(
                day="2026-12-0" + str(i + 1),
                report=body,
                mode="independent",
                confirmed=confirmed,
            ),
        ).raise_for_status()

    def send(self, **kwargs):
        return self.client.post(
            "/learner/coach",
            json=dict(message="画图", **kwargs),
            headers={"Authorization": "Bearer " + self.token},
        )

    def test_context_privacy_and_charts(self):
        result = {
            "reply": "查看失分",
            "charts": [
                {
                    "kind": "pie",
                    "dimension": "custom",
                    "title": "粗心",
                    "groups": [{"label": "疑似粗心", "ids": [1, 900]}],
                },
                {"kind": "bar", "dimension": "day"},
            ],
        }
        with (
            patch("main.charge") as charge,
            patch("coach.provider._call", return_value=json.dumps(result)) as call,
        ):
            answer = self.send(history=[dict(question="上次", answer="你好")]).json()
            charge.assert_called_once_with("coach:" + self.student.split("/")[-1])
            payload = json.loads(call.call_args.args[0])
            self.assertEqual(len(payload["records"]), 2)
            self.assertNotIn("PRIVATE OTHER RECORD", str(payload))
            self.assertEqual(payload["history"][0]["answer"], "你好")
            a, b = answer["charts"]
            self.assertEqual(a["total"], 3)
            self.assertTrue(a["estimate"])
            self.assertEqual([x["percent"] for x in a["groups"]], [66.7, 33.3])
            self.assertEqual(b["kind"], "bar")
            self.assertEqual(b["groups"][0]["label"], "2026-12-01")
            self.assertEqual(self.send(count=1).json()["charts"][0]["total"], 1)
            self.assertTrue(self.send(pending=True).json()["pending"])
            self.client.post(self.student + "/access?revoke=true")
            self.assertEqual(self.send().status_code, 401)

    def test_no_invented_scores(self):
        items = coach.evidence(
            dict(owner="local-demo", id=self.student.split("/")[-1]),
            coach.Query(message="看"),
        )[0]
        items[0]["lost"] = None
        c = coach.chart(
            dict(
                dimension="custom",
                groups=[dict(label="a", ids=[1, 2]), dict(label="b", ids=[1])],
            ),
            items,
        )
        self.assertEqual(c["unit"], "题")
        self.assertTrue(c["limited"])
        self.assertEqual(c["total"], 2)
        self.assertEqual({x["label"] for x in c["groups"]}, {"未分类", "a"})
        self.assertIsNone(coach.chart(dict(dimension="custom", groups=[]), []))

    def test_follow_up_uses_same_scope_for_prompt_and_chart(self):
        with (
            patch("main.charge"),
            patch(
                "coach.provider._call",
                return_value=json.dumps(
                    {"reply": "ok", "charts": [{"dimension": "topic", "kind": "bar"}]}
                ),
            ) as call,
        ):
            r = self.client.post(
                "/learner/coach",
                json={
                    "message": "沿用上图，只看最近一次，换成条形图",
                    "history": [{"question": "按知识点统计", "answer": "前两次"}],
                },
                headers={"Authorization": "Bearer " + self.token},
            ).json()
            self.assertEqual(r["scope"], 1)
            self.assertEqual(r["questions"], 1)
            self.assertEqual(r["charts"][0]["total"], 1)
            self.assertEqual(len(json.loads(call.call_args.args[0])["records"]), 1)
        self.assertEqual(coach.requested_scope("最近三次", 5), 3)
        self.assertEqual(coach.requested_scope("最近 10 次", 3), 10)

    def test_reuse_custom_even_when_model_only_replies_with_text(self):
        with (
            patch("main.charge"),
            patch(
                "coach.provider._call",
                return_value=json.dumps(
                    {
                        "reply": "ok",
                        "charts": [
                            {
                                "dimension": "custom",
                                "title": "疑似粗心",
                                "groups": [
                                    {"label": "抄错", "ids": [1]},
                                    {"label": "未知", "ids": [2]},
                                ],
                            }
                        ],
                    }
                ),
            ) as call,
        ):
            first = self.send().json()["charts"][0]
            previous = dict(
                dimension="custom",
                title=first["title"],
                kind="pie",
                metric="loss",
                labels={
                    r["key"]: g["label"] for g in first["groups"] for r in g["refs"]
                },
            )
            call.return_value = json.dumps({"reply": "最近练习", "charts": []})
            result = self.client.post(
                "/learner/coach",
                json={
                    "message": "只看最近一次，沿用第一张图的分类，换成条形图",
                    "previous": [previous],
                },
                headers={"Authorization": "Bearer " + self.token},
            ).json()
            c = result["charts"][0]
            self.assertEqual(
                (c["kind"], c["total"], c["groups"][0]["label"]), ("bar", 1, "抄错")
            )

    def test_limits(self):
        self.assertEqual(
            self.send(history=[dict(question="a", answer="b")] * 7).status_code, 422
        )
        self.assertEqual(self.send(count=11).status_code, 422)
        self.assertEqual(self.send(student=self.other).status_code, 422)
        self.assertEqual(self.send().status_code, 403)
