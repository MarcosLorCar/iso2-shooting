"""Contract tests for the question bank pipeline."""

from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import contribute, parser_core as core

ROOT = Path(__file__).resolve().parents[1]
AIKEN = """BC02-L3-Q01 – Pregunta : First line
second line
A)  Yes
  continuing
B. No
RESPUESTA : a
B05-L21-Q02—Next question
A: Cat
B: Dog
Answer:   B
"""


def cli(script, *args, cwd=ROOT):
    return subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / script), *map(str, args)],
                          cwd=cwd, text=True, capture_output=True)


class ParserTests(unittest.TestCase):
    def test_aiken_quirks(self):
        result = core.parse_aiken(AIKEN)
        self.assertEqual(result.diagnostics, [])
        first, second = result.questions
        self.assertEqual((first.id, first.topic, first.prompt, first.answer),
                         ("BC02-L3-Q01", "L03", "First line\nsecond line", "a"))
        self.assertEqual(first.options, {"a": "Yes\n  continuing", "b": "No"})
        self.assertEqual((second.topic, second.answer), ("L21", "b"))
        self.assertEqual(core.question_group(first), "BC02")

    def test_canonical_round_trip(self):
        source = """% Fuente: example
@titulo: Test
@curso: 2026-27
@grupo: BC02
@fuente: example
@autor: Clase
@tiempo: 45
@penalizacion: 3
@preguntas: 50
@reparto: L03=2; General=1
T: L3
P: [BC02-L3-Q1] Pregunta: Which is `x`?
![Diagram](img/demo.png)
```text
P: not a question
a) not an option
---
% preserved
```
a) Option a
b) Option b
h) ```txt
R: preserved in option
```
R: A, h
E:
```
---
E: preserved in explanation
```
---
"""
        result = core.parse_canonical(source)
        self.assertEqual(result.diagnostics, [])
        (question,) = result.questions
        self.assertIn("% preserved", question.prompt)
        self.assertIn("![Diagram](img/demo.png)", question.prompt)
        self.assertIn("R: preserved in option", question.options["h"])
        self.assertIn("E: preserved in explanation", question.explanation)
        self.assertEqual(question.answer, "a,h")
        self.assertEqual(question.topic, "L03")
        rewritten = core.format_canonical(result.questions, result.metadata, comments=result.comments)
        self.assertEqual(core.parse_canonical(rewritten), result)

    def test_strict_validation(self):
        bad = core.parse_canonical("P:\na) only one\n---\nP: Bad answer\na) 1\nb) 2\nR: c\n")
        self.assertEqual({issue.code for issue in bad.errors},
                         {"empty_prompt", "missing_answer", "too_few_options", "invalid_answer"})
        self.assertEqual(core.parse_canonical("P: x\n```\na) y").errors[0].code, "unclosed_fence")
        result = core.parse_aiken("B01-L2-Q1- Missing answer\nA. Yes\nB. No\n" + AIKEN)
        self.assertEqual([item.code for item in result.errors], ["missing_answer"])
        self.assertEqual(len(result.questions), 3)

    def test_deduplication_preserves_distinct_options_and_answers(self):
        parsed = core.parse_aiken(AIKEN)
        first = parsed.questions[0]
        copy = core.Question("¿First line second LINE?", first.options, "a", id="another")
        variant = core.Question(first.prompt, first.options, "b")
        unique, dropped = core.deduplicate([first, copy, variant])
        self.assertEqual((unique, dropped), ([first, variant], 1))
        self.assertEqual(core.stem_hash("[Example] Pregunta : ¿Éxito?"),
                         hashlib.sha256("éxito".encode()).hexdigest()[:12])
        self.assertEqual(core.validate_questions(unique)[0].severity, "warning")
        self.assertEqual(core.validate_questions(unique, strict_dupes=True)[0].severity, "error")


class PipelineTests(unittest.TestCase):
    def test_catalog_schema_and_file_hashes(self):
        catalog = json.loads((ROOT / "catalog.json").read_text())
        self.assertEqual(set(catalog), {"schema_version", "generated_at", "repo", "base_url",
                                        "defaults", "years", "banks", "total_questions"})
        self.assertEqual(catalog["schema_version"], 1)
        self.assertEqual(catalog["repo"], "MarcosLorCar/iso2-shooting")
        self.assertEqual(catalog["base_url"], "https://marcoslorcar.github.io/iso2-shooting")
        self.assertEqual(catalog["defaults"], core.DEFAULTS)
        self.assertEqual(catalog["years"], ["2025-26", "2023-24"])
        generated = datetime.fromisoformat(catalog["generated_at"].replace("Z", "+00:00"))
        self.assertEqual(generated.utcoffset(), timedelta())
        banks = catalog["banks"]
        self.assertEqual(banks, sorted(sorted(banks, key=lambda bank: bank["group"]),
                                      key=lambda bank: bank["year"], reverse=True))
        self.assertEqual(catalog["total_questions"], sum(bank["question_count"] for bank in banks))
        self.assertEqual(banks[-1]["question_count"], 174)
        for bank in banks:
            with self.subTest(bank=bank["id"]):
                self.assertEqual(set(bank), {"id", "path", "year", "group", "title", "source",
                                             "question_count", "topics", "sha256", "question_hashes"})
                self.assertEqual(bank["id"], f"{bank['year']}/{bank['group']}")
                self.assertEqual(bank["path"], f"preguntas/{bank['id']}.txt")
                raw = (ROOT / bank["path"]).read_bytes()
                self.assertEqual(bank["sha256"], hashlib.sha256(raw).hexdigest())
                parsed = core.parse_canonical(raw.decode())
                self.assertEqual(parsed.errors, [])
                self.assertEqual(bank["question_count"], len(parsed.questions))
                self.assertEqual(bank["topics"], list(dict.fromkeys(q.topic for q in parsed.questions)))
                self.assertEqual(bank["question_hashes"], [core.stem_hash(q.prompt) for q in parsed.questions])

    def test_catalog_check_and_strict_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = root / "preguntas"
            year = directory / "2025-26"
            year.mkdir(parents=True)
            bank = year / "B01.txt"
            output = root / "catalog.json"
            output.write_text("unchanged")
            content = "P: Sample\na) one\nb) two\nR: a\n"
            bank.write_text(content)
            args = ("--check", "--preguntas-dir", directory, "--output", output)
            clean = cli("build_catalog.py", *args)
            self.assertEqual(clean.returncode, 0, clean.stderr)
            self.assertEqual(clean.stderr, "")
            (year / "B02.txt").write_text(content)
            warning = cli("build_catalog.py", *args)
            self.assertEqual(warning.returncode, 0, warning.stderr)
            self.assertIn("Duplicate stem", warning.stderr)
            strict = cli("build_catalog.py", *args, "--strict-dupes")
            self.assertNotEqual(strict.returncode, 0)
            self.assertIn("error: Duplicate stem", strict.stderr)
            bank.write_text("@titulo: Empty\n")
            empty = cli("build_catalog.py", *args)
            self.assertNotEqual(empty.returncode, 0)
            self.assertIn("Empty question bank", empty.stderr)
            self.assertEqual(output.read_text(), "unchanged")

    def test_import_splits_and_dedupes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "aiken.txt"
            source.write_text(AIKEN * 2)
            result = cli("import_aiken.py", source, "--year", "2026-27", "--split-by-group",
                         "--dedupe", "--output", root / "banks")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("removed: 2", result.stderr)
            outputs = sorted((root / "banks").glob("*.txt"))
            self.assertEqual([path.name for path in outputs], ["B05.txt", "BC02.txt"])
            for path in outputs:
                self.assertEqual(len(core.parse_canonical(path.read_text()).questions), 1)

    def test_contributor_dry_run_and_local_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output, catalog = (root / name for name in ("input.txt", "bank.txt", "catalog.json"))
            source.write_text(AIKEN)
            catalog.write_text(json.dumps({"schema_version": 1, "banks": [
                {"question_hashes": [core.stem_hash("Next question")]}
            ]}))
            args = (source, "--year", "2026-27", "--offline", "--catalog", catalog, "--output", output)
            preview = cli("contribute.py", *args, "--dry-run", cwd=root)
            self.assertEqual(preview.returncode, 0, preview.stderr)
            self.assertIn("1 stems already in the catalog", preview.stdout)
            self.assertIn("/upload/main/preguntas/2026-27", preview.stdout)
            self.assertIn("template=add-questions.yml", preview.stdout)
            self.assertFalse(output.exists())
            prepared = cli("contribute.py", *args, cwd=root)
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            self.assertEqual(len(core.parse_canonical(output.read_text()).questions), 2)
            canonical = cli("contribute.py", output, "--offline", "--catalog", catalog, cwd=root)
            self.assertEqual(canonical.returncode, 0, canonical.stderr)
            self.assertIn("preguntas/2026-27/otros.txt", canonical.stdout)

    def test_submit_uses_temporary_checkout_and_fork_head(self):
        for authenticated in (True, False):
            with self.subTest(authenticated=authenticated):
                calls = []

                def fake_run(*command, cwd=None, capture=False, check=True):
                    calls.append(command)
                    if command[:3] == ("git", "add", "--"):
                        self.assertEqual((cwd / command[3]).read_text(), "test bank")
                    return subprocess.CompletedProcess(command, 0, stdout="classmate\n")

                fork = ("classmate", "git@github.com:classmate/iso2-shooting.git")
                with patch.object(contribute, "run", side_effect=fake_run), patch("builtins.print"):
                    contribute.submit("2026-27", "B01", "test bank", authenticated, fork)
                pushes = [command for command in calls if "push" in command]
                self.assertEqual(len(pushes), 1)
                expected_url = "https://github.com/classmate/iso2-shooting.git" if authenticated else fork[1]
                self.assertEqual(pushes[0][-2], expected_url)
                self.assertTrue(pushes[0][-1].startswith("HEAD:refs/heads/questions/2026-27-B01-"))
                pr_calls = [command for command in calls if command[:3] == ("gh", "pr", "create")]
                self.assertEqual(len(pr_calls), int(authenticated))
                if authenticated:
                    command = pr_calls[0]
                    self.assertTrue(command[command.index("--head") + 1].startswith("classmate:questions/"))


if __name__ == "__main__":
    unittest.main()
