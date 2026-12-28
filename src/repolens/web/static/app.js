"use strict";

// Everything from the model or the repo goes into the page as text, never as HTML.
//
// The body's data-phase says what the page shows: "loading" and "failed" (no repos),
// "working" (the steps of a Run come in) or "done" (an answer with its code).

const $ = (id) => document.getElementById(id);
const form = $("ask");
const question = $("question");
const submit = $("submit");
const apiKey = $("api-key");
const notice = $("notice");
const proof = $("proof");
const main = $("main");

// What the demo repos are for. A repo that isn't here shows its owner instead.
const ABOUT = {
  "fastapi/typer": ["Terminal apps", "Python"],
  "sindresorhus/ky": ["HTTP requests", "TypeScript"],
  "fastapi/sqlmodel": ["SQL databases", "Python"],
  "pallets/flask": ["Web apps", "Python"],
  "encode/httpx": ["HTTP requests", "Python"],
  "colinhacks/zod": ["Data validation", "TypeScript"],
};
const FIRST_REPO = "encode/httpx"; // open on load, if it is there
const COLOURS = 7; // --h1 to --h7 in the stylesheet

const state = {
  repos: [],
  repo: null,
  answer: null, // the answer on the page, or the one to go back to when a question fails
  live: false, // whether that answer came from a question asked on this page
  claim: 1, // the claim whose code is open, from 1
  citation: 0, // and which of its citations
};
let running = null; // the AbortController of the question being answered
let timer = null; // the next step of a replay

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined) continue;
    if (key === "class") node.className = value;
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}

const ICONS = { play: "M6 4l10 6-10 6z", out: "M8 4H4v12h12v-4M11 4h5v5M16 4l-8 8" };

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 20 20");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

const number = (n) => n.toLocaleString("en-US");
const plural = (n, word) => `${number(n)} ${word}${n === 1 ? "" : "s"}`;
const baseName = (path) => path.split("/").pop();
const lineRange = (from, to) => (from === to ? `${from}` : `${from}–${to}`);
const colour = (claim) => `var(--h${((claim - 1) % COLOURS) + 1})`;
const phone = matchMedia("(max-width: 999px)");
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const phase = () => document.body.dataset.phase;

function setPhase(name) {
  document.body.dataset.phase = name;
}

// `name` becomes code.
function withCode(text) {
  return text.split(/(`[^`\n]+`)/).filter(Boolean).map((part) =>
    /^`[^`]+`$/.test(part) ? el("code", { translate: false }, part.slice(1, -1)) : part);
}

function say(message, action = null) {
  notice.replaceChildren(...(message ? [el("span", {}, message)] : []), ...(action ? [action] : []));
  notice.hidden = !message;
  if (message && phone.matches) notice.scrollIntoView({ block: "center" });
}

const againButton = (onclick) => el("button", { type: "button", class: "again", onclick }, "Try again");

// Repos and their example answers

async function loadRepos() {
  setPhase("loading");
  $("repos").replaceChildren(el("p", { role: "status" }, "Loading the repos…"));
  try {
    const response = await fetch("/api/repos");
    if (!response.ok) throw new Error(response.statusText);
    state.repos = await response.json();
  } catch {
    noRepos("The repos can't be loaded. Check that the server and its database are running.", againButton(loadRepos));
    return;
  }
  if (state.repos.length === 0) {
    noRepos("No demo repo is ingested yet. Ingest one with repolens ingest, then reload.");
    return;
  }
  $("repos").replaceChildren(...state.repos.map(repoButton));
  const first = state.repos.find((repo) => repo.repo === FIRST_REPO) ?? state.repos[0];
  openExample(first, first.examples[0]);
}

function noRepos(message, action = null) {
  setPhase("failed");
  $("repos").replaceChildren(el("p", { role: "alert" }, message), ...(action ? [action] : []));
}

function repoButton(repo) {
  const [use, language] = ABOUT[repo.repo] ?? [repo.repo.split("/")[0], null];
  return el("button", {
    type: "button",
    class: "repo",
    title: `${repo.repo}, pinned at commit ${repo.sha.slice(0, 7)}`,
    "data-snapshot": repo.snapshot,
    onclick: () => openExample(repo, repo.examples[0]),
  },
    el("b", { translate: false }, baseName(repo.repo)), " ",
    el("span", {}, use, language && el("span", { class: "language" }, `, ${language}`)));
}

function pickRepo(repo) {
  if (state.repo === repo) return;
  state.repo = repo;
  const name = baseName(repo.repo);
  for (const button of document.querySelectorAll(".repo")) {
    button.setAttribute("aria-pressed", String(button.dataset.snapshot === repo.snapshot));
  }
  $("question-title").textContent = `Questions about ${name}`;
  question.placeholder = `Your question about ${name}`;
  $("examples").replaceChildren(...repo.examples.map((example) =>
    el("li", {}, el("button", {
      type: "button",
      class: "example",
      onclick: () => {
        openExample(repo, example);
        if (phone.matches) $("asked").scrollIntoView({ block: "start" });
      },
    }, example.question))));
}

function openExample(repo, example) {
  running?.abort();
  say("");
  $("own-key").open = false; // it would cover the code
  pickRepo(repo);
  showAnswer(example, { live: false });
}

function markExample(asked) {
  for (const button of document.querySelectorAll(".example")) {
    button.setAttribute("aria-current", String(button.textContent === asked));
  }
}

// Asking a question

question.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  const text = question.value.trim();
  if (!text) {
    say("Type a question about the code first.");
    question.focus();
    return;
  }
  ask(state.repo, text);
});

async function ask(repo, text) {
  running?.abort();
  const controller = new AbortController();
  running = controller;
  say("");
  pickRepo(repo);
  submit.disabled = true;
  $("replay").disabled = true;
  submit.textContent = "Asking…";
  startWorking(text, "Live run");
  const failed = (message, action = againButton(() => ask(repo, text))) => {
    showAnswer(state.answer, { live: state.live, claim: state.claim, citation: state.citation });
    say(message, action);
    // The button that asked was disabled or is gone, and took the focus with it.
    if (document.activeElement === document.body) (action ?? question).focus();
  };
  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ snapshot: repo.snapshot, question: text, api_key: apiKey.value.trim() || null }),
      signal: controller.signal,
    });
    if (!response.ok) {
      const message = await refusal(response);
      if (controller.signal.aborted) return;
      failed(message, null);
      if (response.status === 429) {
        $("own-key").open = true;
        apiKey.focus();
      }
      return;
    }
    const last = await follow(response.body, controller.signal, text);
    if (controller.signal.aborted) return;
    if (last?.name === "report") {
      $("own-key").open = false;
      showAnswer(last.data, { live: true, focus: true });
    } else failed(last ? last.data.message : "The answer stopped before it was done.");
  } catch (error) {
    if (!controller.signal.aborted) {
      console.error(error);
      failed("The connection to the server broke off.");
    }
  } finally {
    if (running === controller) {
      running = null;
      submit.disabled = false;
      $("replay").disabled = false;
      submit.textContent = "Ask";
    }
  }
}

// Why the server didn't start a Run.
async function refusal(response) {
  if (response.status === 422) return "The question couldn't be sent. Check it and the API key, then ask again.";
  try {
    const { detail } = await response.json();
    if (typeof detail === "string") return detail;
  } catch {
    // not JSON; the status has to do
  }
  return `The server refused the question (${response.status}).`;
}

// Shows the steps of a Run as its server-sent events come in. Returns the last event, the
// report or an error, or null if the stream ended without one.
async function follow(body, signal, asked) {
  const started = performance.now();
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  const excerpts = [];
  let buffer = "";
  while (!signal.aborted) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const message = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const name = message.match(/^event: (.*)$/m)?.[1];
      const data = JSON.parse(message.match(/^data: (.*)$/m)?.[1] ?? "null");
      const at = (performance.now() - started) / 1000;
      if (name === "report" || name === "error") return { name, data };
      if (name === "tool") {
        const step = toolStep({ action: data.tool, args: data.args, shown: data.shown, at_s: at }, asked);
        excerpts.push(...step.excerpts);
        addStep(step, excerpts);
      } else if (name === "step" && data.action === "answer") {
        addStep({ at, title: "Checking every citation", what: "then it writes the answer", excerpts: [] }, excerpts);
      }
    }
  }
  return null;
}

// The steps of a Run

// A Chunk label such as `app/auth.py:6-7 hash_password`, with the claims that cite its lines.
function excerpt(label, findings) {
  const [, path, from, to = from, symbol = ""] = label.match(/^(.+?):(\d+)(?:-(\d+))?(?: (.*))?$/) ?? [null, label, "0"];
  const cites = (c) => c.path === path && c.start_line <= Number(to) && c.end_line >= Number(from);
  const claims = findings.flatMap((finding, i) => (finding.citations.some(cites) ? [i + 1] : []));
  return { path, from, to, symbol, claims };
}

function toolStep({ action, args, shown, at_s: at }, asked, findings = []) {
  const excerpts = shown.map((label) => excerpt(label, findings));
  if (action === "search_code") {
    return { at, excerpts, title: "Searched the code", what: args.query === asked ? "your question, word for word" : `“${args.query}”` };
  }
  if (action === "read_lines") {
    return { at, excerpts, title: "Read a file", what: `${args.path}, lines ${args.start_line} to ${args.end_line}` };
  }
  if (action === "find_definition") return { at, excerpts, title: "Looked up a definition", what: args.name };
  return { at, excerpts, title: action, what: "" };
}

// The steps saved with an answer: its Tool calls, the check of its citations, and the writing.
function stepsOf(answer) {
  const { findings, rejected } = answer;
  const kept = findings.reduce((sum, finding) => sum + finding.citations.length, 0);
  const steps = answer.steps.map((step) => {
    if (step.action !== "answer") return toolStep(step, answer.question, findings);
    if (kept + rejected === 0) return { at: step.at_s, excerpts: [], title: "Stopped looking", what: "it found no code to cite" };
    const what = rejected ? `${kept} kept, ${rejected} dropped` : `${kept} of ${kept} point at lines the agent read`;
    return { at: step.at_s, excerpts: [], title: "Checked every citation", what };
  });
  if (steps.length && findings.length) {
    steps.push({ at: answer.duration_s, excerpts: [], title: "Wrote the answer", what: `from ${plural(findings.length, "checked finding")}` });
  }
  return steps;
}

function stepItem(step, cited) {
  return el("li", { class: "step" },
    el("span", { class: "time" }, `${step.at.toFixed(1)} s`),
    el("strong", {}, step.title), " ",
    el("span", { class: "what", title: step.what }, step.what),
    step.excerpts.length ? el("ul", { class: "excerpts", "aria-label": plural(step.excerpts.length, "excerpt") }, step.excerpts.map((e) => square(e, cited))) : null);
}

function square(e, cited) {
  const title = `${e.path}:${lineRange(e.from, e.to)} ${e.symbol}`.trim();
  return el("li", { class: "excerpt", title }, cited ? e.claims.map(mark) : null);
}

function excerptItem(e) {
  return el("li", {},
    el("code", { translate: false, title: e.path }, `${baseName(e.path)}:${lineRange(e.from, e.to)}`),
    el("code", { class: "symbol", translate: false }, e.symbol));
}

function startWorking(asked, source) {
  clearTimeout(timer);
  main.append(proof);
  setPhase("working");
  markExample(asked);
  $("asked").textContent = asked;
  $("source").textContent = source;
  $("facts").textContent = "";
  $("quarantined").hidden = true;
  $("answer").replaceChildren(el("span", { class: "wait" }, "The answer appears here when its citations are checked."));
  $("proof-title").textContent = "The code it has read";
  $("flags").replaceChildren();
  $("code").replaceChildren(el("p", { class: "sheet-note" }, "Nothing yet. Its first search is on the way."));
  $("steps").setAttribute("aria-live", "polite");
  $("steps").replaceChildren();
  if (phone.matches) $("asked").scrollIntoView({ block: "start" });
}

// Adds a step while a Run works; `excerpts` is all the code read so far.
function addStep(step, excerpts) {
  $("steps").append(stepItem(step, false));
  if (!excerpts.length) return;
  $("code").replaceChildren(
    el("p", { class: "sheet-note" }, `${plural(excerpts.length, "excerpt")} read so far`),
    el("ul", { class: "seen" }, excerpts.map(excerptItem)));
}

// Plays the steps of the answer on the page again, faster, in proportion to their real times.
function replay() {
  const { answer, live } = state;
  const steps = stepsOf(answer);
  say("");
  startWorking(answer.question, "Recorded run, played faster");
  const excerpts = [];
  const next = (i) => {
    if (i === steps.length) {
      showAnswer(answer, { live, focus: true });
      return;
    }
    excerpts.push(...steps[i].excerpts);
    addStep(steps[i], excerpts);
    const gap = i + 1 < steps.length ? steps[i + 1].at - steps[i].at : 0;
    timer = setTimeout(() => next(i + 1), Math.min(1900, Math.max(700, gap * 140)));
  };
  next(0);
}

$("replay").prepend(icon("play"));
$("replay").addEventListener("click", replay);

// The answer

function showAnswer(answer, { live, focus = false, claim = 1, citation = 0 }) {
  clearTimeout(timer);
  main.append(proof);
  Object.assign(state, { answer, live });
  setPhase("done");
  document.body.dataset.claims = answer.findings.length;
  markExample(answer.question);
  $("asked").textContent = answer.question;
  $("answer").replaceChildren(...segments(answer).map(segmentItem));
  $("facts").textContent = `${answer.model}, ${plural(answer.calls, "model call")}, ${number(answer.input_tokens + answer.output_tokens)} tokens, ${answer.duration_s.toFixed(1)} s`;
  showQuarantined(answer.quarantined);
  $("source").textContent = live ? "Live run" : "Recorded run";
  const steps = stepsOf(answer);
  document.querySelector(".trail").hidden = steps.length === 0;
  $("steps").removeAttribute("aria-live"); // these steps were read out as they came
  $("steps").replaceChildren(...steps.map((step) => stepItem(step, true)));
  $("proof-title").textContent = "The code behind the answer";
  $("flags").replaceChildren(...answer.findings.map((_, i) => tab(i + 1, answer.findings.length)));
  if (answer.findings.length) showClaim(claim, citation);
  else $("code").replaceChildren(el("p", { class: "sheet-note" }, "No code to show. The agent found nothing it could cite."));
  if (focus) $("answer").focus({ preventScroll: true });
}

function showQuarantined(chunks) {
  $("quarantined").hidden = chunks.length === 0;
  $("quarantined").replaceChildren(
    chunks.length === 1
      ? "Hidden from the model because it looks like a prompt injection: "
      : "Hidden from the model because they look like prompt injections: ",
    ...chunks.flatMap((chunk, i) => [i ? ", " : "", el("code", { translate: false }, chunk)]));
}

// The answer in parts, each ending at its citation marks: "Salted [1][2]." is the text
// "Salted", the claims 1 and 2, and the tail ".". A [1] inside `code` is not a citation.
function segments({ answer, findings, snapshot }) {
  const text = answer.replaceAll(snapshot, snapshot.replace(/@(\w{7})\w*$/, "@$1"));
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(/`[^`\n]+`|((?:\s*,?\s*\[\d+\])+)([.,;:)]*)/g)) {
    if (match[1] === undefined) continue;
    const claims = [...match[1].matchAll(/\d+/g)].map(Number).filter((n) => n >= 1 && n <= findings.length);
    if (!claims.length) continue;
    parts.push({ text: text.slice(last, match.index).trim(), claims, tail: match[2] });
    last = match.index + match[0].length;
  }
  const rest = text.slice(last).trim();
  if (rest) parts.push({ text: rest, claims: [], tail: "" });
  return parts;
}

function segmentItem({ text, claims, tail }) {
  if (!claims.length) return el("span", {}, withCode(text));
  const open = (event) => {
    if (!String(getSelection())) showClaim(claims[0], 0, event.currentTarget);
  };
  return el("span", { class: "seg", "data-claims": claims.join(" "), style: `--c: ${colour(claims[0])}`, onclick: open },
    el("span", { class: "seg-text" }, withCode(text)),
    el("span", { class: "marks" }, claims.map(mark)), tail, " ");
}

// A numbered button that opens the code of a claim.
function mark(claim) {
  return el("button", {
    type: "button",
    class: "mark",
    "data-claim": claim,
    "aria-label": `Claim ${claim}: show its code`,
    style: `--c: ${colour(claim)}`,
    onclick: (event) => {
      event.stopPropagation(); // the sentence around it opens its own first claim
      showClaim(claim, 0, event.currentTarget);
    },
  }, String(claim));
}

function tab(claim, count) {
  const button = mark(claim);
  button.className = "flag";
  button.textContent = count > COLOURS ? String(claim) : `Claim ${claim}`;
  return button;
}

// The code behind a claim

// Opens a citation of a claim. `from` is what the visitor clicked, if anything.
function showClaim(claim, citation = 0, from = null) {
  if (phase() !== "done") return;
  Object.assign(state, { claim, citation });
  document.body.style.setProperty("--c", colour(claim));
  for (const seg of document.querySelectorAll(".seg")) {
    const claims = seg.dataset.claims.split(" ").map(Number);
    const on = claims.includes(claim);
    seg.classList.toggle("on", on);
    seg.style.setProperty("--c", colour(on ? claim : claims[0]));
  }
  for (const button of document.querySelectorAll("[data-claim]")) {
    button.setAttribute("aria-pressed", String(Number(button.dataset.claim) === claim));
  }
  const finding = state.answer.findings[claim - 1];
  $("code").replaceChildren(...codeSheet(finding, claim, citation));
  placeProof(from);
}

function codeSheet(finding, claim, chosen) {
  const cited = finding.citations[chosen];
  const lines = lineRange(cited.start_line, cited.end_line);
  const folder = cited.path.slice(0, -baseName(cited.path).length);
  const places = finding.citations.map((c, i) => el("button", {
    type: "button",
    "aria-pressed": String(i === chosen),
    onclick: () => {
      showClaim(claim, i);
      $("code").querySelectorAll(".places button")[i].focus();
    },
  }, `${baseName(c.path)}:${lineRange(c.start_line, c.end_line)}`));
  return [
    el("div", { class: "code-head" },
      el("div", { class: "file" },
        el("code", { class: "path", translate: false }, folder, el("wbr"), baseName(cited.path)),
        el("span", { class: "lines" }, `${cited.start_line === cited.end_line ? "line" : "lines"} ${lines}`)),
      el("a", { class: "github", href: cited.url, target: "_blank", rel: "noopener", "aria-label": "Open these lines on GitHub" }, "GitHub", icon("out"))),
    el("p", { class: "claim" }, el("b", {}, `Claim ${claim}: `), withCode(finding.claim)),
    ...(places.length > 1 ? [el("div", { class: "places", role: "group", "aria-label": "Places in the code that back this claim" }, places)] : []),
    el("pre", { class: "code", tabIndex: 0, translate: false, "aria-label": `${cited.path}, lines ${lines}`, style: `--w: ${String(cited.end_line).length}ch` },
      cited.lines.map((line, i) => el("span", { class: "line" },
        el("span", { class: "ln", "aria-hidden": "true" }, String(cited.start_line + i)),
        el("span", { class: "src" }, line.map(([kind, text]) => (kind ? el("span", { class: `t-${kind}` }, text) : text)), "\n")))),
  ];
}

// Phones

// The code opens under the sentence it backs: the clicked one, or the first of the claim.
function placeProof(from = null) {
  const seg = from?.closest(".seg")
    ?? (proof.previousElementSibling?.matches(".seg.on") ? proof.previousElementSibling : document.querySelector(".seg.on"));
  if (!phone.matches || !seg || phase() !== "done") {
    if (proof.parentElement !== main) main.append(proof);
    if (from && phone.matches) proof.scrollIntoView({ block: "start", behavior: calm.matches ? "auto" : "smooth" });
    return;
  }
  if (seg.nextElementSibling !== proof) seg.after(proof);
  if (from) seg.scrollIntoView({ block: "start", behavior: calm.matches ? "auto" : "smooth" });
}

// The answer comes before the box for an own question and the eval line.
function arrange() {
  if (phone.matches) main.after($("own"), $("eval"));
  else {
    $("pick-question").append($("own"));
    document.querySelector(".pitch").after($("eval"));
  }
}

phone.addEventListener("change", () => {
  arrange();
  placeProof();
});

// The arrow keys go through the claims.
document.addEventListener("keydown", (event) => {
  const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (!step || phase() !== "done" || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  if (event.target.closest("input, textarea, pre")) return;
  const claim = state.claim + step;
  if (claim >= 1 && claim <= state.answer.findings.length) showClaim(claim);
});

arrange();
loadRepos();
