import io
import json
import os
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from main import app, today
from sample import example


class Tests(unittest.TestCase):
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
        self.c = TestClient(app, headers={"Authorization": "Bearer demo"})
        self.addCleanup(self.c.close)
        self.sid = self.c.post("/students", json={"name": "小林"}).json()["id"]
        self.root = "/students/" + self.sid
        self.records = self.root + "/records"

    def add(self, i, mode="independent", confirmed=True, size=0):
        r = example(i)
        r["questions"][0]["solution"] += "解" * size
        data = dict(
            report=r,
            day=(today() - timedelta(days=40 - i)).isoformat(),
            mode=mode,
            confirmed=confirmed,
        )
        path = self.records + "/" + str(uuid4())
        res = self.c.put(path, json=data)
        self.assertEqual(res.status_code, 200, res.text)
        return path, data

    def summary(self, **params):
        r = self.c.get(self.root + "/analysis", params=params)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_pdf_both_routes(self):
        from learning import Report
        from test_materials import fixture

        token = self.client_token_for_pdf()
        auth = {"Authorization": "Bearer " + token}
        for path, headers in [("/grade", {}), ("/learner/submit", auth)]:
            with (
                patch("main.charge") as charge,
                patch(
                    "main.provider.ask", return_value=Report.model_validate(example())
                ) as ask,
            ):
                bad = self.c.post(
                    path,
                    headers=headers,
                    files={"files": ("bad.pdf", b"%PDF-1.5 bad", "application/pdf")},
                )
                self.assertEqual(bad.status_code, 422)
                charge.assert_not_called()
                files = [
                    ("files", ("a.pdf", fixture(count=2).file, "application/pdf")),
                    ("files", ("b.pdf", fixture().file, "application/pdf")),
                ]
                r = self.c.post(
                    path,
                    headers=headers,
                    files=files,
                    data={"roles": ["paper", "answers"]},
                )
                self.assertEqual(r.status_code, 200, r.text)
                charge.assert_called_once()
                ask.assert_called_once()
                parts = ask.call_args.args[1]
                self.assertEqual(len(parts), 6)
                self.assertIn("学生答题卡", parts[4]["text"])
                if path == "/learner/submit":
                    self.assertTrue(r.json()["saved"])

    def client_token_for_pdf(self):
        return self.c.post(self.root + "/access").json()["token"]

    def test_student(self):
        from learning import Report

        self.assertEqual(self.c.get("/student").status_code, 200)
        self.add(1)
        self.add(2, confirmed=False)
        self.add(3, mode="assisted")
        token = self.c.post(self.root + "/access").json()["token"]
        auth = {"Authorization": "Bearer " + token}

        def stats():
            return self.c.get("/learner/analytics", headers=auth)

        self.assertEqual(self.c.get("/students", headers=auth).status_code, 401)
        self.assertEqual(len(stats().json()["rows"]), 1)
        self.assertEqual(stats().json()["rows"][0]["points"], 0)
        b = io.BytesIO()
        Image.new("RGB", (50, 50)).save(b, "JPEG")
        with (
            patch("main.charge"),
            patch("main.provider.ask", return_value=Report.model_validate(example(4))),
        ):
            res = self.c.post(
                "/learner/submit",
                headers=auth,
                files={"files": ("page.jpg", b.getvalue(), "image/jpeg")},
                data={"mode": "independent"},
            )
        self.assertTrue(res.json()["saved"])
        self.assertEqual(len(stats().json()["rows"]), 1)
        path = self.records + "/" + res.json()["id"]
        r = self.c.get(path).json()
        self.assertFalse(r["confirmed"])
        self.c.put(
            path,
            json=dict(
                day=r["day"],
                report=r["report"],
                mode=r["mode"],
                version=1,
                confirmed=True,
            ),
        ).raise_for_status()
        self.assertEqual(stats().json()["rows"][-1]["points"], 100)
        self.c.post(self.root + "/access?revoke=true").raise_for_status()
        self.assertEqual(stats().status_code, 401)

    def test_invite_and_student_boundaries(self):
        teacher, student = str(uuid4()), str(uuid4())
        self.c.headers["Authorization"] = "Bearer example.jwt.token"
        with (
            patch.dict(
                os.environ,
                MATH_DEMO="0",
                TEACHER_IDS=teacher,
                ADMIN_IDS=teacher,
                SUPABASE_URL="https://example.invalid",
                SUPABASE_ANON_KEY="local",
            ),
            patch("main.httpx.get") as get,
            patch("main.httpx.post") as post,
        ):
            get.return_value.raise_for_status.return_value.json.return_value = {
                "id": teacher
            }
            data = dict(
                email="new@example.org",
                password="123456789",
                name="小林",
                code="invalid",
            )
            self.assertEqual(self.c.post("/auth/register", json=data).status_code, 400)
            post.assert_not_called()
            issued = self.c.post("/invites").json()
            self.assertNotIn(issued["code"], self.c.get("/invites").text)
            data["code"] = issued["code"]
            post.return_value.raise_for_status.return_value.json.return_value = dict(
                user={"id": student},
                access_token="a",
                refresh_token="b",
                expires_in=3600,
            )
            self.assertEqual(
                self.c.post("/auth/register", json=data).json()["role"], "student"
            )
            self.assertEqual(
                post.call_args.kwargs["json"]["data"]["yuanshu_invite"], issued["code"]
            )
            self.c.delete("/invites/" + issued["id"]).raise_for_status()
            self.assertEqual(self.c.post("/auth/register", json=data).status_code, 400)
            get.return_value.raise_for_status.return_value.json.return_value = {
                "id": student,
                "email": "alice@example.org",
            }
            for path in ("/students", "/meta", "/invites"):
                self.assertEqual(self.c.get(path).status_code, 403)
            self.assertEqual(self.c.post("/invites").status_code, 403)
            self.assertEqual(self.c.get("/learner/analytics").json()["name"], "alice")
            self.c.get("/legacy").raise_for_status()
            self.assertEqual(get.call_args.kwargs["params"]["user_id"], "eq." + student)

    def test_teacher_login(self):
        uid = str(uuid4())
        with (
            patch.dict(
                os.environ,
                MATH_DEMO="0",
                TEACHER_IDS=uid,
                SUPABASE_URL="https://example.invalid",
                SUPABASE_ANON_KEY="test",
            ),
            patch("main.httpx.post") as post,
        ):
            tokens = dict(
                user={"id": uid}, access_token="a", refresh_token="b", expires_in=3600
            )
            post.return_value.raise_for_status.return_value.json.return_value = tokens
            r = self.c.post(
                "/auth/session",
                json={"email": "test@example.invalid", "password": "test"},
            )
            self.assertEqual(r.json()["access_token"], "a")
            self.assertNotIn("user", r.json())
            r = self.c.post("/auth/session", json={"refresh_token": "b"})
            self.assertEqual(
                post.call_args.kwargs["params"]["grant_type"], "refresh_token"
            )
            self.assertEqual(r.status_code, 200)
            tokens["user"]["id"] = str(uuid4())
            self.assertEqual(
                self.c.post("/auth/session", json={"refresh_token": "b"}).json()[
                    "role"
                ],
                "student",
            )
            self.assertEqual(self.c.get("/teacher").status_code, 200)
            self.assertEqual(self.c.get("/teacher.js").status_code, 200)

    def test_pooler_uri(self):
        from storage import conninfo_to_dict, normalize_url

        for pw in ("a@b#/c?", "a%40b%23%2Fc%3F"):
            uri = f'DIRECT_URL="postgresql://postgres.ref:{pw}@example.invalid:5432/postgres?pgbouncer=true&sslmode=require"'
            cfg = conninfo_to_dict(normalize_url(uri))
            self.assertEqual(cfg["password"], "a@b#/c?")
            self.assertEqual(cfg["host"], "example.invalid")
            self.assertEqual(cfg["sslmode"], "require")

    def test_pooler_password(self):
        from storage import database_params

        with patch.dict(
            os.environ,
            SUPABASE_URL="https://example.supabase.co",
            SUPABASE_POOLER_HOST="aws-0-example.pooler.supabase.com",
        ):
            result = database_params("p@ss/#?%21")
            self.assertEqual(result["user"], "postgres.example")
            self.assertEqual(result["password"], "p@ss/#?%21")
            self.assertEqual(result["port"], "5432")
            self.assertEqual(
                database_params("postgresql://u:p@localhost/postgres")["host"],
                "localhost",
            )
            os.environ["SUPABASE_POOLER_HOST"] = "bad.example"
            with self.assertRaises(ValueError):
                database_params("test")

    def test_history(self):
        p, data = self.add(0, size=20000)
        for i in range(1, 30):
            self.add(i, size=3000)
        self.assertEqual(self.c.get(self.records).json()["total"], 30)
        self.assertEqual(len(self.c.get(self.records).json()["items"]), 20)
        s = self.summary()
        self.assertEqual(s["topics"][0]["total"], 30)
        self.assertEqual(s["errors"][0]["count"], 2)
        self.assertEqual(self.summary(start=data["day"], end=data["day"])["records"], 1)
        self.assertEqual(self.summary(ids=p.split("/")[-1])["records"], 1)
        self.assertEqual(
            self.c.get(
                self.root + "/analysis", params={"ids": str(uuid4())}
            ).status_code,
            422,
        )

    def test_modes(self):
        self.add(0)
        self.add(1)
        self.add(2, "correction")
        self.add(3, "assisted")
        self.add(4, "unknown")
        self.add(5, confirmed=False)
        s = self.summary()
        self.assertEqual(s["topics"][0]["state"], "存在困难")
        self.assertEqual(s["topics"][0]["total"], 2)
        self.assertEqual(s["excluded"], dict(unknown=1, draft=1))
        self.assertEqual(s["plan"][0]["error_days"], 2)
        for i in (6, 9, 16):
            self.add(i, "retest")
        s = self.summary()
        self.assertEqual(s["topics"][0]["state"], "稳定掌握")
        self.assertFalse(s["plan"])

    def test_save(self):
        path, data = self.add(0)
        self.assertEqual(self.c.put(path, json=data).status_code, 409)
        data.update(version=1, report=example(3))
        self.assertEqual(self.c.put(path, json=data).json()["score"]["earned"], 2)
        self.assertEqual(self.c.get(path).json()["version"], 2)
        self.assertIn("教师已确认", self.c.get(path + "/download").text)
        self.assertFalse(self.summary()["errors"])
        data["report"]["questions"][0]["rubric"][0]["earned"] = 3
        self.assertEqual(self.c.put(path, json=data).status_code, 422)

    def test_coaching(self):
        self.add(0)
        self.add(1)
        with (
            patch("main.charge"),
            patch("main.provider.ask", return_value="建议") as ask,
        ):
            r = self.c.post(self.root + "/coaching")
            self.assertEqual(r.json()["reply"], "建议")
            self.assertIn('"count": 2', ask.call_args.args[0])
            self.assertNotIn("x > -2", ask.call_args.args[0])

    def test_auth(self):
        path, _ = self.add(1)
        self.assertEqual(
            self.c.post("/admin/chat", data={"message": "hi"}).status_code, 403
        )
        self.assertEqual(self.c.get("/legacy").status_code, 403)
        self.c.headers.clear()
        self.assertEqual(self.c.get(path).status_code, 401)
        self.c.headers["Authorization"] = "Bearer another"
        with (
            patch.dict(
                os.environ,
                MATH_DEMO="0",
                SUPABASE_URL="https://example.invalid",
                SUPABASE_ANON_KEY="local",
            ),
            patch("main.httpx.get") as get,
        ):
            uid = str(uuid4())
            os.environ["TEACHER_IDS"] = uid
            get.return_value.raise_for_status.return_value.json.return_value = {
                "id": uid
            }
            self.assertEqual(self.c.get(path).status_code, 404)
            self.assertEqual(self.c.get(self.records).status_code, 404)
            self.assertEqual(self.c.get("/students").json(), [])
            self.c.get("/legacy")
            self.assertEqual(get.call_args.kwargs["params"]["user_id"], "eq." + uid)

    def test_model(self):
        b = io.BytesIO()
        Image.new("RGB", (20, 20)).save(b, "PNG")
        files = {"files": ("x.png", b.getvalue(), "image/png")}
        self.assertEqual(
            self.c.post("/grade", files={"files": ("bad.png", b"bad")}).status_code, 422
        )
        self.assertEqual(self.c.post("/grade", files=files).status_code, 403)
        uid = str(uuid4())
        with (
            patch.dict(
                os.environ,
                MATH_DEMO="0",
                SUPABASE_URL="https://example.invalid",
                SUPABASE_ANON_KEY="local",
                THIRD_BASE_URL="https://example.invalid/v1",
                THIRD_API_KEY="fake",
                THIRD_MODEL="fake",
                DAILY_LIMIT="3",
                ADMIN_IDS=uid,
                TEACHER_IDS=uid,
            ),
            patch("main.httpx.get") as get,
            patch("provider.httpx.post") as post,
        ):
            get.return_value.raise_for_status.return_value.json.return_value = {
                "id": uid
            }
            choice = {"message": {"content": json.dumps(example())}}
            post.return_value.raise_for_status.return_value.json.return_value = {
                "choices": [choice]
            }
            r = self.c.post("/grade", files=files)
            self.assertEqual(r.json()["questions"][0]["topic"], "方程与不等式")
            self.assertIn("data:image/jpeg", str(post.call_args.kwargs["json"]))
            choice["message"]["content"] = "bad"
            self.assertEqual(self.c.post("/grade", files=files).status_code, 502)
            self.assertEqual(
                self.c.post("/admin/chat", data={"message": "hi"}).json()["reply"],
                "bad",
            )
            self.assertEqual(self.c.post("/grade", files=files).status_code, 429)
