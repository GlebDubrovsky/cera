"""Offline tests for the relevance-analysis SERP scenario and route."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from api.routers import relevance_analyzer as web
from scenarios.relevance_from_serp import (
    RelevanceSERPError,
    RelevanceSERPInputError,
    run_relevance_from_serp,
)


def make_serp_results(urls: list[str]) -> list[dict[str, object]]:
    return [{"phrase": "пример", "results": [{"url": url} for url in urls], "error": None}]


class RelevanceFromSERPTests(unittest.TestCase):
    def test_yandex_serp_filters_aggregators_target_duplicates_and_bad_urls(self) -> None:
        urls = [
            "https://main.example/page",
            "https://shop.ozon.ru/product/1",
            "https://one.example/page",
            "https://one.example/page#fragment",
            "ftp://invalid.example/page",
            "https://two.example/page",
            "https://three.example/page",
            "https://four.example/page",
            "https://five.example/page",
            "https://six.example/page",
        ]
        result = SimpleNamespace(name="analysis")
        config = {"link": "https://main.example/page", "phrase": "пример запроса", "separator": 4}

        with patch("scenarios.relevance_from_serp.run_module", return_value=make_serp_results(urls)) as run_serp, \
                patch("scenarios.relevance_from_serp.run_analysis", return_value=result) as run_analysis, \
                redirect_stdout(StringIO()):
            actual = run_relevance_from_serp(
                config, search_engine="yandex", location_code=225, top_n=10,
            )

        self.assertIs(actual, result)
        run_serp.assert_called_once_with("serp", ["пример запроса"], top_n=10, location_code=225)
        analyzer_config = run_analysis.call_args.args[0]
        self.assertEqual(analyzer_config["sites"], [
            "https://one.example/page", "https://two.example/page", "https://three.example/page",
            "https://four.example/page", "https://five.example/page", "https://six.example/page",
        ])
        self.assertEqual(analyzer_config["separator"], 4)

    def test_google_serp_continues_with_five_competitors_from_partial_results(self) -> None:
        result = SimpleNamespace(name="analysis")
        config = {"link": "https://main.example/", "phrase": "фраза"}
        urls = [f"https://shop-{index}.example/" for index in range(5)]
        serp_results = make_serp_results(urls)
        serp_results[0]["error"] = "частичный ответ"

        with patch("scenarios.relevance_from_serp.run_module", return_value=serp_results) as run_serp, \
                patch("scenarios.relevance_from_serp.run_analysis", return_value=result) as run_analysis, \
                redirect_stdout(StringIO()):
            actual = run_relevance_from_serp(
                config, search_engine="google", location_code=2643, top_n=20,
            )

        self.assertIs(actual, result)
        run_serp.assert_called_once_with("google_serp", ["фраза"], top_n=20, location_code=2643)
        self.assertEqual(len(run_analysis.call_args.args[0]["sites"]), 5)

    def test_rejects_four_competitors_without_running_analyzer(self) -> None:
        config = {"link": "https://main.example/", "phrase": "фраза"}
        with patch("scenarios.relevance_from_serp.run_module", return_value=make_serp_results([
            f"https://shop-{index}.example/" for index in range(4)
        ])), patch("scenarios.relevance_from_serp.run_analysis") as run_analysis, redirect_stdout(StringIO()):
            with self.assertRaisesRegex(RelevanceSERPError, "не менее 5"):
                run_relevance_from_serp(config, search_engine="yandex", location_code=225)
        run_analysis.assert_not_called()

    def test_rejects_invalid_search_settings_before_serp_call(self) -> None:
        config = {"link": "https://main.example/", "phrase": "фраза"}
        with patch("scenarios.relevance_from_serp.run_module") as run_serp:
            with self.assertRaises(RelevanceSERPInputError):
                run_relevance_from_serp(config, search_engine="bing", location_code=225)
            with self.assertRaises(RelevanceSERPInputError):
                run_relevance_from_serp(config, search_engine="google", location_code=225)
            with self.assertRaises(RelevanceSERPInputError):
                run_relevance_from_serp(config, search_engine="yandex", location_code=225, top_n=40)
        run_serp.assert_not_called()


class RelevanceFromSERPRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_submit_serp_passes_selected_options_and_returns_download_link(self) -> None:
        request_id = "123e4567-e89b-12d3-a456-426614174000"
        with patch("api.routers.relevance_analyzer.run_with_log_capture", return_value=request_id) as run_logged:
            response = await web.submit_serp_analysis(
                link="https://main.example/", phrase="фраза", search_engine="google",
                location_code="2643", top_n=30, separator=5, conjunctions=True, log_id="",
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(f"/download/relevance-analyzer/{request_id}", response.body.decode())
        self.assertEqual(run_logged.call_args.args[1], web._run_serp_job)
        self.assertEqual(run_logged.call_args.args[2], {
            "link": "https://main.example/", "phrase": "фраза", "separator": 5, "conjunctions": True,
        })
        self.assertEqual(run_logged.call_args.args[3:], ("google", 2643, 30))

    async def test_submit_serp_rejects_missing_region(self) -> None:
        response = await web.submit_serp_analysis(
            link="https://main.example/", phrase="фраза", location_code="", log_id="",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Выбери регион", response.body.decode())


if __name__ == "__main__":
    unittest.main()
