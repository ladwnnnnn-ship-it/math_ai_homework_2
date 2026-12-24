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
