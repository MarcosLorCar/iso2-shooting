"""Prepare and optionally submit a canonical ISO II question bank."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote
from urllib.request import urlopen
from uuid import uuid4

try:
    if __package__:
        from . import parser_core as core
        from .build_catalog import BASE_URL, REPO
    else:
        import parser_core as core
        from build_catalog import BASE_URL, REPO
except ImportError as error:
    raise SystemExit(f"Run contribute.py from a complete checkout of iso2-shooting: {error}")

GITHUB = f"https://github.com/{REPO}"
ROOT = Path(__file__).resolve().parents[1]
FORK_URL = re.compile(
    r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([a-z0-9-]+)/iso2-shooting(?:\.git)?/?", re.I
)


def run(*command, cwd=None, capture=False, check=True):
    return subprocess.run(command, cwd=cwd, text=True, capture_output=capture, check=check)


def find_fork():
    if not shutil.which("git"):
        return None
    remotes = run("git", "remote", capture=True, check=False).stdout.splitlines()
    for remote in sorted(remotes, key=lambda name: (name != "fork", name)):
        url = run("git", "remote", "get-url", "--push", remote, capture=True, check=False).stdout.strip()
        match = FORK_URL.fullmatch(url)
        if match and match[1].lower() != REPO.split("/")[0].lower():
            return match[1], url
    return None


def load_catalog(path, offline):
    try:
        if path.exists() or offline:
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            with urlopen(f"{BASE_URL}/catalog.json", timeout=10) as response:
                data = json.load(response)
        if data["schema_version"] != 1 or not isinstance(data["banks"], list):
            raise ValueError("Unsupported catalog schema")
        hashes = {value for bank in data["banks"] for value in bank["question_hashes"]}
        if any(not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{12}", value)
               for value in hashes):
            raise ValueError("Invalid catalog question hash")
        return hashes
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Could not check the catalog: {error}") from error


def prepare(args):
    text = args.input.read_text(encoding="utf-8-sig")
    canonical = args.format == "canonical" or (
        args.format == "auto" and re.search(r"^\s*P:", text, re.M)
    )
    parsed = core.parse_canonical(text) if canonical else core.parse_aiken(text)
    for issue in parsed.diagnostics:
        print(f"{args.input}:{issue}", file=sys.stderr)
    if parsed.errors or not parsed.questions:
        raise ValueError("Input must contain valid questions")
    groups = {core.question_group(question) for question in parsed.questions}
    inferred = groups.pop() if len(groups) == 1 else "otros"
    year = args.year or parsed.metadata.get("curso", "")
    group = args.group or parsed.metadata.get("grupo", inferred)
    if not re.fullmatch(core.YEAR_PATTERN, year):
        raise ValueError("Provide --year in YYYY-YY form, or use @curso")
    if not re.fullmatch(core.GROUP_PATTERN, group):
        raise ValueError("Invalid group")
    source = args.source or parsed.metadata.get("fuente") or args.input.name
    title = args.title or parsed.metadata.get("titulo")
    metadata = core.bank_metadata(year, group, source, title)
    metadata.update({key: value for key, value in parsed.metadata.items()
                     if key in {"autor", "tiempo", "penalizacion", "preguntas", "reparto"}})
    comments = parsed.comments if args.source is None and parsed.comments else [f"Fuente: {source}"]
    canonical_text = core.format_canonical(core.group_topics(parsed.questions), metadata,
                                           comments=comments)
    if core.parse_canonical(canonical_text).errors:
        raise ValueError("Prepared bank contains invalid canonical syntax")
    return year, group, parsed.questions, canonical_text


def submit(year, group, text, authenticated, fork):
    branch = f"questions/{year}-{group}-{uuid4().hex[:8]}"
    relative = Path("preguntas", year, f"{group}.txt")
    with tempfile.TemporaryDirectory(prefix="iso2-contribute-") as directory:
        checkout = Path(directory) / "repo"
        run("git", "clone", "--depth", "1", "--branch", "main", GITHUB + ".git", str(checkout))
        target = checkout / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise ValueError(f"{relative} already exists upstream. Choose a new group or bank name.")
        if authenticated:
            owner = run("gh", "api", "user", "--jq", ".login", capture=True).stdout.strip()
            if owner.lower() == REPO.split("/")[0].lower():
                url = GITHUB + ".git"
            else:
                run("gh", "repo", "fork", REPO, "--clone=false", "--remote=false", cwd=checkout)
                url = f"https://github.com/{owner}/iso2-shooting.git"
            # The gh credential helper applies only to this command.
            push = ["git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
        else:
            owner, url = fork
            push = ["git"]
        run("git", "switch", "-c", branch, cwd=checkout)
        target.write_text(text, encoding="utf-8", newline="\n")
        run("git", "add", "--", relative.as_posix(), cwd=checkout)
        title = f"Add ISO II questions for {group} ({year})"
        run("git", "commit", "-m", title, cwd=checkout)
        run(*push, "push", url, f"HEAD:refs/heads/{branch}", cwd=checkout)
        head = branch if owner.lower() == REPO.split("/")[0].lower() else f"{owner}:{branch}"
        compare = f"{GITHUB}/compare/main...{quote(head, safe=':')}?expand=1&title={quote(title)}"
        print(compare)
        if authenticated:
            run("gh", "pr", "create", "--repo", REPO, "--base", "main", "--head", head,
                "--title", title, "--body", f"Adds the canonical question bank at `{relative}`.",
                cwd=checkout)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("--format", choices=("auto", "aiken", "canonical"), default="auto")
    cli.add_argument("--year")
    cli.add_argument("--group", help="Bank filename stem")
    cli.add_argument("--source")
    cli.add_argument("--title")
    cli.add_argument("--catalog", type=Path, default=ROOT / "catalog.json")
    cli.add_argument("--offline", action="store_true")
    cli.add_argument("--output", type=Path, help="Write the prepared bank to a new local file")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate and preview without writing")
    mode.add_argument("--submit", action="store_true", help="Push a branch and open a PR if possible")
    args = cli.parse_args(argv)
    try:
        year, group, questions, text = prepare(args)
        hashes = load_catalog(args.catalog, args.offline)
        overlaps = [question for question in questions if core.stem_hash(question.prompt) in hashes]
        for question in overlaps:
            print(f"{args.input}:{question.line}: warning: Stem already in catalog", file=sys.stderr)
        print(f"{len(questions)} questions for preguntas/{year}/{group}.txt; "
              f"{len(overlaps)} stems already in the catalog.")
        if args.output and not args.dry_run:
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(text)
            print(f"Prepared bank: {args.output}")
        authenticated = bool(shutil.which("git") and shutil.which("gh") and
                             run("gh", "auth", "status", "--hostname", "github.com",
                                 capture=True, check=False).returncode == 0)
        fork = None if authenticated else find_fork()
        if authenticated:
            print("Submission method: authenticated gh")
        elif fork:
            print(f"Submission method: GitHub fork ({fork[0]}/iso2-shooting)")
        else:
            print("Submission method: browser")
        if args.submit and (authenticated or fork):
            submit(year, group, text, authenticated, fork)
        else:
            print(f"Upload: {GITHUB}/upload/main/preguntas/{year}")
            print(f"Issue:  {GITHUB}/issues/new?template=add-questions.yml")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
