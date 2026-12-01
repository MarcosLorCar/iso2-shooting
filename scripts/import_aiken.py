"""Convert UTF-8 Aiken files to canonical ISO II banks."""

import argparse
from collections import defaultdict
from pathlib import Path
import re
import sys

if __package__:
    from . import parser_core as core
else:
    import parser_core as core


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("inputs", nargs="+", type=Path)
    cli.add_argument("--year", required=True)
    layout = cli.add_mutually_exclusive_group()
    layout.add_argument("--group", default="otros")
    layout.add_argument("--split-by-group", action="store_true")
    cli.add_argument("--source")
    cli.add_argument("--title")
    cli.add_argument("--dedupe", action="store_true")
    cli.add_argument("-o", "--output", type=Path,
                     help="Output file, or output directory with --split-by-group")
    args = cli.parse_args(argv)
    if not re.fullmatch(core.YEAR_PATTERN, args.year):
        cli.error("--year must be YYYY-YY")
    if not re.fullmatch(core.GROUP_PATTERN, args.group):
        cli.error("Invalid group")

    questions = []
    bad_input = False
    try:
        for path in args.inputs:
            result = core.parse_aiken(path.read_text(encoding="utf-8-sig"))
            for diagnostic in result.errors:
                print(f"{path}:{diagnostic}", file=sys.stderr)
            if not result.questions:
                print(f"{path}: no questions found", file=sys.stderr)
            bad_input |= bool(result.errors or not result.questions)
            questions.extend(result.questions)
        if bad_input:
            return 1
        if args.dedupe:
            questions, dropped = core.deduplicate(questions)
            print(f"Exact normalized duplicates removed: {dropped}", file=sys.stderr)
        groups = defaultdict(list)
        for question in questions:
            group = core.question_group(question) if args.split_by_group else args.group
            groups[group].append(question)
        source = args.source or ", ".join(path.name for path in args.inputs)
        for group, bank in sorted(groups.items()):
            metadata = core.bank_metadata(args.year, group, source, args.title)
            output = core.format_canonical(core.group_topics(bank), metadata,
                                           comments=[f"Fuente: {source}"])
            if args.split_by_group:
                path = (args.output or Path("preguntas") / args.year) / f"{group}.txt"
            elif args.output:
                path = args.output
            else:
                sys.stdout.write(output)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(output, encoding="utf-8", newline="\n")
    except (OSError, UnicodeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
