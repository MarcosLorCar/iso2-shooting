"""Read and validate ISO II banks without third-party dependencies."""

from dataclasses import dataclass, field
import hashlib
import re
import unicodedata

YEAR_PATTERN = r"[0-9]{4}-[0-9]{2}"
GROUP_PATTERN = r"[A-Za-z0-9][A-Za-z0-9_-]*"
DIRECTIVES = frozenset(
    "titulo curso grupo fuente autor tiempo penalizacion preguntas reparto".split()
)
DEFAULTS = {"preguntas": 50, "penalizacion": 3, "tiempo": 45}
ID = re.compile(r"[A-Z0-9]+(?:\s*-\s*L\d+)?\s*-\s*Q\d+", re.I)
BRACKET_ID = re.compile(r"^\[([^\]\n]+)\]\s*")
NOISE = re.compile(r"^pregunta\s*:\s*", re.I)
AIKEN_OPTION = re.compile(r"^([a-h])[.):]\s*(.*)$", re.I)
AIKEN_NUM_OPTION = re.compile(r"^([1-8])[.):]\s+(.+)$")
INLINE_ANSWER = re.compile(r"\s+((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)\s*$", re.I)
LEADING_ANSWER_ID = re.compile(
    rf"^((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)\s+({ID.pattern}\b.*)$",
    re.I,
)
LEADING_ANSWER_GAP = re.compile(
    r"^((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)(?:\t| {2,})(\S.*)$",
    re.I,
)
MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+\S")
INLINE_OPTION_MARKER = re.compile(r"(^|\s)([a-h])([.):])(?=\s)", re.I)


@dataclass
class Question:
    prompt: str
    options: dict[str, str] = field(default_factory=dict)
    answer: str = ""
    topic: str = "General"
    id: str = ""
    explanation: str = ""
    line: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    line: int
    message: str

    def __str__(self):
        return f"{self.line}: {self.severity}: {self.message}"


@dataclass
class ParseResult:
    questions: list[Question] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)

    @property
    def errors(self):
        return [item for item in self.diagnostics if item.severity == "error"]

    @property
    def warnings(self):
        return [item for item in self.diagnostics if item.severity == "warning"]


def split_prompt(text, aiken=False):
    text = NOISE.sub("", text.strip())
    match = BRACKET_ID.match(text)
    if aiken and not match:
        match = re.match(rf"^({ID.pattern})\s*[-–—:]?\s*", text, re.I)
    if match:
        return match[1], NOISE.sub("", text[match.end():])
    return "", text


def normalize_stem(text):
    _, prompt = split_prompt(unicodedata.normalize("NFKC", text), aiken=True)
    return "".join(char for char in prompt.casefold() if char.isalnum())


def stem_hash(text):
    return hashlib.sha256(normalize_stem(text).encode()).hexdigest()[:12]


def question_group(question):
    if not ID.fullmatch(question.id):
        return "otros"
    group = question.id.split("-", 1)[0].strip().upper()
    return "BC02" if group == "BCO2" else group


def normalize_topic(topic):
    match = re.fullmatch(r"L(\d+)", topic, re.I)
    return f"L{int(match[1]):02}" if match else topic


def deduplicate(questions):
    """Keep distinct options and answer keys even when stems match."""
    unique = []
    seen = set()
    for question in questions:
        key = (
            normalize_stem(question.prompt),
            tuple(sorted((letter, " ".join(unicodedata.normalize("NFKC", value).split()).casefold())
                         for letter, value in question.options.items())),
            question.answer,
            question.explanation,
        )
        if key not in seen:
            unique.append(question)
            seen.add(key)
    return unique, len(questions) - len(unique)


def validate_questions(questions, seen=None, source="", strict_dupes=False):
    """Validate question contents and optionally share a stem index across banks."""
    seen = {} if seen is None else seen
    diagnostics = []
    for question in questions:
        answers = question.answer.split(",")
        checks = [
            (not question.prompt.strip(), "empty_prompt", "Empty question prompt"),
            (len(question.options) < 2, "too_few_options", "Expected at least two options"),
            (any(not value.strip() for value in question.options.values()),
             "empty_option", "Empty option"),
            (not question.answer, "missing_answer", "Missing answer"),
            (question.answer and (len(set(answers)) != len(answers) or
             any(letter not in question.options for letter in answers)),
             "invalid_answer", f"Invalid answer: {question.answer}"),
        ]
        for failed, code, message in checks:
            if failed:
                diagnostics.append(Diagnostic("error", code, question.line, message))
        stem = normalize_stem(question.prompt)
        if stem and stem in seen:
            severity = "error" if strict_dupes else "warning"
            diagnostics.append(Diagnostic(
                severity, "duplicate_stem", question.line,
                f"Duplicate stem (first occurrence: {seen[stem]})",
            ))
        elif stem:
            seen[stem] = f"{source}:{question.line}" if source else f"line {question.line}"
    return diagnostics


def split_inline_aiken(raw, next_letter="a", next_line="", has_options=False):
    line = raw.strip()
    if not line:
        return [raw]
    lead = LEADING_ANSWER_ID.match(line) or LEADING_ANSWER_GAP.match(line)
    if lead:
        return [lead[1].strip(), *split_inline_aiken(lead[2], "a", next_line, False)]
    answer_match = INLINE_ANSWER.search(line)
    trailing_answer = answer_match[1].strip() if answer_match and answer_match.start() > 0 else ""
    body = line[:answer_match.start()].rstrip() if trailing_answer else line

    candidates = [
        (match.start() + len(match[1]), match[2].lower(), match[2].isupper(), match[3])
        for match in INLINE_OPTION_MARKER.finditer(body)
    ]
    best = None
    start_letters = ("a",) if next_letter == "a" else ("a", next_letter)
    for start_ch in start_letters:
        for sep in (".", ")", ":"):
            for is_upper in (True, False):
                filtered = [c for c in candidates if c[2] == is_upper and c[3] == sep]
                starts = [i for i, c in enumerate(filtered)
                          if c[1] == start_ch and (start_ch == "a" or c[0] == 0)]
                for si in reversed(starts):
                    seq = [filtered[si]]
                    expected = ord(start_ch) + 1
                    for c in filtered[si + 1:]:
                        if ord(c[1]) == expected:
                            seq.append(c)
                            expected += 1
                    if len(seq) >= 2:
                        if best is None or len(seq) > len(best):
                            best = seq
                        break

    if best:
        if best[0][0] > 0:
            wide_gap = bool(re.search(r"(?:\t| {2,})$", body[:best[0][0]]))
            if not trailing_answer and not wide_gap:
                best = None
        elif not trailing_answer:
            next_opt = AIKEN_OPTION.fullmatch(next_line)
            if next_opt and next_opt[1].lower() == best[1][1]:
                best = None

    if trailing_answer and not best and not has_options and not AIKEN_OPTION.fullmatch(body):
        trailing_answer = ""
    if not best and not trailing_answer:
        return [raw]

    parts = []
    if best:
        prefix = body[:best[0][0]].strip()
        if prefix:
            parts.append(prefix)
        for idx, (pos, _, _, _) in enumerate(best):
            end = best[idx + 1][0] if idx + 1 < len(best) else len(body)
            parts.append(body[pos:end].strip())
    elif body:
        parts.append(body)
    if trailing_answer:
        parts.append(trailing_answer)
    return parts


def _parse(text, aiken):
    result = ParseResult()
    topic = "General"
    current = None
    target = ""
    fence = None
    numeric_options = False
    option_pattern = AIKEN_OPTION if aiken else re.compile(r"^([a-h])\)\s*(.*)$", re.I)
    answer_pattern = re.compile(r"^(?:ANSWER|RESPUESTA)\s*:\s*(.*)$" if aiken else r"^R:\s*(.*)$", re.I)

    def error(code, line, message):
        result.diagnostics.append(Diagnostic("error", code, line, message))

    def finish():
        nonlocal current, target, numeric_options
        if current is None:
            return
        current.prompt = current.prompt.strip()
        current.options = {key: value.strip() for key, value in current.options.items()}
        current.explanation = current.explanation.strip()
        result.questions.append(current)
        current, target, numeric_options = None, "", False

    def open_fence(value):
        nonlocal fence
        marker = re.fullmatch(r"(`{3,})[^`]*", value.strip())
        if marker:
            fence = len(marker[1])

    def append(raw):
        if target in {"prompt", "explanation"}:
            previous = getattr(current, target)
            setattr(current, target, previous + ("\n" if previous else "") + raw)
        else:
            previous = current.options[target]
            current.options[target] = previous + ("\n" if previous else "") + raw

    raw_lines = text.removeprefix("\ufeff").splitlines()
    next_nonempty = [""] * len(raw_lines)
    if aiken:
        upcoming = ""
        for index in range(len(raw_lines) - 1, -1, -1):
            next_nonempty[index] = upcoming
            stripped = raw_lines[index].strip()
            if stripped:
                upcoming = stripped

    for index, raw in enumerate(raw_lines):
        number = index + 1
        if aiken and not fence:
            if current and current.options:
                last_key = next(reversed(current.options))
                next_letter = chr(ord(last_key) + 1) if last_key < "h" else "a"
            else:
                next_letter = "a"
            segments = split_inline_aiken(raw, next_letter, next_nonempty[index],
                                          bool(current and current.options))
        else:
            segments = (raw,)
        for segment in segments:
            line = segment.strip()
            if fence:
                append(segment)
                if re.fullmatch(r"`{%d,}" % fence, line):
                    fence = None
                continue
            if current and target:
                open_fence(line)
                if fence:
                    append(segment)
                    continue
            if not aiken and line.startswith("%"):
                result.comments.append(line[1:].strip())
                continue
            if not aiken and line.startswith("@"):
                key, colon, value = line[1:].partition(":")
                if colon and key.strip() in DIRECTIVES and not current and not result.questions:
                    result.metadata[key.strip()] = value.strip()
                else:
                    error("invalid_directive", number, f"Unexpected directive: {line}")
                continue
            if not aiken and (line.startswith("T:") or line == "---"):
                finish()
                if line.startswith("T:"):
                    topic = normalize_topic(line[2:].strip()) or "General"
                continue
            if not aiken and line.startswith("P:"):
                finish()
                identifier, prompt = split_prompt(line[2:])
                current = Question(prompt, topic=topic, id=identifier, line=number)
                target = "prompt"
                open_fence(prompt)
                continue
            option = option_pattern.fullmatch(line)
            num_option = None
            if aiken and not option and current is not None:
                candidate = AIKEN_NUM_OPTION.fullmatch(line)
                if candidate and (
                    (not current.options and candidate[1] == "1")
                    or (numeric_options and int(candidate[1]) == len(current.options) + 1)
                ):
                    num_option = candidate
            answer = answer_pattern.fullmatch(line)
            if option or num_option or answer or (not aiken and line.startswith("E:")):
                if current is None:
                    error("orphan_field", number, f"Question field without a prompt: {line}")
                    continue
                if option:
                    if aiken and numeric_options and option[1].lower() == "a":
                        for idx, val in enumerate(current.options.values(), 1):
                            current.prompt += ("\n" if current.prompt else "") + f"{idx}. {val}"
                        current.options.clear()
                        numeric_options = False
                    target = option[1].lower()
                    if target in current.options:
                        error("duplicate_option", number, f"Repeated option {target}")
                    current.options[target] = option[2]
                    open_fence(option[2])
                elif num_option:
                    numeric_options = True
                    target = chr(ord("a") + int(num_option[1]) - 1)
                    current.options[target] = num_option[2]
                    open_fence(num_option[2])
                elif answer:
                    if current.answer:
                        error("duplicate_answer", number, "Repeated answer")
                    tokens = []
                    for raw_tok in answer[1].split(","):
                        tok = raw_tok.strip().rstrip(".)").lower()
                        if aiken and tok in "12345678" and len(tok) == 1:
                            tok = chr(ord("a") + int(tok) - 1)
                        tokens.append(tok)
                    current.answer = ",".join(tokens)
                    target = ""
                    if aiken:
                        finish()
                else:
                    current.explanation = line[2:].lstrip()
                    target = "explanation"
                    open_fence(current.explanation)
                continue
            if aiken and current is None and MARKDOWN_HEADING.match(line):
                continue
            has_id = bool(aiken and line and split_prompt(line, aiken=True)[0])
            if aiken and line and (current is None or has_id):
                if current is not None and not current.id and not current.options and not current.answer:
                    current = None
                else:
                    finish()
                identifier, prompt = split_prompt(line, aiken=True)
                match = re.search(r"-\s*(L\d+)", identifier, re.I)
                current = Question(prompt, topic=normalize_topic(match[1]) if match else "General",
                                   id=identifier, line=number)
                target = "prompt"
                open_fence(prompt)
            elif current and target:
                append(segment)
            elif line:
                error("unexpected_text", number, f"Unexpected text: {line}")

    if fence:
        error("unclosed_fence", current.line, "Unclosed fenced code block")
    finish()
    result.diagnostics.extend(validate_questions(result.questions))
    return result


def parse_canonical(text):
    return _parse(text, aiken=False)


def parse_aiken(text):
    return _parse(text, aiken=True)


def format_canonical(questions, metadata=None, *, comments=()):
    lines = [f"% {comment}" for comment in comments]
    lines.extend(f"@{key}: {value}" for key, value in (metadata or {}).items())
    topic = None
    for question in questions:
        if question.topic != topic:
            topic = question.topic
            lines.extend(("", f"T: {topic}", ""))
        identifier = f"[{question.id}] " if question.id else ""
        lines.append(f"P: {identifier}{question.prompt}")
        lines.extend(f"{letter}) {option}" for letter, option in question.options.items())
        lines.append(f"R: {question.answer}")
        if question.explanation:
            lines.append(f"E: {question.explanation}")
        lines.extend(("---", ""))
    return "\n".join(lines).strip() + "\n"


def bank_metadata(year, group, source, title=None):
    return {
        "titulo": title or f"ISO II ({year}) — Grupo {group}",
        "curso": year,
        "grupo": group,
        "fuente": source,
        "tiempo": DEFAULTS["tiempo"],
        "penalizacion": DEFAULTS["penalizacion"],
        "preguntas": DEFAULTS["preguntas"],
    }


def group_topics(questions):
    topics = {}
    for question in questions:
        topics.setdefault(question.topic, []).append(question)
    return [question for topic in sorted(topics) for question in topics[topic]]
