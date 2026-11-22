"""Офлайн-тесты генерации HTML-описаний Vilmed."""

import io
import json
import threading
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from sqlalchemy import create_engine, text

from scenarios.vilmed_product_desc.vilmed_product_desc_get_html import (
    run_vilmed_product_desc_get_html,
)


class VilmedGetHtmlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        with self.engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE vilmed_description_products ("
                "row_id INTEGER PRIMARY KEY, url TEXT, product_name TEXT, package TEXT, "
                "specifications TEXT, select_imp_words TEXT, desc_status TEXT, html_desc TEXT)"
            ))

    def tearDown(self) -> None:
        self.engine.dispose()

    def add_product(
        self,
        row_id: int,
        *,
        words: list[str] | None = None,
        status: str = "missing",
        package: str | None = None,
        specifications: str | None = None,
        html_desc: str | None = None,
    ) -> None:
        with self.engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO vilmed_description_products "
                "(row_id, url, product_name, package, specifications, select_imp_words, "
                "desc_status, html_desc) VALUES (:row_id, :url, :name, :package, :specifications, "
                ":words, :status, :html_desc)"
            ), {
                "row_id": row_id,
                "url": f"https://vilmed.test/product/{row_id}",
                "name": f"Товар {row_id}",
                "package": package,
                "specifications": specifications,
                "words": json.dumps(words, ensure_ascii=False) if words is not None else None,
                "status": status,
                "html_desc": html_desc,
            })

    @staticmethod
    def response(content: str) -> dict[str, object]:
        return {"choices": [{"message": {"content": content}}]}

    def test_renders_prompt_calls_model_and_saves_valid_article(self) -> None:
        self.add_product(
            1,
            words=["дерматоскоп", "насадка"],
            package="Насадка, кабель",
            specifications="Питание 2,5 В",
        )
        completion = Mock(return_value=self.response(
            '<article class="vmd-desc"><p>Описание</p></article>'
        ))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, completion_runner=completion, delay_seconds=0,
            )

        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["error_count"], 0)
        self.assertEqual(completion.call_args.kwargs, {
            "temperature": 0.1,
            "max_tokens": 15000,
            "reasoning_enabled": False,
            "timeout_seconds": 120,
        })
        prompt = completion.call_args.args[0][0]["content"]
        self.assertIn("https://vilmed.test/product/1", prompt)
        self.assertIn("Товар 1", prompt)
        self.assertIn("Комплектация товара:", prompt)
        self.assertIn("Насадка, кабель", prompt)
        self.assertIn("Характеристики товара:", prompt)
        self.assertIn("Питание 2,5 В", prompt)
        self.assertIn("дерматоскоп, насадка", prompt)
        self.assertNotIn("{{", prompt)
        with self.engine.connect() as connection:
            saved = connection.execute(text(
                "SELECT html_desc FROM vilmed_description_products WHERE row_id = 1"
            )).scalar_one()
        self.assertEqual(saved, '<article class="vmd-desc"><p>Описание</p></article>')

    def test_publishes_candidate_count_before_loading_prompt_template(self) -> None:
        self.add_product(1, words=["слово"])
        progress_updates: list[dict[str, object]] = []

        with patch(
            "scenarios.vilmed_product_desc.vilmed_product_desc_get_html.load_prompt_template",
            side_effect=FileNotFoundError,
        ), redirect_stdout(io.StringIO()):
            with self.assertRaises(FileNotFoundError):
                run_vilmed_product_desc_get_html(
                    self.engine,
                    progress_callback=lambda **updates: progress_updates.append(updates),
                )

        self.assertEqual(progress_updates[0]["total_count"], 1)
        self.assertEqual(progress_updates[0]["candidate_count"], 1)
        self.assertEqual(progress_updates[0]["processed_count"], 0)

    def test_reports_error_when_generated_html_is_not_persisted(self) -> None:
        self.add_product(1, words=["слово"])
        with self.engine.begin() as connection:
            connection.execute(text(
                "CREATE TRIGGER remove_product_before_html_update "
                "BEFORE UPDATE OF html_desc ON vilmed_description_products "
                "BEGIN DELETE FROM vilmed_description_products WHERE row_id = OLD.row_id; END"
            ))
        progress_updates: list[dict[str, object]] = []
        completion = Mock(return_value=self.response(
            '<article class="vmd-desc">Текст</article>'
        ))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine,
                completion_runner=completion,
                progress_callback=lambda **updates: progress_updates.append(updates),
                delay_seconds=0,
            )

        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["processed_count"], 1)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(progress_updates[-1]["error_count"], 1)

    def test_removes_optional_labels_when_data_is_missing(self) -> None:
        self.add_product(1, words=["слово"])
        completion = Mock(return_value=self.response(
            '<article class="vmd-desc">Текст</article>'
        ))

        with redirect_stdout(io.StringIO()):
            run_vilmed_product_desc_get_html(
                self.engine, completion_runner=completion, delay_seconds=0,
            )

        prompt = completion.call_args.args[0][0]["content"]
        self.assertNotIn("Комплектация товара:", prompt)
        self.assertNotIn("Характеристики товара:", prompt)

    def test_retries_wrong_article_wrapper_three_times_and_leaves_result_empty(self) -> None:
        self.add_product(1, words=["слово"])
        completion = Mock(return_value=self.response(
            '<div class="vmd-desc">Текст</div>'
        ))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, completion_runner=completion, delay_seconds=0,
            )

        self.assertEqual(completion.call_count, 3)
        self.assertEqual(result["error_count"], 1)
        with self.engine.connect() as connection:
            saved = connection.execute(text(
                "SELECT html_desc FROM vilmed_description_products WHERE row_id = 1"
            )).scalar_one()
        self.assertIsNone(saved)

    def test_retries_article_missing_required_closing_tag(self) -> None:
        self.add_product(1, words=["слово"])
        completion = Mock(return_value=self.response(
            '<article class="vmd-desc">Текст</div>'
        ))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, completion_runner=completion, delay_seconds=0,
            )

        self.assertEqual(completion.call_count, 3)
        self.assertEqual(result["error_count"], 1)
        with self.engine.connect() as connection:
            saved = connection.execute(text(
                "SELECT html_desc FROM vilmed_description_products WHERE row_id = 1"
            )).scalar_one()
        self.assertIsNone(saved)

    def test_selects_missing_status_with_words_and_empty_html_desc(self) -> None:
        self.add_product(1, words=["слово"])
        self.add_product(2, words=["слово"], status="ready")
        self.add_product(3, words=None)
        self.add_product(4, words=["слово"], html_desc="already written")
        self.add_product(5, words=["слово"], html_desc="")
        self.add_product(6, words=["слово"], html_desc="   ")
        completion = Mock(return_value=self.response(
            '<article class="vmd-desc">Текст</article>'
        ))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, completion_runner=completion, delay_seconds=0,
            )

        self.assertEqual(result["candidate_count"], 3)
        self.assertEqual(result["processed_count"], 3)
        self.assertEqual(completion.call_count, 3)

    def test_runs_model_requests_concurrently_with_selected_workers(self) -> None:
        self.add_product(1, words=["слово"])
        self.add_product(2, words=["слово"])
        concurrent_requests = threading.Barrier(2)

        def concurrent_completion(*_args: object, **_kwargs: object) -> dict[str, object]:
            concurrent_requests.wait(timeout=3)
            return self.response('<article class="vmd-desc">Текст</article>')

        completion = Mock(side_effect=concurrent_completion)
        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, worker_count=2, completion_runner=completion,
                delay_seconds=0,
            )

        self.assertEqual(result["candidate_count"], 2)
        self.assertEqual(result["processed_count"], 2)
        self.assertEqual(result["error_count"], 0)
        self.assertEqual(completion.call_count, 2)

    def test_refills_a_free_worker_before_slow_request_finishes(self) -> None:
        for row_id in range(1, 4):
            self.add_product(row_id, words=["слово"])
        slow_request_active = threading.Event()
        refill_event = threading.Event()
        refilled_while_slow = threading.Event()

        def completion_runner(messages: list[dict[str, str]], **_kwargs: object) -> dict[str, object]:
            prompt = messages[0]["content"]
            if "Товар 2" in prompt:
                slow_request_active.set()
                refill_event.wait(timeout=3)
                slow_request_active.clear()
            elif "Товар 3" in prompt:
                if slow_request_active.wait(timeout=3):
                    refilled_while_slow.set()
                refill_event.set()
            return self.response('<article class="vmd-desc">Текст</article>')

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, worker_count=2, completion_runner=completion_runner,
                delay_seconds=0,
            )

        self.assertEqual(result["processed_count"], 3)
        self.assertTrue(refilled_while_slow.is_set())

    def test_stops_after_six_consecutive_product_errors(self) -> None:
        for row_id in range(1, 8):
            self.add_product(row_id, words=["слово"])
        completion = Mock(return_value=self.response("не HTML"))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, completion_runner=completion, delay_seconds=0,
            )

        self.assertEqual(result["status"], "stopped")
        self.assertEqual(result["processed_count"], 6)
        self.assertEqual(result["error_count"], 6)
        self.assertEqual(completion.call_count, 18)

    def test_stop_event_prevents_processing_next_product(self) -> None:
        self.add_product(1, words=["слово"])
        self.add_product(2, words=["слово"])
        stop_event = threading.Event()
        completion = Mock(side_effect=lambda *_args, **_kwargs: (
            stop_event.set() or self.response(
                '<article class="vmd-desc">Текст</article>'
            )
        ))

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_get_html(
                self.engine, stop_event=stop_event, completion_runner=completion,
                delay_seconds=0,
            )

        self.assertEqual(result["status"], "stopped")
        self.assertEqual(result["processed_count"], 1)
        self.assertEqual(completion.call_count, 1)


if __name__ == "__main__":
    unittest.main()
