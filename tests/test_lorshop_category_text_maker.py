"""Офлайн-проверки проектного сценария основного текста lorshop.ru."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from scenarios.lorshop import run_lorshop_category_text_maker
from scenarios.lorshop.lorshop_category_text_maker import LORSHOP_CATEGORY_TEXT_SITE_CONFIG
from scenarios.category_text_maker import CategoryTextResult


class LorshopCategoryTextMakerTests(unittest.TestCase):
    def test_runs_universal_scenario_with_lorshop_site_config(self) -> None:
        result = CategoryTextResult("Категория", ("слово",), "шаг1", "шаг2", "ответ")

        with patch(
            "scenarios.lorshop.lorshop_category_text_maker.run_category_text_maker",
            return_value=result,
        ) as engine:
            got = run_lorshop_category_text_maker(
                "https://lorshop.ru/catalog/example/",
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
        self.assertEqual(positional, ("https://lorshop.ru/catalog/example/", "ключевая фраза"))
        self.assertEqual(options["search_engine"], "google")
        self.assertEqual(options["location_code"], 213)
        self.assertEqual(options["model"], "model")
        self.assertEqual(options["temperature"], 0.5)
        self.assertEqual(options["max_tokens"], 512)
        self.assertEqual(options["provider_id"], "prov")
        self.assertIs(options["site_config"], LORSHOP_CATEGORY_TEXT_SITE_CONFIG)
        self.assertEqual(LORSHOP_CATEGORY_TEXT_SITE_CONFIG["domain"], "lorshop.ru")
        self.assertIsNone(options["stop_event"])
        self.assertIsNone(options["progress_callback"])


if __name__ == "__main__":
    unittest.main()
