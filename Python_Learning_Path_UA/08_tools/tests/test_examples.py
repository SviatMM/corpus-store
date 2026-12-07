"""Перевірки еталонів. Тимчасові файли, локальні дані; без мережевих запитів."""

import asyncio
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "06_examples"
FIXTURES = EXAMPLES / "fixtures"
sys.path.insert(0, str(EXAMPLES))
import report_core
import report_cli
import csv_report
import doc_inventory
import api_client
import task_store
import async_batch
import safe_subprocess


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def capture(function, args):
    output, errors = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
        code = function(args)
    return code, output.getvalue(), errors.getvalue()


class FirstExamples(unittest.TestCase):
    def run_example(self, filename):
        result = subprocess.run(
            [sys.executable, str(EXAMPLES / filename)],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.stdout.strip()

    def test_values(self):
        self.assertIn("1200", self.run_example("e01_values.py"))

    def test_condition(self):
        self.assertEqual(self.run_example("e02_condition.py"), "Доставка безкоштовна")

    def test_loop(self):
        text = self.run_example("e03_loop.py")
        self.assertIn("2", text)
        self.assertIn("3000", text)

    def test_function_boundaries(self):
        import e04_function

        self.assertEqual(e04_function.delivery_text(999), "Доставка платна")
        self.assertEqual(e04_function.delivery_text(1000), "Доставка безкоштовна")
        self.assertEqual(e04_function.delivery_text(1001), "Доставка безкоштовна")

    def test_local_subprocess(self):
        self.assertEqual(
            safe_subprocess.python_version(), "Python " + sys.version.split()[0]
        )


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.records = fixture("orders.json")

    def test_fixture_report(self):
        self.assertEqual(
            report_core.build_report(self.records),
            {
                "active_count": 4,
                "active_total_uah": 3300,
                "free_delivery_ids": ["A2", "A4"],
                "by_category": {
                    "books": {"count": 3, "total_uah": 1800},
                    "tools": {"count": 1, "total_uah": 1500},
                },
            },
        )

    def test_empty(self):
        self.assertEqual(
            report_core.build_report([]),
            {
                "active_count": 0,
                "active_total_uah": 0,
                "free_delivery_ids": [],
                "by_category": {},
            },
        )

    def test_threshold_equality(self):
        self.assertEqual(
            report_core.build_report(self.records, 1500)["free_delivery_ids"], ["A4"]
        )

    def test_zero_threshold(self):
        self.assertEqual(
            report_core.build_report(self.records, 0)["free_delivery_ids"],
            ["A1", "A2", "A4", "A5"],
        )

    def test_does_not_mutate(self):
        before = copy.deepcopy(self.records)
        normalized = report_core.normalize_orders(self.records)
        normalized[0]["amount_uah"] = 1
        self.assertEqual(self.records, before)
        report_core.build_report(self.records)
        self.assertEqual(self.records, before)

    def test_invalid_thresholds(self):
        for value in (True, -1, "1000", 1.5, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                report_core.build_report([], value)

    def test_invalid_container(self):
        for value in ({}, None, "[]", [1]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                report_core.build_report(value)

    def test_bad_amounts(self):
        for value in ("1200", True, -1, 1.2, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                report_core.build_report(
                    [{"id": "X", "amount_uah": value, "active": True}]
                )

    def test_bad_flags(self):
        for value in ("true", "false", 0, 1, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                report_core.build_report(
                    [{"id": "X", "amount_uah": 0, "active": value}]
                )

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            report_core.build_report([self.records[0], self.records[0]])

    def test_empty_id_or_category(self):
        for field in ("id", "category"):
            for value in ("", " ", None):
                row = dict(self.records[0], **{field: value})
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(ValueError),
                ):
                    report_core.build_report([row])

    def test_default_category_and_extra_fields(self):
        row = {"id": "Z", "amount_uah": 1, "active": True, "unused": 22}
        normalized = report_core.normalize_orders([row])
        self.assertEqual(normalized[0]["category"], "other")
        self.assertNotIn("unused", normalized[0])

    def test_sorted_categories_preserved_id_order(self):
        rows = [
            {"id": "Z", "amount_uah": 1, "active": True, "category": "z"},
            {"id": "A", "amount_uah": 1, "active": True, "category": "a"},
        ]
        report = report_core.build_report(rows, 0)
        self.assertEqual(list(report["by_category"]), ["a", "z"])
        self.assertEqual(report["free_delivery_ids"], ["Z", "A"])


class FileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_cli_stdout(self):
        code, output, errors = capture(report_cli.main, [str(FIXTURES / "orders.json")])
        self.assertEqual(code, 0)
        self.assertEqual(errors, "")
        self.assertEqual(json.loads(output)["active_count"], 4)

    def test_cli_creates_new_output(self):
        target = self.root / "new.json"
        code, output, _ = capture(
            report_cli.main, [str(FIXTURES / "orders.json"), "--output", str(target)]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(target.read_text()), json.loads(output))

    def test_cli_dry_run(self):
        target = self.root / "new.json"
        code, output, _ = capture(
            report_cli.main,
            [str(FIXTURES / "orders.json"), "--output", str(target), "--dry-run"],
        )
        self.assertEqual(code, 0)
        self.assertFalse(target.exists())
        self.assertEqual(json.loads(output)["active_total_uah"], 3300)

    def test_cli_no_overwrite(self):
        target = self.root / "existing.json"
        target.write_text("original")
        code, output, errors = capture(
            report_cli.main, [str(FIXTURES / "orders.json"), "--output", str(target)]
        )
        self.assertEqual(code, 2)
        self.assertEqual(target.read_text(), "original")
        self.assertEqual(output, "")
        self.assertTrue(errors)

    def test_cli_invalid_or_missing(self):
        for name in ("orders_invalid.json", "malformed_json.txt", "not_present.json"):
            with self.subTest(name=name):
                code, output, errors = capture(report_cli.main, [str(FIXTURES / name)])
                self.assertEqual(code, 2)
                self.assertEqual(output, "")
                self.assertTrue(errors)

    def test_cli_negative_threshold(self):
        code, output, _ = capture(
            report_cli.main, [str(FIXTURES / "orders.json"), "--threshold", "-1"]
        )
        self.assertEqual(code, 2)
        self.assertEqual(output, "")

    def test_json_size_cap(self):
        target = self.root / "big.json"
        target.write_bytes(b" " * (report_cli.MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            report_cli.read_json(target)

    def test_json_invalid_utf8(self):
        target = self.root / "bad.json"
        target.write_bytes(b"\xff")
        with self.assertRaises(UnicodeDecodeError):
            report_cli.read_json(target)

    def test_serialization_before_creation(self):
        target = self.root / "new.json"
        with self.assertRaises(TypeError):
            report_cli.write_json_exclusive(target, {"unsupported": {1, 2}})
        self.assertFalse(target.exists())

    def test_csv_fixture(self):
        self.assertEqual(
            report_core.build_report(
                csv_report.read_orders_csv(FIXTURES / "orders.csv")
            ),
            report_core.build_report(fixture("orders.json")),
        )

    def test_csv_quoted_comma(self):
        target = self.root / "quoted.csv"
        target.write_text(
            'id,amount_uah,active,category\nZ,12,true,"books, tools"\n',
            encoding="utf-8",
        )
        self.assertEqual(
            csv_report.read_orders_csv(target)[0]["category"], "books, tools"
        )

    def test_csv_bad_values_or_columns(self):
        for text in (
            "id,active\nZ,true\n",
            "id,amount_uah,active\nZ,12,yes\n",
            "id,amount_uah,active\nZ,x,true\n",
            "id,amount_uah,active\nZ,12\n",
        ):
            target = self.root / "bad.csv"
            target.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                csv_report.read_orders_csv(target)

    def test_csv_limits(self):
        for limit in (0, True, 1):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                csv_report.read_orders_csv(FIXTURES / "orders.csv", limit)

    def test_scan_fixture(self):
        report = doc_inventory.scan_docs(FIXTURES / "docs")
        self.assertEqual(report["total_files"], 3)
        self.assertEqual(
            [entry["path"] for entry in report["files"]],
            ["README.md", "basics/examples.md", "basics/intro.md"],
        )
        self.assertEqual(
            report["total_bytes"], sum(row["bytes"] for row in report["files"])
        )

    def test_scan_empty(self):
        self.assertEqual(
            doc_inventory.scan_docs(self.root),
            {"files": [], "total_files": 0, "total_bytes": 0},
        )

    def test_scan_limits(self):
        for kwargs in (
            {"max_files": 1},
            {"max_bytes": 1},
            {"max_files": 0},
            {"max_bytes": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                doc_inventory.scan_docs(FIXTURES / "docs", **kwargs)

    def test_scan_missing_root(self):
        with self.assertRaises(ValueError):
            doc_inventory.scan_docs(self.root / "absent")

    def test_scan_hidden_and_case(self):
        (self.root / "visible.MD").write_text("hello\n")
        (self.root / ".hidden").mkdir()
        (self.root / ".hidden" / "secret.md").write_text("hidden")
        (self.root / ".hidden.md").write_text("hidden")
        (self.root / "ignored.txt").write_text("not markdown")
        report = doc_inventory.scan_docs(self.root)
        self.assertEqual(report["total_files"], 1)
        self.assertEqual(
            report["files"][0], {"path": "visible.MD", "bytes": 6, "lines": 1}
        )

    def test_scan_symlinks(self):
        target = self.root / "actual"
        target.mkdir()
        (target / "readme.md").write_text("ok")
        try:
            (self.root / "alias").symlink_to(target, target_is_directory=True)
            (self.root / "alias.md").symlink_to(target / "readme.md")
        except OSError as error:
            self.skipTest(f"Середовище не дозволяє symlink: {error}")
        self.assertEqual(doc_inventory.scan_docs(self.root)["total_files"], 1)
        with self.assertRaises(ValueError):
            doc_inventory.scan_docs(self.root / "alias")

    def test_scan_bad_encoding(self):
        (self.root / "bad.md").write_bytes(b"\xff")
        with self.assertRaises(UnicodeDecodeError):
            doc_inventory.scan_docs(self.root)


class APITests(unittest.TestCase):
    def test_offline_demo(self):
        self.assertEqual(
            [row["id"] for row in api_client.offline_demo()], ["N1", "N2", "N3"]
        )

    def test_decode(self):
        self.assertEqual(
            api_client.decode_response(200, b'{"items": []}'), {"items": []}
        )

    def test_decode_bad_status_body_or_size(self):
        for status, body, size in (
            (401, b"{}", 100),
            (200, b"[]", 100),
            (200, b"{", 100),
            (200, b"\xff", 100),
            (200, b"{}", 1),
            (200, b"{}", 0),
        ):
            with (
                self.subTest(status=status, body=body, size=size),
                self.assertRaises(ValueError),
            ):
                api_client.decode_response(status, body, size)

    def test_page_cycle(self):
        with self.assertRaisesRegex(ValueError, "цикл"):
            api_client.collect_pages(lambda _: fixture("api_cycle.json"))

    def test_page_limit(self):
        with self.assertRaisesRegex(ValueError, "ліміт"):
            api_client.collect_pages(
                lambda key: {"items": [], "next_page": key + "x"}, max_pages=2
            )

    def test_page_duplicate_id(self):
        row = {"id": "A", "title": "name"}
        with self.assertRaises(ValueError):
            api_client.collect_pages(lambda _: {"items": [row, row], "next_page": None})

    def test_page_invalid_payloads(self):
        for payload in (
            {"items": []},
            {"items": {}, "next_page": None},
            {"items": [], "next_page": ""},
            {"items": [], "next_page": 1},
            {"items": [1], "next_page": None},
            {"items": [{"id": "A", "title": ""}], "next_page": None},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                api_client.collect_pages(lambda _: payload)

    def test_page_empty(self):
        self.assertEqual(
            api_client.collect_pages(lambda _: {"items": [], "next_page": None}), []
        )

    def test_retry_success(self):
        operation = MagicMock(
            side_effect=[TimeoutError(), api_client.TemporaryReadError(), 42]
        )
        sleep = MagicMock()
        self.assertEqual(api_client.retry_read(operation, pause=0.25, sleep=sleep), 42)
        self.assertEqual(operation.call_count, 3)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.25, 0.5])

    def test_retry_exhaustion(self):
        operation = MagicMock(side_effect=TimeoutError())
        sleep = MagicMock()
        with self.assertRaises(TimeoutError):
            api_client.retry_read(operation, attempts=3, sleep=sleep)
        self.assertEqual(operation.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_no_retry_for_value_error(self):
        operation = MagicMock(side_effect=ValueError("invalid data"))
        sleep = MagicMock()
        with self.assertRaises(ValueError):
            api_client.retry_read(operation, sleep=sleep)
        operation.assert_called_once()
        sleep.assert_not_called()

    def test_retry_validation(self):
        for kwargs in (
            {"attempts": 0},
            {"attempts": True},
            {"pause": -1},
            {"pause": float("inf")},
            {"pause": float("nan")},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                api_client.retry_read(lambda: 1, **kwargs)

    def test_https_bad_inputs_no_network(self):
        with patch.object(api_client, "build_opener") as opener:
            for url in (
                "http://example.invalid",
                "https://user:pw@example.invalid",
                "not-a-url",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    api_client.read_https_json(url)
            for kwargs in ({"timeout": 0}, {"timeout": True}, {"max_bytes": 0}):
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    api_client.read_https_json("https://example.invalid", **kwargs)
            opener.assert_not_called()

    def test_https_mock_transport(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'{"ok": true}'
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch.object(api_client, "build_opener", return_value=opener):
            result = api_client.read_https_json(
                "https://example.invalid/data", timeout=2, max_bytes=100
            )
        self.assertEqual(result, {"ok": True})
        response.read.assert_called_once_with(101)
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 2)

    def test_redirect_handler_rejects_redirect(self):
        self.assertIsNone(
            api_client.NoRedirect().redirect_request(
                None, None, 302, "redirect", {}, "https://other.invalid"
            )
        )


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.connection = task_store.connect()
        self.addCleanup(self.connection.close)
        self.row = {"id": "T1", "title": "Read", "status": "new"}

    def test_insert_and_repeat(self):
        self.assertEqual(task_store.import_tasks(self.connection, [self.row]), 1)
        self.assertEqual(task_store.import_tasks(self.connection, [self.row]), 0)
        self.assertEqual(task_store.list_tasks(self.connection), [self.row])

    def test_rollback_whole_conflicting_batch(self):
        task_store.import_tasks(self.connection, [self.row])
        second = {"id": "T2", "title": "New", "status": "new"}
        with self.assertRaises(ValueError):
            task_store.import_tasks(
                self.connection, [second, dict(self.row, title="Conflict")]
            )
        self.assertEqual(task_store.list_tasks(self.connection), [self.row])

    def test_bad_batch_does_not_insert(self):
        with self.assertRaises(ValueError):
            task_store.import_tasks(self.connection, [self.row, {"id": "T2"}])
        self.assertEqual(task_store.list_tasks(self.connection), [])

    def test_quoted_input_is_data(self):
        row = dict(self.row, id="T'; DROP TABLE tasks;--", title="O'Reilly")
        task_store.import_tasks(self.connection, [row])
        self.assertEqual(task_store.list_tasks(self.connection), [row])

    def test_update_status(self):
        task_store.import_tasks(self.connection, [self.row])
        task_store.set_status(self.connection, "T1", "done")
        self.assertEqual(task_store.list_tasks(self.connection)[0]["status"], "done")

    def test_invalid_status_and_missing(self):
        for task_id, status in (("T1", "unknown"), ("absent", "done")):
            with (
                self.subTest(task_id=task_id, status=status),
                self.assertRaises(ValueError),
            ):
                task_store.set_status(self.connection, task_id, status)

    def test_database_constraint(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute(
                "INSERT INTO tasks VALUES (?, ?, ?)", ("T1", "A", "wrong")
            )
        self.connection.rollback()

    def test_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.sqlite"
            connection = task_store.connect(path)
            try:
                task_store.import_tasks(connection, [self.row])
            finally:
                connection.close()
            connection = task_store.connect(path)
            try:
                self.assertEqual(task_store.list_tasks(connection), [self.row])
            finally:
                connection.close()


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_order_and_bounds(self):
        result = await async_batch.run_batch(["d", "b", "c", "a"], limit=2)
        self.assertEqual(result["results"], ["D", "B", "C", "A"])
        self.assertGreaterEqual(result["peak"], 1)
        self.assertLessEqual(result["peak"], 2)

    async def test_empty(self):
        self.assertEqual(await async_batch.run_batch([]), {"results": [], "peak": 0})

    async def test_serial_limit(self):
        self.assertEqual((await async_batch.run_batch(["a", "b"], limit=1))["peak"], 1)

    async def test_invalid(self):
        for names, limit in ((["a"], 0), (["a"], True), ([1], 2), ("abc", 2)):
            with self.subTest(names=names, limit=limit), self.assertRaises(ValueError):
                await async_batch.run_batch(names, limit=limit)

    async def test_failure_cleans_active(self):
        stats = {}
        with self.assertRaises(ExceptionGroup) as caught:
            await async_batch.run_batch(["a", "b", "c"], fail_on="b", stats=stats)
        self.assertTrue(
            any(isinstance(error, ValueError) for error in caught.exception.exceptions)
        )
        self.assertEqual(stats["active"], 0)

    async def test_cancel_cleans_active(self):
        stats = {}
        task = asyncio.create_task(async_batch.run_batch(["a", "b", "c"], stats=stats))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(stats["active"], 0)


class DeliberateExerciseBaseline(unittest.TestCase):
    def test_known_boundary_defect_is_present_in_exercise(self):
        # Зберігаємо навчальну помилку; це не твердження правильності алгоритму.
        spec = importlib.util.spec_from_file_location(
            "exercise_reporter", EXAMPLES / "bugfix" / "reporter.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rows = [
            {"id": "B1", "amount_uah": 499, "active": True},
            {"id": "B2", "amount_uah": 500, "active": True},
            {"id": "B3", "amount_uah": 501, "active": True},
        ]
        self.assertEqual(module.eligible_ids(rows, 500), ["B3"])
        self.assertNotEqual(module.eligible_ids(rows, 500), ["B2", "B3"])


if __name__ == "__main__":
    unittest.main()
