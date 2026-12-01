# Add ISO II questions with an AI coding agent

Give this guide to Claude Code, Codex, Antigravity, Cursor, Copilot, or another coding agent. You can point it at the [raw guide](https://raw.githubusercontent.com/MarcosLorCar/iso2-shooting/main/ADD_QUESTIONS.md) or open `ADD_QUESTIONS.md` in a local checkout.

## 1. Confirm the contribution with the user

Ask for the files or folder to ingest, the academic year (`YYYY-YY`, for example `2025-26`), the group or author (`B05`), and the source or attribution (`Apuntes del grupo B05` or a link). Confirm that the material can be shared publicly. Ask whether they want to draft and review optional `E:` explanations. **Never add an AI-written explanation unless the user has reviewed and approved it.**

If you started from the raw guide, work from a complete checkout of [MarcosLorCar/iso2-shooting](https://github.com/MarcosLorCar/iso2-shooting) when Git is available. The scripts import shared code from that checkout. If the environment has no Git, use the browser route in step 4.

## 2. Convert the source

- For Aiken, run `python3 scripts/import_aiken.py entrada.txt --year 2025-26 --group B05 --source "Apuntes del grupo B05" --dedupe --output banco.txt` from the checkout. Place intermediate files outside the paths you intend to commit.
- For canonical text, pass the input directly to `scripts/contribute.py`.
- For Moodle XML or GIFT, extract the question text, choices, answer keys, and applicable feedback into canonical text, then use `scripts/contribute.py --format canonical`. Review questions with fractional credit, negative weights, or unsupported types with the user before changing their semantics.
- For PDFs, DOCX files, or notes, extract the text into canonical form. Check code indentation, accents, option labels, diagrams, and answer keys against the source. Ask the user to confirm any ambiguity and to verify the transcription before submission.

## 3. Validate and deduplicate

```sh
python3 scripts/build_catalog.py --output /tmp/iso2-catalog.json
python3 scripts/contribute.py banco.txt --format canonical --year 2025-26 --group B05 \
  --source "Apuntes del grupo B05" --catalog /tmp/iso2-catalog.json --dry-run
```

Generate the temporary catalog from the base checkout before copying in the contribution. Review duplicate warnings against both the existing banks and the current submission. Compare options and answers before discarding a repeated stem. Ask the user about competing variants or an existing destination file before replacing material. To prepare a new bank, rerun the contribution command with `--output` instead of `--dry-run` and give it a new path. For a human-readable author name, use a short filename identifier such as `B05` and put the name in `@autor:`.

With the prepared bank under `preguntas/<year>/<file>.txt`, run `python3 scripts/build_catalog.py --check`. Inspect the diff and include only the question files in the PR. Keep `catalog.json` out of contribution PRs. Pages regenerates the catalog from the merged banks.

## 4. Submit using the first available route

Use these routes in order after the user authorizes submission.

1. **GitHub CLI.** Check `gh auth status`, then use `scripts/contribute.py ... --submit` for a new bank. With authenticated `gh`, it can fork the repository, push a topic branch, and open the PR. Use the reviewed input and the same options from validation.
2. **GitHub tools.** If the agent has authenticated GitHub MCP tools, use them to create or locate the user's fork, create a branch from upstream `main`, add the reviewed bank, and open a PR against upstream `main`.
3. **Git and a compare URL.** Push the reviewed bank on a topic branch to the user's fork. Open `https://github.com/MarcosLorCar/iso2-shooting/compare/main...OWNER:BRANCH?expand=1` with the actual fork owner and branch name.
4. **Browser only.** Upload the validated file to [the course folder](https://github.com/MarcosLorCar/iso2-shooting/upload/main/preguntas/2025-26) (replace `2025-26` with the intended year), then follow GitHub's fork and PR prompts. Alternatively, attach the file or paste its text in the [Aportar preguntas issue form](https://github.com/MarcosLorCar/iso2-shooting/issues/new?template=add-questions.yml). With the `add-questions` label, the workflow validates the bank and opens the PR or posts its errors. To retry a corrected issue, have the label removed and reapplied.

Share the PR link, or the issue link while waiting for the bot, with the user.

## Canonical UTF-8 format

```text
% Attribution or editorial note
@titulo: ISO II (2025-26) — Grupo B05
@curso: 2025-26
@grupo: B05
@fuente: Apuntes del grupo B05
@tiempo: 45
@penalizacion: 3
@preguntas: 50

T: L02
P: [B05-L02-Q01] ¿Qué dos valores son booleanos en Python?
a) True
b) 1
c) False
R: a,c
---
P: ¿Qué devuelve `len([2, 4])`?
a) 2
b) 4
R: a
```

- Place `@` metadata before the first question. Use `%` for comments. Separate questions with `---`; a `T:` topic applies to later questions until it changes.
- Start each prompt with `P:`. Continue on subsequent lines as needed. Wrap code blocks in triple backticks to preserve indentation and any lines that resemble field markers. Single backticks mark inline code.
- Use at least two distinct options labeled `a)` through `h)`. Give the matching lowercase letter or a comma-separated list in `R:`. For example, `R: a,c` requires both choices.
- Put a reviewed explanation after the answer as `E: Texto de la explicación`. Keep the original option order for references such as «todas las anteriores» or «a y b».
