"""Офлайн-проверки ограниченных повторов запросов к модели."""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

import requests

from modules.openai_api import (
    OpenAIAPIError,
    OpenAITransientAPIError,
    chat_completion_with_retries,
)


def response(content: str) -> dict[str, object]:
    return {"choices": [{"message": {"content": content}}]}


class ChatCompletionRetryTests(unittest.TestCase):
    def test_retries_rejected_response_then_returns_validated_value(self) -> None:
        runner = Mock(side_effect=[response("bad"), response("good")])

        def validate(content: str) -> str:
            if content != "good":
                raise ValueError("Неверный формат")
            return content.upper()

        with patch("modules.openai_api.retry.time.sleep") as sleep:
            result = chat_completion_with_retries(
                [{"role": "user", "content": "request"}],
                completion_runner=runner,
                response_validator=validate,
                initial_delay_seconds=2,
                max_delay_seconds=8,
            )

        self.assertEqual(result, "GOOD")
        self.assertEqual(runner.call_count, 2)
        sleep.assert_called_once_with(2.0)

    def test_retries_transient_api_error_then_succeeds(self) -> None:
        runner = Mock(side_effect=[OpenAITransientAPIError("temporary"), response("ok")])
        with patch("modules.openai_api.retry.time.sleep") as sleep:
            result = chat_completion_with_retries(
                [{"role": "user", "content": "request"}],
                completion_runner=runner,
                initial_delay_seconds=1,
                max_delay_seconds=4,
            )

        self.assertEqual(result, "ok")
        self.assertEqual(runner.call_count, 2)
        sleep.assert_called_once_with(1.0)

    def test_does_not_retry_permanent_api_error(self) -> None:
        runner = Mock(side_effect=OpenAIAPIError("permanent"))
        with patch("modules.openai_api.retry.time.sleep") as sleep:
            with self.assertRaises(OpenAIAPIError):
                chat_completion_with_retries(
                    [{"role": "user", "content": "request"}],
                    completion_runner=runner,
                )

        runner.assert_called_once()
        sleep.assert_not_called()

    def test_honors_provider_retry_after(self) -> None:
        runner = Mock(side_effect=[
            OpenAITransientAPIError("rate limited", retry_after_seconds=3),
            response("ok"),
        ])
        with patch("modules.openai_api.retry.time.sleep") as sleep:
            result = chat_completion_with_retries(
                [{"role": "user", "content": "request"}],
                completion_runner=runner,
                initial_delay_seconds=1,
                max_delay_seconds=2,
            )

        self.assertEqual(result, "ok")
        sleep.assert_called_once_with(3.0)

    def test_stops_after_attempt_limit_with_exponential_delays(self) -> None:
        runner = Mock(return_value=response("invalid"))
        with patch("modules.openai_api.retry.time.sleep") as sleep:
            with self.assertRaises(ValueError):
                chat_completion_with_retries(
                    [{"role": "user", "content": "request"}],
                    completion_runner=runner,
                    response_validator=lambda _content: (_ for _ in ()).throw(ValueError("invalid")),
                    max_attempts=3,
                    initial_delay_seconds=1,
                    max_delay_seconds=8,
                )

        self.assertEqual(runner.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1.0, 2.0])

    def test_http_503_is_classified_as_transient(self) -> None:
        response_object = Mock(status_code=503)
        response_object.raise_for_status.side_effect = requests.HTTPError(response=response_object)
        environment = {"OPENAI_API_KEY": "test-key", "OPENAI_MODEL": "test-model"}
        with patch.dict("os.environ", environment, clear=True), \
                patch("modules.openai_api.service.requests.post", return_value=response_object), \
                patch("builtins.print"):
            from modules.openai_api import chat_completion

            with self.assertRaises(OpenAITransientAPIError):
                chat_completion([{"role": "user", "content": "request"}])


if __name__ == "__main__":
    unittest.main()
