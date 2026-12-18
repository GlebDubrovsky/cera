"""Офлайн-проверки сценария построения структуры сайта (canvas + таблица)."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import Mock, patch

from modules.openai_api.retry import chat_completion_with_retries
from scenarios.canvas_structure import canvas_structure as scenario


class CanvasStructureTests(unittest.TestCase):
    def test_extract_breadcrumbs_trims_text_around_list(self) -> None:
        fragment = scenario._extract_breadcrumbs(
            'пояснение\n<ul class="breadcrumbs"><li>Главная</li></ul>\nхвост'
        )
        self.assertTrue(fragment.startswith('<ul class="breadcrumbs">'))
        self.assertTrue(fragment.endswith('</ul>'))

    def test_extract_breadcrumbs_rejects_missing_marker(self) -> None:
        with self.assertRaises(ValueError), redirect_stdout(StringIO()):
            scenario._extract_breadcrumbs('нет нужной конструкции')

    def test_parse_breadcrumbs_returns_items(self) -> None:
        items = scenario._parse_breadcrumbs(
            '<ul class="breadcrumbs"><li>Главная</li><li>Каталог</li><li>Товар</li></ul>'
        )
        self.assertEqual(items, ('Главная', 'Каталог', 'Товар'))

    def test_build_outputs_builds_rows_and_canvas(self) -> None:
        page = scenario.PageBreadcrumbs(
            address='https://example.com/page',
            breadcrumbs=('Главная', 'Каталог', 'Товар'),
            h1='Товар',
        )
        rows, canvas = scenario._build_outputs((page,))
        self.assertEqual(rows[0], ['Address', 'H1', 'Breadcrumbs'])
        self.assertEqual(rows[1], ['https://example.com/page', 'Товар', 'Главная ^ Каталог ^ Товар'])
        self.assertEqual(len(canvas['nodes']), 1)
        self.assertEqual(canvas['nodes'][0]['text'], '## Товар')
        self.assertEqual(canvas['edges'], [])

    def test_runs_pages_and_builds_result(self) -> None:
        model_responses = [
            'мусор\n<ul class="breadcrumbs"><li>Главная</li><li>Каталог</li><li>Товар</li></ul>\nконец',
        ]
        completion_runner = Mock(side_effect=[
            {'choices': [{'message': {'content': content}}]} for content in model_responses
        ])

        def retry_with_mock(messages: object, **options: object) -> str:
            options.setdefault('initial_delay_seconds', 0)
            return chat_completion_with_retries(
                messages,  # type: ignore[arg-type]
                completion_runner=completion_runner,
                **options,
            )  # type: ignore[return-value]

        with patch.object(scenario, 'capture_page_screenshot_base64', return_value='data:image/png;base64,AAAA'), \
                patch.object(scenario, 'load_prompt_template', return_value='найди хлебные крошки'), \
                patch('modules.openai_api.completion_options.chat_completion_with_retries', side_effect=retry_with_mock), \
                patch.object(scenario, '_sleep_between_iterations'), \
                redirect_stdout(StringIO()):
            result = scenario.run_canvas_structure(
                ['https://example.com/page'], provider_id='test', model='test',
            )

        self.assertEqual(len(result.pages), 1)
        self.assertEqual(result.pages[0].breadcrumbs, ('Главная', 'Каталог', 'Товар'))
        self.assertEqual(result.pages[0].h1, 'Товар')
        self.assertEqual(result.rows[1][2], 'Главная ^ Каталог ^ Товар')


if __name__ == '__main__':
    unittest.main()
