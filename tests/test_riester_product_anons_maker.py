"""Офлайн-проверки проектного сценария riester.su."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.riester import run_riester_product_anons_maker
from scenarios.riester.riester_product_anons_maker import RIESTER_SITE_CONFIG
from scenarios.product_anons_maker import ProductAnonsResult


class RiesterProductAnonsMakerTests(unittest.TestCase):
    def test_runs_universal_scenario_with_riester_site_config(self) -> None:
        result = ProductAnonsResult("Категория", {}, "структура", "слова", "ответ")

        with patch(
            "scenarios.riester.riester_product_anons_maker.run_product_anons_maker",
            return_value=result,
        ) as engine:
            got = run_riester_product_anons_maker(
                "https://riester.su/catalog/example/",
                "ключевая фраза",
                search_engine="google",
                location_code=213,
                model="model",
                temperature=0.5,
                max_tokens=512,
                provider_id="prov",
            )

        self.assertIs(got, result)
        engine.assert_called_once()
        positional, options = engine.call_args
        self.assertEqual(positional, ("https://riester.su/catalog/example/", "ключевая фраза"))
        self.assertEqual(options["search_engine"], "google")
        self.assertEqual(options["location_code"], 213)
        self.assertEqual(options["model"], "model")
        self.assertEqual(options["temperature"], 0.5)
        self.assertEqual(options["max_tokens"], 512)
        self.assertEqual(options["provider_id"], "prov")
        self.assertIs(options["site_config"], RIESTER_SITE_CONFIG)
        self.assertEqual(RIESTER_SITE_CONFIG["domain"], "riester.su")
        self.assertIsNone(options["stop_event"])
        self.assertIsNone(options["progress_callback"])


if __name__ == "__main__":
    unittest.main()
