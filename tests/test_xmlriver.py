"""Offline tests for XMLRiver input, dispatch, route output, and XLSX files."""

from __future__ import annotations

import re
import tempfile
import unittest
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import BackgroundTasks, HTTPException
from openpyxl import Workbook, load_workbook

from api.routers import xmlriver as web
from modules.xmlriver.export import append_frequency_values_xlsx, write_results_xlsx
from modules.xmlriver.registry import ModuleSpec
from modules.xmlriver.service import run_module
from modules.xmlriver.xmlriver_frequency import fetch_frequencies
from modules.xmlriver.xmlriver_google_serp import fetch_google_search_results
from shared.phrase_import import PhraseInputError, parse_phrases


def make_phrase_xlsx() -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(["other", "phrase"])
    worksheet.append(["ignored", "первая фраза"])
    worksheet.append(["ignored", "вторая фраза"])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


class PhraseInputTests(unittest.TestCase):
    def test_parses_textarea_by_nonempty_lines(self) -> None:
        self.assertEqual(parse_phrases(" первая фраза \n\nвторая фраза "), ["первая фраза", "вторая фраза"])

    def test_parses_xlsx_phrase_column_not_only_first_column(self) -> None:
        phrases = parse_phrases(None, "input.xlsx", make_phrase_xlsx())
        self.assertEqual(phrases, ["первая фраза", "вторая фраза"])

    def test_rejects_both_input_sources(self) -> None:
        with self.assertRaises(PhraseInputError):
            parse_phrases("фраза", "input.xlsx", make_phrase_xlsx())

    def test_rejects_xlsx_without_phrase_header(self) -> None:
        workbook = Workbook()
        workbook.active.append(["keyword"])
        output = BytesIO()
        workbook.save(output)
        workbook.close()
        with self.assertRaisesRegex(PhraseInputError, "phrase"):
            parse_phrases(None, "input.xlsx", output.getvalue())


class ModuleServiceTests(unittest.TestCase):
    def test_dispatch_uses_registered_callable_and_emits_stage_logs(self) -> None:
        module_function = Mock(return_value=[{"phrase": "пример", "total_value": 12, "error": None}])
        module_spec = ModuleSpec("frequency", "Сбор частот", module_function, {})
        output = StringIO()
        with patch("modules.xmlriver.service.get_module", return_value=module_spec), \
                patch("modules.xmlriver.service.XMLRIVER_USER", "configured-user"), \
                patch("modules.xmlriver.service.XMLRIVER_KEY", "configured-key"), \
                redirect_stdout(output):
            results = run_module("frequency", ["пример"])
        self.assertEqual(results[0]["total_value"], 12)
        self.assertIn("[XMLRIVER][FREQUENCY][START]", output.getvalue())
        self.assertIn("[XMLRIVER][FREQUENCY][SUCCESS]", output.getvalue())
        module_function.assert_called_once_with(
            ["пример"], user_id="configured-user", api_key="configured-key", settings={}
        )

    def test_rejects_empty_phrase_before_module_call(self) -> None:
        with patch("modules.xmlriver.service.get_module") as get_module:
            with self.assertRaisesRegex(ValueError, "непустые строки"):
                run_module("frequency", [""])
        get_module.assert_called_once_with("frequency")

    def test_serp_defaults_to_top_twenty_and_account_settings(self) -> None:
        module_function = Mock(return_value=[{"phrase": "поиск", "results": [], "error": None}])
        module_spec = ModuleSpec("serp", "ТОП Yandex", module_function, {})
        with patch("modules.xmlriver.service.get_module", return_value=module_spec), \
                patch("modules.xmlriver.service.XMLRIVER_USER", "configured-user"), \
                patch("modules.xmlriver.service.XMLRIVER_KEY", "configured-key"), \
                redirect_stdout(StringIO()):
            results = run_module("serp", ["поиск"])

        self.assertEqual(results[0]["phrase"], "поиск")
        module_function.assert_called_once_with(
            ["поиск"], user_id="configured-user", api_key="configured-key",
            settings={}, top_n=20,
        )

    def test_detailed_settings_and_location_map_to_provider_parameters(self) -> None:
        cases = (
            ("frequency", {"device": ["desktop", "phone"]}, 225,
             {"device": "desktop,phone", "regions": "225"}),
            ("popular", {"device": ["tablet"]}, 225,
             {"device": "tablet", "regions": "225"}),
            ("serp", {"device": "mobile", "os": "android", "filter": "1"}, 225,
             {"device": "mobile", "os": "android", "filter": "1", "lr": "225", "top_n": 20}),
            ("google_serp", {"lr": "RU", "device": "mobile", "os": "ios", "nfpr": "1"}, 2643,
             {"lr": "RU", "device": "mobile", "os": "ios", "nfpr": "1", "loc": "2643", "country": "2643", "top_n": 10}),
        )
        for module_id, settings, location_code, expected in cases:
            with self.subTest(module_id=module_id):
                module_function = Mock(return_value=[])
                module_spec = ModuleSpec(module_id, module_id, module_function, {})
                with patch("modules.xmlriver.service.get_module", return_value=module_spec), \
                        patch("modules.xmlriver.service.XMLRIVER_USER", "configured-user"), \
                        patch("modules.xmlriver.service.XMLRIVER_KEY", "configured-key"), \
                        redirect_stdout(StringIO()):
                    run_module(module_id, ["query"], settings=settings, location_code=location_code)
                actual = module_function.call_args.kwargs["settings"].copy()
                if module_id in {"serp", "google_serp"}:
                    self.assertEqual(module_function.call_args.kwargs["top_n"], expected.pop("top_n"))
                self.assertEqual(actual, expected)

    def test_rejects_unknown_settings_and_non_russian_location_codes(self) -> None:
        module_spec = ModuleSpec("serp", "ТОП Yandex", Mock(), {})
        with patch("modules.xmlriver.service.get_module", return_value=module_spec), \
                patch("modules.xmlriver.service.XMLRIVER_USER", "configured-user"), \
                patch("modules.xmlriver.service.XMLRIVER_KEY", "configured-key"), \
                redirect_stdout(StringIO()):
            with self.assertRaisesRegex(ValueError, "неподдерживаемый параметр"):
                run_module("serp", ["query"], settings={"regions": "225"})
            with self.assertRaisesRegex(ValueError, "справочнике России"):
                run_module("serp", ["query"], location_code=9999999)


class GoogleSERPTests(unittest.TestCase):
    def test_dispatch_uses_account_settings_and_top_n(self) -> None:
        module_function = Mock(return_value=[{"phrase": "поиск", "results": [], "error": None}])
        module_spec = ModuleSpec("google_serp", "ТОП Google", module_function, {})
        with patch("modules.xmlriver.service.get_module", return_value=module_spec), \
                patch("modules.xmlriver.service.XMLRIVER_USER", "configured-user"), \
                patch("modules.xmlriver.service.XMLRIVER_KEY", "configured-key"), \
                redirect_stdout(StringIO()):
            results = run_module("google_serp", ["поиск"], top_n=20)

        self.assertEqual(results[0]["phrase"], "поиск")
        module_function.assert_called_once_with(
            ["поиск"], user_id="configured-user", api_key="configured-key",
            settings={}, top_n=20,
        )

    def test_pagination_uses_google_page_numbers_starting_at_one(self) -> None:
        def make_page(first_position: int) -> str:
            documents = "".join(
                f"<doc><contenttype>organic</contenttype><url>https://example.test/{position}</url>"
                f"<title>Result {position}</title><passages><passage>Snippet {position}</passage></passages></doc>"
                for position in range(first_position, first_position + 10)
            )
            return f"<root><group>{documents}</group></root>"

        with patch(
            "modules.xmlriver.xmlriver_google_serp._request_page",
            side_effect=[make_page(1), make_page(11)],
        ) as request, redirect_stdout(StringIO()):
            results = fetch_google_search_results(
                ["query"], user_id="user", api_key="key", top_n=20, retries=0
            )

        self.assertEqual([call.args[1] for call in request.call_args_list], [1, 2])
        self.assertEqual(len(results[0]["results"]), 20)
        self.assertEqual(results[0]["results"][0]["position"], "1")
        self.assertEqual(results[0]["results"][-1]["position"], "20")


class FrequencyModeTests(unittest.TestCase):
    def test_both_mode_sends_original_and_quoted_queries(self) -> None:
        with patch("modules.xmlriver.xmlriver_frequency.fetch_frequency", side_effect=[{"totalValue": 21}, {"totalValue": 8}]) as request, \
                redirect_stdout(StringIO()):
            results = fetch_frequencies(["частота"], user_id="user", api_key="key", mode="both")

        self.assertEqual([call.args[0] for call in request.call_args_list], ["частота", '"частота"'])
        self.assertEqual(results[0]["total_value"], 21)
        self.assertEqual(results[0]["phrasal_value"], 8)

    def test_phrasal_mode_sends_only_quoted_query(self) -> None:
        with patch("modules.xmlriver.xmlriver_frequency.fetch_frequency", return_value={"totalValue": 8}) as request, \
                redirect_stdout(StringIO()):
            results = fetch_frequencies(["частота"], user_id="user", api_key="key", mode="phrasal")

        request.assert_called_once()
        self.assertEqual(request.call_args.args[0], '"частота"')
        self.assertIsNone(results[0]["total_value"])
        self.assertEqual(results[0]["phrasal_value"], 8)


class XLSXExportTests(unittest.TestCase):
    def test_exports_frequency_popular_and_serp_as_tables(self) -> None:
        cases = {
            "frequency": ([{"phrase": "частота", "total_value": 21, "error": None}], ["phrase", "total_value", "error"]),
            "popular": ([{"phrase": "исходная", "popular": [{"isAssociations": False, "value": "8", "text": "популярная"}], "error": None}], ["phrase", "popular_phrase", "value", "error"]),
            "serp": ([{"phrase": "поиск", "results": [{"position": "1", "url": "https://example.test", "title": "Заголовок", "snippet": "Описание"}], "error": None}], ["phrase", "position", "url", "title", "snippet", "error"]),
            "google_serp": ([{"phrase": "поиск", "results": [{"position": "1", "url": "https://google.example.test", "title": "Google", "snippet": "Описание"}], "error": None}], ["phrase", "position", "url", "title", "snippet", "error"]),
        }
        with tempfile.TemporaryDirectory() as directory:
            for module_id, (results, expected_headers) in cases.items():
                with self.subTest(module_id=module_id):
                    file_path = Path(directory) / f"{module_id}.xlsx"
                    write_results_xlsx(file_path, module_id, results)
                    workbook = load_workbook(file_path, read_only=True, data_only=True)
                    worksheet = workbook.active
                    self.assertEqual([cell.value for cell in worksheet[1]], expected_headers)
                    self.assertEqual(worksheet.max_row, 2)
                    if module_id == "popular":
                        self.assertEqual([cell.value for cell in worksheet[2]], ["исходная", "популярная", "8", None])
                    workbook.close()

    def test_exports_both_frequency_values_in_three_columns(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory) / "frequency_both.xlsx"
            write_results_xlsx(file_path, "frequency", [{"phrase": "пример", "total_value": 20, "phrasal_value": 7}])
            workbook = load_workbook(file_path, read_only=True, data_only=True)
            worksheet = workbook.active
            self.assertEqual([cell.value for cell in worksheet[1]], ["phrase", "total_value", "phrasal_value"])
            self.assertEqual([cell.value for cell in worksheet[2]], ["пример", 20, 7])
            workbook.close()

    def test_appends_phrasal_values_without_replacing_source_columns(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory) / "source_with_phrasal.xlsx"
            append_frequency_values_xlsx(
                file_path,
                make_phrase_xlsx(),
                [{"phrasal_value": 6}, {"phrasal_value": 3}],
                mode="phrasal",
            )
            workbook = load_workbook(file_path, read_only=True, data_only=True)
            worksheet = workbook.active
            self.assertEqual([cell.value for cell in worksheet[1]], ["other", "phrase", "phrasal_value"])
            self.assertEqual([cell.value for cell in worksheet[2]], ["ignored", "первая фраза", 6])
            self.assertEqual([cell.value for cell in worksheet[3]], ["ignored", "вторая фраза", 3])
            workbook.close()

    def test_appends_both_frequency_columns_to_source_table(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory) / "source_with_both.xlsx"
            append_frequency_values_xlsx(
                file_path,
                make_phrase_xlsx(),
                [
                    {"total_value": 20, "phrasal_value": 6},
                    {"total_value": 12, "phrasal_value": 3},
                ],
                mode="both",
            )
            workbook = load_workbook(file_path, read_only=True, data_only=True)
            worksheet = workbook.active
            self.assertEqual(
                [cell.value for cell in worksheet[1]],
                ["other", "phrase", "total_value", "phrasal_value"],
            )
            self.assertEqual([cell.value for cell in worksheet[2]], ["ignored", "первая фраза", 20, 6])
            self.assertEqual([cell.value for cell in worksheet[3]], ["ignored", "вторая фраза", 12, 3])
            workbook.close()

    def test_cell_text_is_redacted_and_formula_injection_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as directory, patch("modules.xmlriver.export.XMLRIVER_KEY", "test-secret"):
            file_path = Path(directory) / "safe.xlsx"
            write_results_xlsx(file_path, "frequency", [{"phrase": "=1+1", "total_value": None, "error": "test-secret"}])
            workbook = load_workbook(file_path, read_only=True, data_only=True)
            row = next(workbook.active.iter_rows(min_row=2, values_only=True))
            workbook.close()
        self.assertEqual(row[0], "'=1+1")
        self.assertNotIn("test-secret", row)
        self.assertEqual(row[2], "[скрыто]")


@unittest.skipIf(web is None, "Для HTTP-тестов установи зависимости из requirements.txt, включая python-multipart.")
class XMLRiverRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_options_endpoint_returns_provider_specific_russian_locations(self) -> None:
        yandex_options = await web.xmlriver_module_options("serp")
        google_options = await web.xmlriver_module_options("google_serp")
        self.assertEqual(yandex_options["fields"][0]["default"], 225)
        self.assertEqual(google_options["fields"][0]["default"], 2643)
        self.assertGreater(len(yandex_options["locations"]), 500)
        self.assertGreater(len(google_options["locations"]), 700)
        self.assertTrue(all("code" in location and "name" in location for location in yandex_options["locations"]))
        self.assertTrue(all("code" in location and "name" in location for location in google_options["locations"]))

    async def test_google_json_api_dispatches_through_shared_service(self) -> None:
        expected_results = [{"phrase": "query", "results": [], "error": None}]
        request = web.GoogleSERPRequest(phrases=["query"], top_n=20)
        with patch("api.routers.xmlriver.run_with_log_capture", return_value=expected_results) as runner:
            response = await web.run_google_serp_api(request)

        self.assertEqual(response, {"module": "google_serp", "results": expected_results})
        runner.assert_called_once_with(
            "", web.run_module, "google_serp", ["query"], top_n=20
        )

    async def test_start_queues_job_and_returns_status(self) -> None:
        manager = Mock()
        manager.start.return_value = True
        manager.get_status.return_value = {"status": "running", "total_count": 0}
        request = Mock()
        request.app.state.job_manager = manager
        response = await web.start_xmlriver(
            "frequency", request, "пример", None,
            log_id="123e4567-e89b-12d3-a456-426614174000",
        )
        self.assertTrue(response["started"])
        self.assertEqual(response["result_id"].count("-"), 4)
        self.assertEqual(response["status"], "running")
        manager.start.assert_called_once()

    async def test_start_rejects_empty_input(self) -> None:
        request = Mock()
        request.app.state.job_manager = Mock()
        with self.assertRaises(HTTPException) as raised:
            await web.start_xmlriver(
                "frequency", request, "", None,
                log_id="123e4567-e89b-12d3-a456-426614174001",
            )
        self.assertEqual(raised.exception.status_code, 400)

    async def test_start_validates_date_settings_before_queue(self) -> None:
        request = Mock()
        request.app.state.job_manager = Mock()
        with self.assertRaises(HTTPException) as raised:
            await web.start_xmlriver(
                "frequency", request, "пример", None,
                log_id="123e4567-e89b-12d3-a456-426614174002",
                settings_mode="detailed",
                settings_json='{"period":"month","start":"01.01.2024","end":"31.01.2024"}',
                location_code="",
            )
        self.assertEqual(raised.exception.status_code, 400)

    def test_worker_appends_frequency_columns_for_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            file_content = make_phrase_xlsx()
            results = [
                {"phrase": "первая фраза", "total_value": 14, "phrasal_value": 4},
                {"phrase": "вторая фраза", "total_value": 9, "phrasal_value": 2},
            ]
            stop_event = Mock()
            stop_event.is_set.return_value = False
            with patch("api.routers.xmlriver.manage_temp_dir", return_value=directory), \
                    patch("api.routers.xmlriver.run_module", return_value=results) as module_runner, \
                    redirect_stdout(StringIO()):
                web._run_xmlriver_job(
                    "frequency", "", "input.xlsx", file_content, 10, False, None, None,
                    "123e4567-e89b-12d3-a456-426614174003",
                    stop_event=stop_event, progress_callback=Mock(),
                )
            module_runner.assert_called_once()
            workbook = load_workbook(Path(directory) / "result.xlsx", read_only=True, data_only=True)
            self.assertEqual(
                [cell.value for cell in workbook.active[1]],
                ["other", "phrase", "total_value", "phrasal_value"],
            )
            workbook.close()

    def test_worker_writes_results_for_text_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            results = [{"phrase": "пример", "total_value": 5, "error": None}]
            stop_event = Mock()
            stop_event.is_set.return_value = False
            with patch("api.routers.xmlriver.manage_temp_dir", return_value=directory), \
                    patch("api.routers.xmlriver.run_module", return_value=results), \
                    redirect_stdout(StringIO()):
                web._run_xmlriver_job(
                    "frequency", "пример", "", b"", 10, False, None, None,
                    "123e4567-e89b-12d3-a456-426614174004",
                    stop_event=stop_event, progress_callback=Mock(),
                )
            workbook = load_workbook(Path(directory) / "result.xlsx", read_only=True, data_only=True)
            self.assertEqual(workbook.active.cell(row=2, column=2).value, 5)
            workbook.close()


if __name__ == "__main__":
    unittest.main()
