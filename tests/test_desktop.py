"""Pruebas del simulador de escritorio sin servidor gráfico."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import ExitStack, contextmanager, redirect_stdout
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import test_app


CANONICAL = """% Banco de ejemplo
@titulo: ISO II — Grupo B05
@curso: 2023-24
@grupo: B05
@fuente: Apuntes de ISO II
@autor: Clase de ISO II
@preguntas: 20
@penalización: 2,5
@tiempo: 40

T: L02
P: ¿Qué se comprueba?
a) El resultado
b) El nombre
c) Los efectos secundarios
R: a, c
E: Se observa el resultado.
---
T: L03
P: ¿Qué devuelve este código?
```python
print("R: b")
```
a) Un texto
b) Una excepción
R: a
"""

AIKEN = """¿Cuál es correcta?
A. Primera opción
B. Segunda opción
ANSWER: B

¿Qué letra va después de B?
A) C
B) E
ANSWER: A
"""


class ParserTests(unittest.TestCase):
    def test_canonical_directives_topics_and_rich_text(self):
        settings, questions, warnings = test_app.parse_text(CANONICAL, "B05.txt")
        self.assertEqual(warnings, [])
        self.assertEqual(settings, {
            "titulo": "ISO II — Grupo B05", "curso": "2023-24", "grupo": "B05",
            "fuente": "Apuntes de ISO II", "autor": "Clase de ISO II",
            "preguntas": 20, "penalizacion": 2.5, "tiempo": 40,
        })
        self.assertEqual([q.topic for q in questions], ["L02", "L03"])
        self.assertEqual(questions[0].options, ["El resultado", "El nombre", "Los efectos secundarios"])
        self.assertEqual(questions[0].correct, {0, 2})
        self.assertEqual(questions[0].explanation, "Se observa el resultado.")
        self.assertIn('print("R: b")', questions[1].text)
        self.assertEqual(questions[1].correct, {0})

    def test_native_aiken(self):
        settings, questions, warnings = test_app.parse_text("\ufeff" + AIKEN, "Moodle.txt")
        self.assertEqual(settings, {})
        self.assertEqual(warnings, [])
        self.assertEqual([q.correct for q in questions], [{1}, {0}])
        self.assertEqual(questions[0].options, ["Primera opción", "Segunda opción"])
        self.assertEqual([q.line for q in questions], [1, 6])
        self.assertEqual(questions[0].source, "Moodle.txt")

    def test_aiken_reports_malformed_question(self):
        _, questions, warnings = test_app.parse_text(AIKEN.replace("ANSWER: B", "ANSWER: C"))
        self.assertEqual(len(questions), 1)
        self.assertTrue(any("no corresponde" in warning for warning in warnings))

    def test_aiken_question_can_start_with_a_canonical_label(self):
        _, questions, warnings = test_app.parse_text("P: " + AIKEN)
        self.assertEqual(warnings, [])
        self.assertEqual(questions[0].text, "P: ¿Cuál es correcta?")
        self.assertEqual(questions[0].correct, {1})


class DesktopFilesTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        tmp = resources.enter_context(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.local = self.root / "preguntas"
        self.cache = self.root / "cache_catalogo"
        self.site = self.root / "site"
        self.requests = []
        resources.enter_context(patch.multiple(test_app, QUESTIONS_DIR=self.local, CACHE_DIR=self.cache,
                                               FAILS_DIR=self.root / "fallos", SETTINGS_FILE=self.root / "ajustes.json"))

    @staticmethod
    def write(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def publish(self, files):
        banks = []
        for relative, content in files.items():
            path = self.write(self.site / relative, content)
            banks.append({
                "id": f"{path.parent.name}/{path.stem}", "path": relative,
                "year": path.parent.name, "group": path.stem, "title": f"Grupo {path.stem}",
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })
        catalog = {
            "schema_version": 1, "years": sorted({bank["year"] for bank in banks}, reverse=True),
            "defaults": test_app.DEFAULTS, "banks": banks,
        }
        self.write(self.site / "catalog.json", json.dumps(catalog))
        return catalog

    @contextmanager
    def server(self):
        requests = self.requests

        class Handler(SimpleHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                super().do_GET()

            def log_message(self, *_):
                pass

        handler = partial(Handler, directory=self.site)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join()

    def test_sync_downloads_changed_banks_and_prunes_stale_cache(self):
        first, second = "preguntas/2025-26/B05.txt", "preguntas/2023-24/B02.txt"
        self.publish({first: CANONICAL, second: AIKEN})
        local_override = self.write(self.local / "2025-26/B05.txt", AIKEN)
        custom = self.write(self.local / "local/Moodle.txt", AIKEN)
        local_only = self.write(self.local / "2025-26/B06.txt", CANONICAL)
        local_old = self.write(self.local / "2023-24/B02.txt", AIKEN)
        first_cached, second_cached = self.cache / first, self.cache / second
        with self.server() as url:
            test_app.sync_catalog(url)
            self.assertCountEqual(self.requests, ["/catalog.json", "/" + first, "/" + second])
            self.assertEqual(first_cached.read_text("utf-8"), CANONICAL)
            initial_stat = first_cached.stat()
            self.requests.clear()
            test_app.sync_catalog(url)
            self.assertEqual(self.requests, ["/catalog.json"])
            self.assertEqual(first_cached.stat().st_mtime_ns, initial_stat.st_mtime_ns)

            updated = CANONICAL.replace("El resultado", "El resultado esperado")
            self.publish({first: updated})
            self.requests.clear()
            with first_cached.open("rb") as old_bank:
                if os.name == "nt":
                    old_bank.close()
                test_app.sync_catalog(url)
                if not old_bank.closed:
                    self.assertEqual(old_bank.read().decode("utf-8"), CANONICAL)
            self.assertEqual(self.requests, ["/catalog.json", "/" + first])
            self.assertEqual(first_cached.read_text("utf-8"), updated)
            self.assertFalse(second_cached.exists())
            self.assertEqual(list(self.cache.rglob("*.tmp")), [])
        with self.assertRaises(OSError):
            test_app.sync_catalog(url, timeout=0.25)

        paths = test_app.discover_banks(test_app.cached_catalog())
        self.assertCountEqual(paths, [first_cached, custom, local_only, local_old])
        self.assertNotIn(local_override, paths)
        self.assertEqual(paths[first_cached]["sha256"], hashlib.sha256(updated.encode()).hexdigest())
        first_cached.write_text("Archivo incompleto", encoding="utf-8")
        self.assertIn(local_override, test_app.discover_banks(test_app.cached_catalog()))

    def test_bad_download_preserves_previous_catalog_and_offline_banks(self):
        first, second = "preguntas/2025-26/B05.txt", "preguntas/2023-24/B02.txt"
        old = self.publish({first: CANONICAL, second: AIKEN})
        with self.server() as url:
            test_app.sync_catalog(url)
            self.publish({first: AIKEN, second: CANONICAL})
            self.write(self.site / second, "Contenido distinto del SHA-256 publicado")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                test_app.sync_catalog(url)

        self.assertEqual(test_app.cached_catalog(), old)
        self.assertEqual((self.cache / first).read_text("utf-8"), CANONICAL)
        self.assertEqual((self.cache / second).read_text("utf-8"), AIKEN)
        self.assertEqual(list(self.cache.rglob("*.tmp")), [])

    def test_years_and_shared_mistakes(self):
        current = self.write(self.local / "2025-26/B05.txt", CANONICAL)
        older = self.write(self.cache / "preguntas/2023-24/B05.txt", CANONICAL)
        custom = self.write(self.local / "local/Moodle.txt", AIKEN)
        paths = test_app.discover_banks({})
        self.assertEqual(test_app.list_years(paths, {}), ["Todos los cursos", "2025-26", "2023-24", "Locales"])
        self.assertCountEqual(test_app.year_files(paths, test_app.ALL_YEARS), [current, older, custom])
        self.assertEqual(test_app.year_files(paths, "2023-24"), [older])
        self.assertEqual(test_app.year_files(paths, test_app.LOCAL_YEAR), [custom])

        first = test_app.load_bank(current).questions[0]
        migrated = test_app.load_bank(older).questions[0]
        self.assertEqual(first.key, migrated.key)
        store = test_app.FailStore()
        self.assertEqual(store.path, self.root / "fallos/ISO2/fallos.json")
        store.record(first, False)
        across_years = test_app.FailStore()
        self.assertIn(migrated.key, across_years)
        across_years.record(migrated, True)
        reopened = test_app.FailStore()
        self.assertNotIn(first.key, reopened)
        self.assertEqual(reopened.history[first.key]["veces"], 1)
        self.assertEqual(reopened.history_path, self.root / "fallos/ISO2/historial_fallos.json")

    def test_catalog_url_precedence_and_cli_sync(self):
        self.write(test_app.SETTINGS_FILE, '{"catalog_url": "https://settings.example"}')
        with patch.dict(os.environ, {"ISO2_CATALOG_URL": ""}):
            self.assertEqual(test_app.catalog_url(), "https://settings.example")
        with patch.dict(os.environ, {"ISO2_CATALOG_URL": "https://env.example"}):
            self.assertEqual(test_app.catalog_url(), "https://env.example")
            relative = "preguntas/2025-26/B05.txt"
            self.publish({relative: CANONICAL})
            with self.server() as url, redirect_stdout(io.StringIO()):
                self.assertEqual(test_app.main(["--sync", "--catalog-url", url]), 0)
            self.assertTrue((self.cache / relative).is_file())

    def test_check_default_walks_all_local_years(self):
        self.write(self.local / "2025-26/B05.txt", CANONICAL)
        self.write(self.local / "2023-24/B01.txt", AIKEN)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(test_app.main(["--check"]), 0)
        self.assertIn("2025-26", output.getvalue())
        self.assertIn("2023-24", output.getvalue())

    def test_check_cli_reports_warnings_without_a_display(self):
        valid = self.write(self.root / "aiken.txt", AIKEN)
        invalid = self.write(self.root / "invalido.txt", "P: Sin respuesta\na) A\nb) B")
        command = [sys.executable, str(test_app.APP_DIR / "test_app.py"), "--check", "--offline"]
        env = {key: value for key, value in os.environ.items() if key not in {"DISPLAY", "WAYLAND_DISPLAY"}}
        ok = subprocess.run(command + [str(valid)], env=env, capture_output=True, text=True, check=False)
        bad = subprocess.run(command + [str(invalid)], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("2 preguntas", ok.stdout)
        self.assertEqual(bad.returncode, 1, bad.stderr)
        self.assertIn("falta la línea R:", bad.stdout)


if __name__ == "__main__":
    unittest.main()
