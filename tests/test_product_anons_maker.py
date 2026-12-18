"""Офлайн-проверки генерации анонсов и повторов модели."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from modules.openai_api.retry import chat_completion_with_retries
from scenarios.product_anons_maker import product_anons_maker as scenario


class ProductAnonsMakerRetryTests(unittest.TestCase):
    def test_invalid_specification_response_is_retried_without_restarting_scenario(self) -> None:
        category_url = "https://almamed.su/category/example/"
        product_url = "https://almamed.su/product/example/"
        category_html = (
            '<h1 class="title_h1 category-name">Категория</h1>'
            '<ul class="product-list"><li itemtype="https://schema.org/Product">'
            '<span itemprop="name"><a href="/product/example/">Товар тестовый</a></span>'
            '</li></ul>'
        )
        product_html = (
            '<h1><span itemprop="name">Товар тестовый</span></h1>'
            '<div id="page-content"><input name="product_id" value="42">Описание</div>'
        )
        model_responses = [
            "монитор медицинский",
            "ответ не по формату",
            '<h4 class="product_name">Товар тестовый</h4>'
            '<span class="product_id">42</span>'
            '<ul class="product_desc"><li>Характеристика</li></ul>',
            "Вес, размер",
            '<h4 class="product_name">Товар тестовый</h4>'
            '<span class="product_id">42</span>'
            '<ul class="product_desc"><li>Компактный монитор</li></ul>',
        ]
        completion_runner = Mock(side_effect=[
            {"choices": [{"message": {"content": content}}]}
            for content in model_responses
        ])

        def retry_with_mock(messages: object, **options: object) -> str:
            options.setdefault('initial_delay_seconds', 0)
            return chat_completion_with_retries(
                messages,  # type: ignore[arg-type]
                completion_runner=completion_runner,
                **options,
            )  # type: ignore[return-value]

        prompts = {
            scenario.SPECIFICATIONS_PROMPT: "{{product_name}} {{product_id}} {{product_html}}",
            scenario.STRUCTURE_PROMPT: "{{category_name}} {{products_list}}",
            scenario.IMPORTANT_WORDS_PROMPT: "{{category_name}} {{words_list}}",
            scenario.FINAL_PROMPT: "{{category_name}} {{products_list}} {{structure}} {{important_words}}",
        }
        with patch.object(scenario, "_request_page", side_effect=lambda url: (
            category_html if url == category_url else product_html
        )), patch.object(scenario, "load_prompt_template", side_effect=prompts.__getitem__), \
                patch.object(scenario, "run_relevance_from_serp", return_value=object()), \
                patch.object(scenario, "build_tlp_main_forms", return_value=[("слово", "", "", "", "", "5 sites")]), \
                patch('modules.openai_api.completion_options.chat_completion_with_retries', side_effect=retry_with_mock), \
                redirect_stdout(StringIO()):
            result = scenario.run_product_anons_maker(
                category_url,
                "ключевая фраза",
                location_code=213,
            )

        self.assertEqual(completion_runner.call_count, 5)
        self.assertEqual(result.category_name, "Категория")
        self.assertIn("<ul class=\"product_desc\"><li>Компактный монитор</li></ul>", result.answer)
        prompt_contents = [call.args[0][0]["content"] for call in completion_runner.call_args_list]
        self.assertIn("слово", prompt_contents[0])
        self.assertEqual(prompt_contents[1], prompt_contents[2])
        self.assertIn("Категория", prompt_contents[3])


if __name__ == "__main__":
    unittest.main()
