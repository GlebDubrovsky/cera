"""Офлайн-тесты построчной проверки URL товаров Vilmed."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock

from sqlalchemy import create_engine, text

from scenarios.vilmed_product_desc.vilmed_product_desc_check_links import (
    run_vilmed_product_desc_check_links,
)


class FakeResponse:
    """Минимальный HTTP-ответ для тестов без реальных сетевых запросов."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        self.closed = False

    def close(self) -> None:
        self.closed = True


class VilmedCheckLinksTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite+pysqlite:///:memory:")
        with self.engine.begin() as connection:
            connection.execute(text(
                "CREATE TABLE vilmed_description_products ("
                "row_id INTEGER PRIMARY KEY, url TEXT, url_status TEXT)"
            ))

    def tearDown(self) -> None:
        self.engine.dispose()

    def add_rows(self, statuses: list[str | None]) -> None:
        with self.engine.begin() as connection:
            for row_id, status in enumerate(statuses, start=1):
                connection.execute(text(
                    "INSERT INTO vilmed_description_products (row_id, url, url_status) "
                    "VALUES (:row_id, :url, :url_status)"
                ), {
                    "row_id": row_id,
                    "url": f"https://vilmed.test/product/{row_id}",
                    "url_status": status,
                })

    def read_statuses(self) -> list[str | None]:
        with self.engine.connect() as connection:
            return list(connection.execute(text(
                "SELECT url_status FROM vilmed_description_products ORDER BY row_id"
            )).scalars())

    def test_all_mode_checks_every_row_and_saves_http_codes(self) -> None:
        self.add_rows(["200", "404", None])
        responses = [FakeResponse(200), FakeResponse(500), FakeResponse(302)]
        checker = Mock()
        checker.check_url.side_effect = responses
        checker_factory = Mock(return_value=checker)

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_check_links(
                self.engine,
                mode="all",
                timeout_seconds=8,
                attempts=2,
                pause_seconds=0,
                checker_factory=checker_factory,
            )

        self.assertEqual(result["candidate_count"], 3)
        self.assertEqual(result["processed_count"], 3)
        self.assertEqual(result["error_count"], 2)
        self.assertEqual(self.read_statuses(), ["200", "500", "302"])
        self.assertEqual(checker.check_url.call_count, 3)
        self.assertTrue(all(response.closed for response in responses))
        checker_factory.assert_called_once_with(
            timeout_seconds=8, attempts=2, pause_seconds=0,
        )

    def test_errors_mode_rechecks_only_received_non_2xx_codes(self) -> None:
        self.add_rows(["200", "404", "ERROR", None, ""])
        checker = Mock()
        checker.check_url.return_value = FakeResponse(204)
        progress = Mock()

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_check_links(
                self.engine,
                mode="errors",
                pause_seconds=0,
                checker_factory=Mock(return_value=checker),
                progress_callback=progress,
            )

        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual(result["processed_count"], 1)
        self.assertEqual(result["error_count"], 0)
        self.assertEqual(self.read_statuses(), ["200", "204", "ERROR", None, ""])
        self.assertEqual(checker.check_url.call_count, 1)
        self.assertEqual(progress.call_args.kwargs["processed_count"], 1)

    def test_empty_mode_rechecks_only_rows_without_http_codes(self) -> None:
        self.add_rows(["200", "404", "ERROR", None, "", "204"])
        checker = Mock()
        checker.check_url.side_effect = [FakeResponse(200), FakeResponse(503), FakeResponse(204)]

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_check_links(
                self.engine,
                mode="empty",
                pause_seconds=0,
                checker_factory=Mock(return_value=checker),
            )

        self.assertEqual(result["candidate_count"], 3)
        self.assertEqual(result["processed_count"], 3)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(self.read_statuses(), ["200", "404", "200", "503", "204", "204"])
        self.assertEqual(checker.check_url.call_count, 3)

    def test_request_failure_is_saved_as_error_and_reported(self) -> None:
        self.add_rows(["200"])
        checker = Mock()
        checker.check_url.side_effect = TimeoutError()

        with redirect_stdout(io.StringIO()):
            result = run_vilmed_product_desc_check_links(
                self.engine,
                pause_seconds=0,
                checker_factory=Mock(return_value=checker),
            )

        self.assertEqual(result["error_count"], 1)
        self.assertEqual(self.read_statuses(), ["ERROR"])


if __name__ == "__main__":
    unittest.main()
