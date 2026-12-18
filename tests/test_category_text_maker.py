"""Офлайн-проверки генерации основного текста и валидации ответов модели."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from modules.openai_api.retry import chat_completion_with_retries
from scenarios.category_text_maker import category_text_maker as scenario


class CategoryTextMakerTests(unittest.TestCase):
    def test_runs_stages_and_validates_responses(self) -> None:
        category_url = "https://almamed.su/category/example/"
        category_html = '<h1 class="title_h1 category-name">Категория</h1>'
        model_responses = [
            "пояснение\n<h4 class=\"category_name\">Категория</h4>"
            "<h5>Краткий SEO-анализ</h5><p class=\"category_seo_brief\">Анализ</p>"
            "<h5>LSI слова</h5><span class=\"category_lsi_words\">слова</span>"
            "<h5>Структура текста</h5><ul class=\"category_text_structure\"><li>Пункт</li></ul>"
            "\nконец",
            "<h5>Важные слова</h5><span>слово1, слово2</span> хвост",
            "мусор\n<h2>Заголовок</h2><p>Текст</p>\n```",
        ]
        prompts = {
            scenario.STEP_1_PROMPT: "{{category_name}}",
            scenario.STEP_2_PROMPT: "{{category_name}} {{analyzer_words_list}}",
            scenario.STEP_3_PROMPT: "{{prompt_result_step_1}} {{prompt_result_step_2}}",
        }
        tlp_row = ["слово", 0, 0, 0, 0, "5 site.ru", 0, 0, 0, 1, 0, 0, 0]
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

        with patch.object(scenario, "_request_page", return_value=category_html), \
                patch.object(scenario, "load_prompt_template", side_effect=prompts.__getitem__), \
                patch.object(scenario, "run_relevance_from_serp", return_value=object()), \
                patch.object(scenario, "build_tlp_main_forms", return_value=[tlp_row]), \
                patch('modules.openai_api.completion_options.chat_completion_with_retries', side_effect=retry_with_mock), \
                patch.object(scenario, "_sleep_between_iterations"), \
                redirect_stdout(StringIO()):
            result = scenario.run_category_text_maker(category_url, "ключевая фраза", location_code=213)

        self.assertEqual(result.category_name, "Категория")
        self.assertEqual(result.analyzer_words, ("слово",))
        self.assertTrue(result.prompt_result_step_1.startswith('<h4 class="category_name">'))
        self.assertTrue(result.prompt_result_step_1.endswith('</ul>'))
        self.assertTrue(result.prompt_result_step_2.startswith('<h5>'))
        self.assertTrue(result.prompt_result_step_2.endswith('</span>'))
        self.assertTrue(result.answer.startswith('<h2>'))

    def test_step_1_validator_rejects_missing_marker(self) -> None:
        with self.assertRaises(ValueError), redirect_stdout(StringIO()):
            scenario._extract_step_1("нет нужной конструкции")

    def test_step_3_validator_trims_text_around_html(self) -> None:
        fragment = scenario._extract_step_3("до\n<h2>Заголовок</h2><p>Абзац</p>\nпосле")
        self.assertEqual(fragment, "<h2>Заголовок</h2><p>Абзац</p>")


if __name__ == "__main__":
    unittest.main()
