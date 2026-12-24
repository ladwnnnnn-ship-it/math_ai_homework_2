import json
import unittest
from unittest.mock import patch

import httpx
import provider
from fastapi import HTTPException


def response(content, status=200):
    return httpx.Response(
        status,
        content=content,
        request=httpx.Request("POST", "https://example.invalid"),
    )


class ProviderTests(unittest.TestCase):
    def test_url(self):
        full = "https://example.invalid/v1/chat/completions"
        for base in (full, full + "/", "https://example.invalid/v1/"):
            self.assertEqual(provider.completion_url(base), full)

    @patch.dict(
        "os.environ",
        THIRD_API_KEY="dummy",
        THIRD_BASE_URL="https://example.invalid",
        THIRD_MODEL="dummy",
    )
    @patch("provider.httpx.post")
    def test_bare_host_single_post(self, post):
        post.side_effect = [
            response('{"choices":[{"message":{"content":"ok"}}]}'),
        ]
        self.assertEqual(provider.ask("hello", [], False), "ok")
        post.assert_called_once()
        self.assertEqual(
            post.call_args.args[0], "https://example.invalid/v1/chat/completions"
        )

    def test_stream(self):
        body = 'data: {"choices":[{"delta":{"content":"yes"}}]}\n\n'
        with self.assertRaises(HTTPException):
            provider.read_choice(response(body))
        body += (
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]'
        )
        self.assertEqual(
            provider.read_choice(response(body))["message"]["content"], "yes"
        )

    def test_html(self):
        with self.assertRaises(HTTPException) as err:
            provider.read_choice(response("<html>private</html>"))
        self.assertNotIn("private", err.exception.detail)

    def test_truncation_then_split_and_restore_order(self):
        def call(prompt, parts, mode):
            if mode == "full":
                raise provider.Truncated()
            if mode == "index":
                return provider.Index(
                    title="测试", numbers=[str(i) for i in range(1, 9)]
                )
            ids = json.loads(prompt.split("：")[-1])
            if len(ids) > 3:
                raise provider.Truncated()
            return provider.Report(
                title="批次",
                questions=[
                    provider.Question(
                        number=n,
                        problem="x",
                        work="",
                        solution="x",
                        topic="其他",
                        status="blank",
                    )
                    for n in reversed(ids)
                ],
            )

        with patch("provider._call", side_effect=call):
            report = provider.ask("grade", [])
        self.assertEqual([q.number for q in report.questions], list("12345678"))

    def test_missing_number_not_saved(self):
        index = provider.Index(title="测试", numbers=["1", "2"])
        incomplete = provider.Report(
            title="测试",
            questions=[
                provider.Question(
                    number="1",
                    problem="x",
                    work="",
                    solution="x",
                    topic="其他",
                    status="blank",
                )
            ],
        )
        with patch(
            "provider._call", side_effect=[index, incomplete, incomplete, incomplete]
        ):
            with self.assertRaises(HTTPException):
                provider.ask("grade", [])

    @patch.dict(
        "os.environ",
        THIRD_API_KEY="dummy",
        THIRD_BASE_URL="https://example.invalid",
        THIRD_MODEL="dummy",
    )
    @patch("provider.httpx.post")
    def test_supported_limit_fallback(self, post):
        post.side_effect = [
            response("max_tokens", 400),
            response(
                '{"choices":[{"message":{"content":"x"},"finish_reason":"length"}]}'
            ),
        ]
        with self.assertRaises(provider.Truncated):
            provider._call("grade", [], "full")
        self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 16000)

    def test_unanswered_exam_with_printed_points(self):
        q = dict(
            number=1,
            problem="计算行列式",
            solution="答案为 3",
            status="blank",
            topic="行列式",
            related=["三阶行列式"],
            error_type="待确认",
            rubric=[dict(criterion="填空", earned=0, possible=3)],
        )
        r = provider.parse_report(dict(title="试卷", questions=[q]))
        self.assertEqual(r.questions[0].solution, "答案为 3")
        self.assertEqual(r.questions[0].work, "")
        self.assertEqual(r.questions[0].rubric, [])
        self.assertEqual(r.questions[0].topic, "行列式")
        self.assertEqual(r.questions[0].error_type, "")
        self.assertEqual(r.questions[0].related, [])
        with self.assertRaises(provider.ValidationError):
            provider.parse_report(
                dict(title="试卷", questions=[dict(q, status="wrong")])
            )
