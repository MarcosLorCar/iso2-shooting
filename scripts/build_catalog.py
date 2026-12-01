"""Validate question banks and build the public catalog."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

if __package__:
    from . import parser_core as core
else:
    import parser_core as core

REPO = "MarcosLorCar/iso2-shooting"
BASE_URL = "https://marcoslorcar.github.io/iso2-shooting"


def build_catalog(preguntas_dir, strict_dupes=False):
    banks = []
    seen = {}
    diagnostics = []
    paths = sorted(preguntas_dir.glob("*/*.txt"), key=lambda path: path.name)
    paths.sort(key=lambda path: path.parent.name, reverse=True)
    if not paths:
        diagnostics.append((preguntas_dir, core.Diagnostic("error", "no_banks", 0,
                                                          "No question banks found")))
    for path in paths:
        try:
            raw = path.read_bytes()
            parsed = core.parse_canonical(raw.decode("utf-8-sig"))
        except (OSError, UnicodeError) as error:
            diagnostics.append((path, core.Diagnostic("error", "read_error", 0, str(error))))
            continue
        file_diagnostics = list(parsed.errors)
        questions = parsed.questions
        if not questions:
            file_diagnostics.append(core.Diagnostic("error", "empty_bank", 0, "Empty question bank"))
        file_diagnostics.extend(
            item for item in core.validate_questions(questions, seen, str(path), strict_dupes)
            if item.code == "duplicate_stem"
        )
        diagnostics.extend((path, item) for item in file_diagnostics)
        year, group = path.parent.name, path.stem
        metadata = parsed.metadata
        banks.append({
            "id": f"{year}/{group}",
            "path": f"preguntas/{year}/{path.name}",
            "year": year,
            "group": group,
            "title": metadata.get("titulo", f"ISO II ({year}) — Grupo {group}"),
            "source": metadata.get("fuente", ""),
            "question_count": len(questions),
            "topics": list(dict.fromkeys(question.topic for question in questions)),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "question_hashes": [core.stem_hash(question.prompt) for question in questions],
        })
    catalog = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "repo": REPO,
        "base_url": BASE_URL,
        "defaults": core.DEFAULTS,
        "years": list(dict.fromkeys(bank["year"] for bank in banks)),
        "banks": banks,
        "total_questions": sum(bank["question_count"] for bank in banks),
    }
    return catalog, diagnostics


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--strict-dupes", action="store_true")
    cli.add_argument("--output", type=Path, default=Path("catalog.json"))
    cli.add_argument("--preguntas-dir", type=Path, default=Path("preguntas"))
    args = cli.parse_args(argv)
    catalog, diagnostics = build_catalog(args.preguntas_dir, args.strict_dupes)
    for path, issue in diagnostics:
        print(f"{path}:{issue}", file=sys.stderr)
    if any(issue.severity == "error" for _, issue in diagnostics):
        return 1
    if not args.check:
        try:
            args.output.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8", newline="\n")
        except OSError as error:
            print(error, file=sys.stderr)
            return 1
    print(f"{catalog['total_questions']} questions in {len(catalog['banks'])} banks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
