"use strict";

const $ = id => document.getElementById(id);
const letters = "abcdefgh";
const repository = "https://github.com/MarcosLorCar/iso2-shooting";
const modes = { practice: "Práctica", exam: "Examen", review: "Repaso de fallos" };
const selected = new Set();
const topics = new Set();
const cachedBanks = new Map();
let catalog;
let yearFilter = "";
let session;
let screen = "setup";
let contribution;
let revision = 0;
let loadingSession = false;

function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}

function save(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    $("notice").textContent = "No se pudo guardar la preferencia o el historial en este navegador.";
  }
}

const history = read("iso2-history", {});
const colorPreference = matchMedia("(prefers-color-scheme: dark)");
const storedTheme = read("iso2-theme", null);
if (["light", "dark"].includes(storedTheme)) document.documentElement.dataset.theme = storedTheme;

function updateThemeButton() {
  const theme = document.documentElement.dataset.theme;
  const dark = theme ? theme === "dark" : colorPreference.matches;
  $("theme").textContent = dark ? "Tema claro" : "Tema oscuro";
  $("theme").setAttribute("aria-label", dark ? "Activar tema claro" : "Activar tema oscuro");
  return dark;
}

$("theme").onclick = () => {
  const theme = updateThemeButton() ? "light" : "dark";
  document.documentElement.dataset.theme = theme;
  save("iso2-theme", theme);
  updateThemeButton();
};
colorPreference.addEventListener("change", updateThemeButton);
updateThemeButton();

function element(tag, value = "") {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function button(label, action, pressed) {
  const node = element("button", label);
  node.type = "button";
  node.onclick = action;
  if (pressed !== undefined) node.setAttribute("aria-pressed", pressed);
  return node;
}

function renderView() {
  const contributing = location.hash === "#aportar";
  for (const id of ["setup", "quiz", "results", "contribute"]) {
    $(id).hidden = id !== (contributing ? "contribute" : screen);
  }
  $("nav-study").removeAttribute("aria-current");
  $("nav-contribute").removeAttribute("aria-current");
  $(contributing ? "nav-contribute" : "nav-study").setAttribute("aria-current", "page");
}

window.addEventListener("hashchange", renderView);
renderView();

function validYear(year) {
  return /^\d{4}-\d{2}$/.test(year) &&
    (Number(year.slice(0, 4)) + 1) % 100 === Number(year.slice(-2));
}

function visibleBanks() {
  return catalog.banks.filter(bank => !yearFilter || bank.year === yearFilter);
}

function activeBanks() {
  return visibleBanks().filter(bank => selected.has(bank.id));
}

function renderStart() {
  const years = [["", "Todos los cursos"], ...catalog.years.map(year => [year, year])];
  $("years").replaceChildren(...years.map(([year, label], index) => button(label, () => {
    yearFilter = year;
    renderStart();
    $("years").children[index].focus();
  }, year === yearFilter)));
  $("banks").replaceChildren(...visibleBanks().map((bank, index) => {
    const card = element("div");
    card.className = "bank-card";
    const label = element("label");
    const toggle = element("input");
    toggle.type = "checkbox";
    toggle.checked = selected.has(bank.id);
    toggle.onchange = () => {
      if (toggle.checked) selected.add(bank.id);
      else selected.delete(bank.id);
      renderStart();
      $("banks").children[index].querySelector("input").focus();
    };
    const details = element("span", bank.title);
    details.append(element("small", [`${bank.question_count} preguntas`, bank.source].filter(Boolean).join(" · ")));
    label.append(toggle, details);
    const solo = button("Solo este", () => {
      selected.clear();
      selected.add(bank.id);
      renderStart();
      $("banks").children[index].querySelector("button").focus();
    });
    solo.setAttribute("aria-label", `Seleccionar solo ${bank.title}`);
    card.append(label, solo);
    return card;
  }));
  const availableTopics = [...new Set(activeBanks().flatMap(bank => bank.topics))].sort();
  for (const topic of topics) {
    if (!availableTopics.includes(topic)) topics.delete(topic);
  }
  $("topics").replaceChildren(button("Todos los temas", () => {
    topics.clear();
    renderStart();
    $("topics").firstElementChild.focus();
  }, !topics.size), ...availableTopics.map((topic, index) => button(topic, () => {
    if (topics.has(topic)) topics.delete(topic);
    else topics.add(topic);
    renderStart();
    $("topics").children[index + 1].focus();
  }, topics.has(topic))));
  $("review-count").textContent = `${Object.values(history).filter(item => item.pending).length} pendientes en el historial`;
  $("start").disabled = loadingSession || !activeBanks().length;
}

for (const id of ["all", "none"]) {
  $(id).onclick = () => {
    for (const bank of visibleBanks()) {
      if (id === "all") selected.add(bank.id);
      else selected.delete(bank.id);
    }
    renderStart();
  };
}

const directives = new Set("titulo curso grupo fuente autor tiempo penalizacion preguntas reparto".split(" "));

function splitPrompt(value, aiken) {
  const clean = text => text.trimStart().replace(/^pregunta\s*:\s*/i, "");
  const prompt = clean(value);
  const marker = /^\[([^\]\n]+)\]\s*/.exec(prompt) ||
    (aiken && /^([a-z0-9]+(?:\s*-\s*L\d+)?\s*-\s*Q\d+)\s*[-–—:]?\s*/i.exec(prompt));
  return marker ? [marker[1], clean(prompt.slice(marker[0].length))] : ["", prompt];
}

function normalizeTopic(value) {
  const topic = /^L(\d+)$/i.exec(value);
  return topic ? "L" + String(Number(topic[1])).padStart(2, "0") : value || "General";
}

const aikenOptionRe = /^([a-h])[.):]\s*(.*)$/i;
const aikenNumOptionRe = /^([1-8])[.):]\s+(.+)$/;
const inlineAnswerRe = /\s+((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)\s*$/i;
const leadingAnswerIdRe = /^((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)\s+([a-z0-9]+(?:\s*-\s*L\d+)?\s*-\s*Q\d+\b.*)$/i;
const leadingAnswerGapRe = /^((?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*)(?:\t| {2,})(\S.*)$/i;
const markdownHeadingRe = /^#{1,6}\s+\S/;
const inlineOptionMarkerRe = /(^|\s)([a-h])([.):])(?=\s)/gi;

function splitInlineAiken(raw, nextLetter = "a", nextLine = "", hasOptions = false) {
  const line = raw.trim();
  if (!line) return [raw];
  const lead = leadingAnswerIdRe.exec(line) || leadingAnswerGapRe.exec(line);
  if (lead) return [lead[1].trim(), ...splitInlineAiken(lead[2], "a", nextLine, false)];
  const answerMatch = inlineAnswerRe.exec(line);
  let trailingAnswer = answerMatch && answerMatch.index > 0 ? answerMatch[1].trim() : "";
  const body = trailingAnswer ? line.slice(0, answerMatch.index).trimEnd() : line;

  const candidates = [];
  for (const match of body.matchAll(inlineOptionMarkerRe)) {
    const letter = match[2];
    candidates.push({
      pos: match.index + match[1].length,
      letter: letter.toLowerCase(),
      upper: letter === letter.toUpperCase(),
      sep: match[3],
    });
  }
  let best = null;
  const startLetters = nextLetter === "a" ? ["a"] : ["a", nextLetter];
  for (const startCh of startLetters) {
    for (const sep of [".", ")", ":"]) {
      for (const upper of [true, false]) {
        const filtered = candidates.filter(c => c.upper === upper && c.sep === sep);
        const starts = [];
        filtered.forEach((c, idx) => {
          if (c.letter === startCh && (startCh === "a" || c.pos === 0)) starts.push(idx);
        });
        for (let i = starts.length - 1; i >= 0; i--) {
          const si = starts[i];
          const seq = [filtered[si]];
          let expected = startCh.charCodeAt(0) + 1;
          for (let j = si + 1; j < filtered.length; j++) {
            if (filtered[j].letter.charCodeAt(0) === expected) {
              seq.push(filtered[j]);
              expected++;
            }
          }
          if (seq.length >= 2) {
            if (!best || seq.length > best.length) best = seq;
            break;
          }
        }
      }
    }
  }

  if (best) {
    if (best[0].pos > 0) {
      const wideGap = /(?:\t| {2,})$/.test(body.slice(0, best[0].pos));
      if (!trailingAnswer && !wideGap) best = null;
    } else if (!trailingAnswer) {
      const nextOpt = aikenOptionRe.exec(nextLine);
      if (nextOpt && nextOpt[1].toLowerCase() === best[1].letter) best = null;
    }
  }

  if (trailingAnswer && !best && !hasOptions && !aikenOptionRe.test(body)) trailingAnswer = "";
  if (!best && !trailingAnswer) return [raw];

  const parts = [];
  if (best) {
    const prefix = body.slice(0, best[0].pos).trim();
    if (prefix) parts.push(prefix);
    best.forEach((entry, idx) => {
      const end = idx + 1 < best.length ? best[idx + 1].pos : body.length;
      parts.push(body.slice(entry.pos, end).trim());
    });
  } else if (body) {
    parts.push(body);
  }
  if (trailingAnswer) parts.push(trailingAnswer);
  return parts;
}

function parseBank(text, aiken = false) {
  const metadata = {};
  const comments = [];
  const questions = [];
  const errors = [];
  const invalid = new Set();
  let topic = "General";
  let question;
  let field;
  let fence = 0;
  let numericOptions = false;
  const report = (line, message) => {
    errors.push(`Línea ${line}: ${message}`);
    if (question) invalid.add(question);
  };
  const fenceLength = value => /^(\x60{3,})[^\x60]*$/.exec(value.trim())?.[1].length ?? 0;

  function finish() {
    if (!question) return;
    const { stem, options, answers, line } = question;
    const keys = new Set(options.map(option => option.key));
    if (!stem.trim()) report(line, "Falta el enunciado.");
    if (options.length < 2 || options.some(option => !option.text.trim())) {
      report(line, "Se requieren al menos dos opciones no vacías.");
    }
    if (!answers.length || new Set(answers).size !== answers.length || answers.some(key => !keys.has(key))) {
      report(line, "La respuesta debe indicar opciones existentes y distintas.");
    }
    questions.push(question);
    question = undefined;
    field = undefined;
    numericOptions = false;
  }

  function begin(value, line) {
    finish();
    const [identifier, stem] = splitPrompt(value, aiken);
    const questionTopic = aiken ? normalizeTopic(/-\s*(L\d+)/i.exec(identifier)?.[1]) : topic;
    question = { line, identifier, stem, topic: questionTopic, options: [], answers: [], explanation: "" };
    field = [question, "stem"];
    fence = fenceLength(stem);
  }

  function append(raw) {
    const [target, key] = field;
    target[key] += (target[key] ? "\n" : "") + raw;
  }

  const rawLines = text.replace(/^\uFEFF/, "").split(/\r\n|\n|\r/);
  const nextNonempty = new Array(rawLines.length).fill("");
  if (aiken) {
    let upcoming = "";
    for (let index = rawLines.length - 1; index >= 0; index--) {
      nextNonempty[index] = upcoming;
      const stripped = rawLines[index].trim();
      if (stripped) upcoming = stripped;
    }
  }

  for (let index = 0; index < rawLines.length; index++) {
    const raw = rawLines[index];
    const number = index + 1;
    let segments;
    if (aiken && !fence) {
      const lastKey = question?.options.at(-1)?.key;
      const nextLetter = lastKey && lastKey < "h" ? String.fromCharCode(lastKey.charCodeAt(0) + 1) : "a";
      segments = splitInlineAiken(raw, nextLetter, nextNonempty[index], Boolean(question?.options.length));
    } else {
      segments = [raw];
    }
    for (const segment of segments) {
      const line = segment.trim();
      if (fence) {
        append(segment);
        if (/^\x60+$/.test(line) && line.length >= fence) fence = 0;
        continue;
      }
      if (field && (fence = fenceLength(line))) {
        append(segment);
        continue;
      }
      if (!aiken && line.startsWith("%")) {
        comments.push(line);
        continue;
      }
      if (!aiken && line.startsWith("@")) {
        const match = /^@([^:]+):\s*(.*)$/.exec(line);
        const key = match?.[1].trim();
        if (!question && !questions.length && directives.has(key)) metadata[key] = match[2];
        else report(number, `Directiva inesperada: ${line}`);
        continue;
      }
      if (!aiken && (line === "---" || line.startsWith("T:"))) {
        finish();
        if (line.startsWith("T:")) topic = normalizeTopic(line.slice(2).trim());
        continue;
      }
      if (!aiken && line.startsWith("P:")) {
        begin(line.slice(2), number);
        continue;
      }
      const option = (aiken ? aikenOptionRe : /^([a-h])\)\s*(.*)$/i).exec(line);
      let numOption = null;
      if (aiken && !option && question) {
        const candidate = aikenNumOptionRe.exec(line);
        if (candidate && (
          (!question.options.length && candidate[1] === "1") ||
          (numericOptions && Number(candidate[1]) === question.options.length + 1)
        )) {
          numOption = candidate;
        }
      }
      const answer = (aiken ? /^(?:ANSWER|RESPUESTA)\s*:\s*(.*)$/i : /^R:\s*(.*)$/i).exec(line);
      const explanation = !aiken && line.startsWith("E:");
      if (option || numOption || answer || explanation) {
        if (!question) {
          report(number, "Hay un campo sin enunciado.");
        } else if (option) {
          if (aiken && numericOptions && option[1].toLowerCase() === "a") {
            question.options.forEach((item, idx) => {
              question.stem += (question.stem ? "\n" : "") + `${idx + 1}. ${item.text}`;
            });
            question.options = [];
            numericOptions = false;
          }
          const entry = { key: option[1].toLowerCase(), text: option[2] };
          if (question.options.some(item => item.key === entry.key)) report(number, `Opción repetida: ${entry.key}.`);
          question.options.push(entry);
          field = [entry, "text"];
          fence = fenceLength(entry.text);
        } else if (numOption) {
          numericOptions = true;
          const entry = { key: "abcdefgh"[Number(numOption[1]) - 1], text: numOption[2] };
          question.options.push(entry);
          field = [entry, "text"];
          fence = fenceLength(entry.text);
        } else if (answer) {
          if (question.answers.length) report(number, "Respuesta repetida.");
          question.answers = answer[1].toLowerCase().split(",").map(rawKey => {
            const tok = rawKey.trim().replace(/[.)]+$/, "");
            return aiken && /^[1-8]$/.test(tok) ? "abcdefgh"[Number(tok) - 1] : tok;
          });
          field = undefined;
          if (aiken) finish();
        } else {
          question.explanation = line.slice(2).trimStart();
          field = [question, "explanation"];
          fence = fenceLength(question.explanation);
        }
      } else if (aiken && !question && markdownHeadingRe.test(line)) {
        continue;
      } else if (aiken && line && (!question || splitPrompt(line, true)[0])) {
        if (question && !question.identifier && !question.options.length && !question.answers.length) {
          question = undefined;
          field = undefined;
        }
        begin(line, number);
      } else if (field) {
        append(segment);
      } else if (line) {
        report(number, "Texto fuera de un campo.");
      }
    }
  }
  if (fence) report(question.line, "Hay un bloque de código sin cerrar.");
  finish();
  return { metadata, comments, questions: questions.filter(item => !invalid.has(item)), errors };
}

async function hashStem(stem) {
  const [, prompt] = splitPrompt(stem.normalize("NFKC"), true);
  // Match Python's Unicode casefold before keeping letters and numbers.
  const normalized = Array.from(prompt, character => {
    if (character === "ı") return character;
    if (character === "ẞ") return "ss";
    const upper = character.toUpperCase();
    return /\p{Script=Cherokee}/u.test(character) ? upper : upper.toLowerCase();
  }).join("").replace(/[^\p{L}\p{N}]/gu, "");
  return digest(normalized);
}

async function digest(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(bytes).slice(0, 6), byte => byte.toString(16).padStart(2, "0")).join("");
}

async function fetchBank(bank) {
  if (!cachedBanks.has(bank.id)) {
    const version = bank.sha256 ? `?v=${encodeURIComponent(bank.sha256.slice(0, 12))}` : "";
    const response = await fetch(`./${bank.path}${version}`);
    if (!response.ok) throw new Error(`No se pudo cargar ${bank.title} (HTTP ${response.status}).`);
    const parsed = parseBank(await response.text());
    if (parsed.errors.length) throw new Error(`${bank.title}: ${parsed.errors[0]}`);
    const questions = await Promise.all(parsed.questions.map(async question => ({
      ...question,
      historyKey: await digest(JSON.stringify([bank.id, await hashStem(question.stem),
        question.options.map(option => [option.key, option.text.trim()]), question.answers.slice().sort()])),
    })));
    cachedBanks.set(bank.id, questions);
  }
  return cachedBanks.get(bank.id);
}

function shuffled(items) {
  const result = [...items];
  for (let index = result.length - 1; index > 0; index--) {
    const other = Math.floor(Math.random() * (index + 1));
    [result[index], result[other]] = [result[other], result[index]];
  }
  return result;
}

function orderSensitive(question) {
  const references = /anteriores|lo anterior|\bninguna (?:es|de)\b|\btodas (?:las respuestas|las opciones|son)\b|\blas (?:tres|dos|otras)\b|\b(?:ambas|ambos|both|above)\b|\b(?:none|all) of\b|\b[a-h]\)?\s*(?:[,/]\s*|\s+(?:y|e|o|u|and|or)\s+)[a-h]\b/iu;
  return [question.stem, ...question.options.map(option => option.text)].some(value => references.test(value));
}

function syncModeFields() {
  const exam = new FormData($("settings")).get("mode") === "exam";
  $("exam-options").hidden = !exam;
  $("penalty").disabled = !exam;
  $("minutes").disabled = !exam;
}

$("modes").addEventListener("change", syncModeFields);
syncModeFields();

$("settings").onsubmit = async event => {
  event.preventDefault();
  if (loadingSession) return;
  loadingSession = true;
  $("setup-error").textContent = "";
  $("start").disabled = true;
  const mode = new FormData(event.currentTarget).get("mode");
  const count = $("count").valueAsNumber;
  const penalty = $("penalty").valueAsNumber;
  const minutes = $("minutes").valueAsNumber;
  const shuffle = $("shuffle").checked;
  const filters = new Set(topics);
  try {
    const bankQuestions = (await Promise.all(activeBanks().map(fetchBank))).flat();
    const eligible = bankQuestions.filter(question =>
      (!filters.size || filters.has(question.topic)) && (mode !== "review" || history[question.historyKey]?.pending));
    if (!eligible.length) throw new Error("No hay preguntas para esta selección y este modo.");
    const questions = shuffled(eligible).slice(0, count).map(question => ({
      ...question,
      options: shuffle && !orderSensitive(question) ? shuffled(question.options) : question.options,
      marked: new Set(),
      checked: false,
    }));
    session = { questions, mode, penalty, index: 0 };
    if (mode === "exam") {
      session.deadline = Date.now() + minutes * 60_000;
      session.interval = setInterval(updateTimer, 250);
      updateTimer();
    }
    $("timer").hidden = mode !== "exam";
    $("quiz-title").textContent = modes[mode];
    $("finish").textContent = mode === "exam" ? "Entregar examen" : "Terminar sesión";
    screen = "quiz";
    renderView();
    renderQuestion(true);
  } catch (error) {
    $("setup-error").textContent = error.message;
  } finally {
    loadingSession = false;
    $("start").disabled = !activeBanks().length;
  }
};

function updateTimer() {
  const seconds = Math.max(0, Math.ceil((session.deadline - Date.now()) / 1000));
  $("timer").textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  if (!seconds) finish(true);
}

function appendInline(container, value) {
  for (const part of value.split(/(\x60[^\x60\n]+\x60)/g)) {
    container.append(part.startsWith("\x60") && part.endsWith("\x60") && part.length > 2
      ? element("code", part.slice(1, -1)) : document.createTextNode(part));
  }
}

function format(container, value) {
  container.replaceChildren();
  let block = null;
  let fence = 0;
  let prose = [];
  for (const line of value.trim().split("\n")) {
    const marker = /^(\x60{3,})[^\x60]*$/.exec(line.trim());
    if (marker && (block === null || (marker[1].length >= fence && marker[1] === line.trim()))) {
      if (block === null) {
        appendInline(container, prose.join("\n"));
        prose = [];
        block = [];
        fence = marker[1].length;
      } else {
        const pre = element("span");
        pre.className = "code-block";
        pre.append(element("code", block.join("\n")));
        container.append(pre);
        block = null;
      }
    } else {
      (block ?? prose).push(line);
    }
  }
  appendInline(container, (block ?? prose).join("\n"));
}

function correct(question) {
  return question.marked.size === question.answers.length && question.answers.every(key => question.marked.has(key));
}

function record(question) {
  const previous = history[question.historyKey] ?? { correct: 0, wrong: 0 };
  const success = correct(question);
  history[question.historyKey] = {
    correct: previous.correct + Number(success),
    wrong: previous.wrong + Number(!success),
    pending: !success,
    updatedAt: new Date().toISOString(),
  };
}

function current() {
  return session.questions[session.index];
}

function selectOption(index, keyboard = false) {
  const question = current();
  const option = question.options[index];
  if (!option || question.checked) return;
  if (question.marked.has(option.key)) question.marked.delete(option.key);
  else {
    if (question.answers.length === 1) question.marked.clear();
    question.marked.add(option.key);
  }
  renderQuestion();
  (keyboard ? $("question-title") : $("options").children[index])?.focus();
}

function goTo(index) {
  if (index >= 0 && index < session.questions.length) {
    session.index = index;
    renderQuestion(true);
  }
}

function renderQuestion(focus = false) {
  const question = current();
  $("question-title").textContent = `Pregunta ${session.index + 1} de ${session.questions.length}`;
  format($("stem"), question.stem);
  $("options").replaceChildren(...question.options.map((option, index) => {
    const marked = question.marked.has(option.key);
    const choice = button("", () => selectOption(index), marked);
    const content = element("span");
    format(content, option.text);
    choice.append(element("strong", `${letters[index]})`), content);
    if (question.checked) {
      const answer = question.answers.includes(option.key);
      choice.disabled = true;
      if (answer || marked) {
        const cls = answer ? "correct" : "incorrect";
        choice.classList.add(cls);
        const badge = element("span", answer ? (marked ? "✓ Tu respuesta" : "✓ Correcta") : "✗ Tu respuesta");
        badge.className = `option-badge ${cls}`;
        choice.append(badge);
        choice.setAttribute("aria-label", `${letters[index]}) ${option.text} · ${answer ? "correcta" : "tu respuesta, incorrecta"}`);
      }
    }
    return choice;
  }));
  const fb = $("feedback");
  fb.className = "";
  if (question.checked) {
    const ok = correct(question);
    const rightLabels = question.options
      .map((option, index) => (question.answers.includes(option.key) ? `${letters[index]})` : null))
      .filter(Boolean)
      .join(", ");
    fb.className = ok ? "feedback-ok" : "feedback-ko";
    fb.textContent = ok
      ? "✓ ¡Respuesta correcta!"
      : `✗ Respuesta incorrecta · La correcta era ${rightLabels}`;
  } else {
    fb.textContent = question.answers.length > 1 ? "Puedes marcar varias opciones." : "";
  }
  format($("explanation"), question.checked ? question.explanation : "");
  $("previous").disabled = session.index === 0;
  $("clear").disabled = question.checked || !question.marked.size;
  const check = session.mode !== "exam" && !question.checked;
  const last = session.index === session.questions.length - 1;
  $("next").textContent = check ? "Comprobar" : last ? $("finish").textContent : "Siguiente";
  $("next").disabled = false;
  $("question-grid").replaceChildren(...session.questions.map((item, index) => {
    const node = button(index + 1, () => goTo(index));
    const state = item.checked ? (correct(item) ? "correcta" : "incorrecta") : item.marked.size ? "marcada" : "sin marcar";
    node.setAttribute("aria-label", `Pregunta ${index + 1}, ${state}`);
    if (index === session.index) node.setAttribute("aria-current", "step");
    if (item.checked) node.classList.add(correct(item) ? "correct" : "incorrect");
    else if (item.marked.size) node.classList.add("selected");
    return node;
  }));
  if (focus) $("question-title").focus();
}

function clearChoice() {
  if (current().checked) return;
  current().marked.clear();
  renderQuestion(true);
}

function advance() {
  const question = current();
  if (session.mode !== "exam" && !question.checked) {
    if (!question.marked.size) {
      $("feedback").textContent = "Marca una opción antes de comprobar la respuesta.";
      return;
    }
    question.checked = true;
    record(question);
    save("iso2-history", history);
    renderQuestion();
  } else if (session.index + 1 === session.questions.length) {
    finish();
  } else {
    goTo(session.index + 1);
  }
}

function finish(expired = false) {
  if (screen !== "quiz") return;
  clearInterval(session.interval);
  const answered = session.questions.filter(question => session.mode === "exam" ? question.marked.size : question.checked);
  if (session.mode === "exam") {
    answered.forEach(record);
    save("iso2-history", history);
  }
  const hits = answered.filter(correct).length;
  const failures = answered.length - hits;
  const total = session.questions.length;
  const score = (hits - (session.penalty ? failures / session.penalty : 0)) / total * 10;
  $("grade").textContent = `${new Intl.NumberFormat("es", { maximumFractionDigits: 2 }).format(score)} / 10`;
  $("grade").hidden = session.mode !== "exam";
  $("summary").textContent = `${expired ? "Se agotó el tiempo. " : ""}${hits} aciertos · ${failures} fallos · ${total - answered.length} sin responder`;
  screen = "results";
  renderView();
  if (!$("results").hidden) $("restart").focus();
}

$("previous").onclick = () => goTo(session.index - 1);
$("next").onclick = advance;
$("clear").onclick = clearChoice;
$("finish").onclick = () => finish();
$("restart").onclick = () => {
  screen = "setup";
  renderStart();
  renderView();
  $("start").focus();
};
$("copy-question").onclick = async () => {
  const question = current();
  const contents = [question.stem.trim(), ...question.options.map((option, index) => `${letters[index]}) ${option.text.trim()}`)];
  try {
    await navigator.clipboard.writeText(contents.join("\n"));
    $("notice").textContent = "Pregunta copiada.";
  } catch {
    $("notice").textContent = "No se pudo copiar la pregunta.";
  }
};

document.addEventListener("keydown", event => {
  if ($("quiz").hidden || event.ctrlKey || event.altKey || event.metaKey || event.isComposing ||
    event.target.closest("input, textarea, select, [contenteditable], a")) return;
  const key = event.key.toLowerCase();
  if (key === "enter" && event.target.closest("button") && !event.target.closest("#options")) return;
  if (/^[a-h1-8]$/.test(key)) selectOption(/[1-8]/.test(key) ? Number(key) - 1 : letters.indexOf(key), true);
  else if (key === "enter") advance();
  else if (key === "arrowleft") goTo(session.index - 1);
  else if (key === "arrowright") goTo(session.index + 1);
  else if (key === "delete" || key === "backspace") clearChoice();
  else return;
  event.preventDefault();
});

function detectGroup(question) {
  if (!/^[a-z0-9]+(?:\s*-\s*L\d+)?\s*-\s*Q\d+$/i.test(question.identifier || "")) return "otros";
  const group = question.identifier.split("-", 1)[0].trim().toUpperCase();
  return group === "BCO2" ? "BC02" : group;
}

function serialize(questions, metadata, comments) {
  const header = [...comments, ...Object.entries(metadata).map(([key, value]) => `@${key}: ${value}`)].join("\n");
  const blocks = questions.map(question => [
    question.topic && `T: ${question.topic}`,
    `P: ${question.identifier ? `[${question.identifier}] ` : ""}${question.stem.trim()}`,
    ...question.options.map(option => `${option.key}) ${option.text.trim()}`),
    `R: ${question.answers.join(",")}`,
    question.explanation && `E: ${question.explanation.trim()}`,
  ].filter(Boolean).join("\n"));
  return [header, blocks.join("\n---\n")].filter(Boolean).join("\n\n") + "\n";
}

async function validateContribution() {
  const currentRevision = ++revision;
  contribution = null;
  const actions = ["open-issue", "download"];
  actions.forEach(id => { $(id).disabled = true; });
  $("output").value = "";
  $("warnings").replaceChildren();
  $("bank-mode-note").textContent = "";
  const input = $("input").value;
  if (!input.trim()) {
    $("validation").textContent = "Introduce las preguntas para validarlas.";
    return;
  }
  $("validation").textContent = "Validando…";
  const canonical = /^\s*(?:@[a-z]+:|[PT]:)/m.test(input) &&
    !/^\s*(?:ANSWER|RESPUESTA)\s*:/im.test(input) &&
    !/(?:^|\s)(?:ANSWER|RESPUESTA)\s*:\s*[a-h1-8](?:\s*,\s*[a-h1-8])*\s*$/im.test(input);
  const parsed = parseBank(input, !canonical);
  const metadata = parsed.metadata;
  const year = $("year").value.trim() || metadata.curso || "";
  const detectedGroups = [...new Set(parsed.questions.map(detectGroup))];
  const metaGroup = (metadata.grupo || "").trim();
  const effectiveGroups = detectedGroups.length === 1 && detectedGroups[0] === "otros" && metaGroup
    ? [metaGroup]
    : detectedGroups;
  const group = effectiveGroups.length === 1 ? effectiveGroups[0] : "";
  const errors = [...parsed.errors];
  if (!validYear(year)) errors.push("Indica un curso académico válido (por ejemplo, 2026-27).");
  if (!parsed.questions.length) errors.push("No se encontraron preguntas.");
  if (!catalog) errors.push("El catálogo no está disponible para comprobar duplicados.");
  const accepted = [];
  let duplicates = 0;
  try {
    const hashes = await Promise.all(parsed.questions.map(question => hashStem(question.stem)));
    const known = new Set((catalog?.banks ?? []).flatMap(bank => bank.question_hashes));
    parsed.questions.forEach((question, index) => {
      const hash = hashes[index];
      if (known.has(hash)) {
        duplicates++;
        errors.push(`Línea ${question.line}: enunciado duplicado; se excluye del archivo.`);
      } else {
        known.add(hash);
        accepted.push(question);
      }
    });
  } catch {
    errors.push("No se pudo calcular SHA-256. Abre el simulador mediante HTTPS.");
  }
  if (revision !== currentRevision) return;
  const outputGroup = group || "otros";
  const output = serialize(accepted, {
    ...metadata,
    titulo: metadata.titulo || `ISO II (${year}) — Grupo ${outputGroup}`,
    curso: year,
    grupo: outputGroup,
  }, parsed.comments);
  if (accepted.length) {
    const check = parseBank(output);
    if (check.errors.length || check.questions.length !== accepted.length) {
      errors.push("El texto convertido contiene campos ambiguos. Revisa los marcadores y los bloques de código.");
    }
  }
  $("output").value = accepted.length ? output : "";
  const blockingErrors = errors.length - duplicates;
  $("validation").textContent = [
    `${accepted.length} ${accepted.length === 1 ? "válida" : "válidas"}`,
    `${duplicates} ${duplicates === 1 ? "duplicada omitida" : "duplicadas omitidas"}`,
    `${blockingErrors} ${blockingErrors === 1 ? "error" : "errores"}`,
  ].join(" · ") + (blockingErrors ? " — corrige los errores para activar el envío." : "");
  const notes = [];
  if (effectiveGroups.length === 1) {
    notes.push(`Grupo detectado: ${effectiveGroups[0]}.`);
  } else if (effectiveGroups.length > 1) {
    notes.push(`Grupos detectados: ${effectiveGroups.join(", ")} (el bot los separará automáticamente en sus bancos).`);
  }
  for (const g of effectiveGroups) {
    const existing = catalog?.banks?.find(bank => bank.year === year && bank.group.toLowerCase() === g.toLowerCase());
    if (existing) {
      notes.push(`El banco ${existing.year}/${existing.group} ya existe (${existing.question_count} preguntas): las nuevas se añadirán al final.`);
    }
  }
  $("bank-mode-note").textContent = notes.join(" ");
  $("warnings").replaceChildren(...errors.map(error => element("li", error)));
  if (accepted.length && blockingErrors === 0) {
    const nameSource = group || "preguntas";
    const name = nameSource.normalize("NFKD").replace(/[^\x00-\x7F]/g, "").replace(/[^a-z0-9_-]+/gi, "-").replace(/^[-_]+|[-_]+$/g, "").slice(0, 64);
    contribution = { output, year, group, filename: `${name || "preguntas"}.txt` };
    actions.forEach(id => { $(id).disabled = false; });
  }
}

async function ingestFile(file) {
  if (!file) return;
  if (!/\.(?:txt|md)$/i.test(file.name)) {
    $("notice").textContent = "Selecciona un archivo .txt o .md.";
    return;
  }
  try {
    $("input").value = await file.text();
    $("notice").textContent = "";
    await validateContribution();
  } catch {
    $("notice").textContent = "No se pudo leer el archivo.";
  }
}

$("input").addEventListener("input", validateContribution);
$("year").addEventListener("change", validateContribution);
$("file").onchange = () => ingestFile($("file").files[0]);
$("drop-zone").ondragover = event => {
  if (!Array.from(event.dataTransfer.types).includes("Files")) return;
  event.preventDefault();
  $("drop-zone").classList.add("dragging");
};
$("drop-zone").ondragleave = () => $("drop-zone").classList.remove("dragging");
$("drop-zone").ondrop = event => {
  if (!event.dataTransfer.files.length) return;
  event.preventDefault();
  $("drop-zone").classList.remove("dragging");
  ingestFile(event.dataTransfer.files[0]);
};

function download() {
  const link = element("a");
  link.href = URL.createObjectURL(new Blob([contribution.output], { type: "text/plain;charset=utf-8" }));
  link.download = contribution.filename;
  link.click();
  const url = link.href;
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

$("download").onclick = download;
$("open-issue").onclick = async () => {
  const params = new URLSearchParams({
    template: "add-questions.yml",
    curso: contribution.year,
  });
  const encoded = encodeURIComponent(contribution.output);
  if (encoded.length <= 4500) {
    params.set("preguntas", contribution.output);
    $("notice").textContent = "Formulario abierto en GitHub con las preguntas ya rellenadas.";
  } else {
    try {
      await navigator.clipboard.writeText(contribution.output);
      $("notice").textContent = "Texto copiado al portapapeles: pégalo (Ctrl+V) en el campo Preguntas de GitHub.";
    } catch {
      $("notice").textContent = "No se pudo copiar automáticamente; copia el texto convertido o usa «Descargar .txt».";
    }
  }
  window.open(`${repository}/issues/new?${params.toString()}`, "_blank", "noopener");
};

async function initialize() {
  try {
    const response = await fetch("./catalog.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (data.schema_version !== 1 || !Array.isArray(data.banks) || !Array.isArray(data.years)) {
      throw new Error("formato no compatible");
    }
    catalog = data;
    for (const bank of catalog.banks) selected.add(bank.id);
    $("count").value = catalog.defaults.preguntas;
    $("penalty").value = catalog.defaults.penalizacion;
    $("minutes").value = catalog.defaults.tiempo;
    $("catalog-status").textContent = `${catalog.total_questions} preguntas disponibles en ${catalog.banks.length} bancos.`;
    renderStart();
  } catch (error) {
    $("catalog-status").textContent = `No se pudo cargar el catálogo (${error.message}). Recarga la página para volver a intentarlo.`;
  }
  validateContribution();
}

initialize();
