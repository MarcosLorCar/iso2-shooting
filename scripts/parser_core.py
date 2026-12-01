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


def _parse(text, aiken):
    result = ParseResult()
    topic = "General"
    current = None
    target = ""
    fence = None
    option_pattern = AIKEN_OPTION if aiken else re.compile(r"^([a-h])\)\s*(.*)$", re.I)
    answer_pattern = re.compile(r"^(?:ANSWER|RESPUESTA)\s*:\s*(.*)$" if aiken else r"^R:\s*(.*)$", re.I)

    def error(code, line, message):
        result.diagnostics.append(Diagnostic("error", code, line, message))

    def finish():
        nonlocal current, target
        if current is None:
            return
        current.prompt = current.prompt.strip()
        current.options = {key: value.strip() for key, value in current.options.items()}
        current.explanation = current.explanation.strip()
        result.questions.append(current)
        current, target = None, ""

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

    for number, raw in enumerate(text.removeprefix("\ufeff").splitlines(), 1):
        line = raw.strip()
        if fence:
            append(raw)
            if re.fullmatch(r"`{%d,}" % fence, line):
                fence = None
            continue
        if current and target:
            open_fence(line)
            if fence:
                append(raw)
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
        answer = answer_pattern.fullmatch(line)
        if option or answer or (not aiken and line.startswith("E:")):
            if current is None:
                error("orphan_field", number, f"Question field without a prompt: {line}")
                continue
            if option:
                target = option[1].lower()
                if target in current.options:
                    error("duplicate_option", number, f"Repeated option {target}")
                current.options[target] = option[2]
                open_fence(option[2])
            elif answer:
                if current.answer:
                    error("duplicate_answer", number, "Repeated answer")
                current.answer = ",".join(letter.strip().lower() for letter in answer[1].split(","))
                target = ""
                if aiken:
                    finish()
            else:
                current.explanation = line[2:].lstrip()
                target = "explanation"
                open_fence(current.explanation)
            continue
        if aiken and line and (current is None or
                               (current.options and split_prompt(line, aiken=True)[0])):
            finish()
            identifier, prompt = split_prompt(line, aiken=True)
            match = re.search(r"-\s*(L\d+)", identifier, re.I)
            current = Question(prompt, topic=normalize_topic(match[1]) if match else "General",
                               id=identifier, line=number)
            target = "prompt"
            open_fence(prompt)
        elif current and target:
            append(raw)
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
