"""A Report as the web page shows it: each Citation with its code and a link to it on GitHub.

Example answers are saved in this form, so the page shows them without a model call or the
database.
"""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel, TypeAdapter, computed_field

from repolens.guardrails import redact_secrets
from repolens.report import Report
from repolens.store import ChunkStore
from repolens.web.highlight import Line, highlight

# Display names of the models the demo uses; any other shows its model id.
MODEL_NAMES = {
    "claude-sonnet-5": "Claude Sonnet 5",
    "gemini-3.1-flash-lite": "Gemini 3.1 Flash-Lite",
}


class CitedCode(BaseModel):
    path: str
    start_line: int
    end_line: int
    symbol: str | None
    url: str
    """The lines on GitHub, at the Snapshot's commit."""
    code: str

    @computed_field
    @property
    def lines(self) -> list[Line]:
        """The code in coloured pieces, for the page. Not saved with an example answer."""
        return highlight(self.code, self.path)


class CitedFinding(BaseModel):
    claim: str
    citations: list[CitedCode]


class Step(BaseModel):
    """A Tool call of the Run, or its answer, as the page lists them."""

    action: str
    """The Tool's name, or `answer` for the last step."""
    args: dict[str, str | int] = {}
    shown: list[str] = []
    """The Chunks the model was shown excerpts of, e.g. `app/auth.py:14-15 login`."""
    at_s: float
    """Seconds from the start of the Run."""


class Answer(BaseModel):
    snapshot: str
    question: str
    answer: str
    findings: list[CitedFinding]
    model: str
    """The display name of the model that wrote the answer."""
    rejected: int
    quarantined: list[str] = []
    """The Quarantined chunks the model wasn't shown."""
    calls: int
    input_tokens: int
    output_tokens: int
    duration_s: float
    steps: list[Step] = []


_ANSWERS = TypeAdapter(list[Answer])


def steps_from_events(events: Sequence[dict[str, object]]) -> list[Step]:
    """The Run's Tool calls and its answer, from all its Run log events."""
    steps: list[Step] = []
    for event in events:
        at_s = round((_time(event) - _time(events[0])).total_seconds(), 1)
        if event["event"] == "tool":
            fields = {"action": event["tool"], "args": event["args"], "shown": event["shown"]}
            steps.append(Step.model_validate({**fields, "at_s": at_s}))
        elif event["event"] == "step" and event["action"] == "answer":
            steps.append(Step(action="answer", at_s=at_s))
    return steps


def answer_from_report(
    report: Report, model: str, store: ChunkStore, events: Sequence[dict[str, object]]
) -> Answer:
    """The Report with the code of each Citation, written by `model` (`provider:model`).

    `events` are the Run log events of its Run.
    """
    snapshot = report.snapshot
    files: dict[str, dict[int, str]] = {}
    findings: list[CitedFinding] = []
    for finding in report.findings:
        cited: list[CitedCode] = []
        for citation in finding.citations:
            if citation.path not in files:
                files[citation.path] = _lines(store, report, citation.path)
            lines = files[citation.path]
            code = "\n".join(
                lines.get(number, "")
                for number in range(citation.start_line, citation.end_line + 1)
            )
            url = (
                f"https://github.com/{snapshot.owner}/{snapshot.name}/blob/{snapshot.sha}"
                f"/{quote(citation.path)}#L{citation.start_line}-L{citation.end_line}"
            )
            cited.append(CitedCode(**citation.model_dump(), url=url, code=code))
        findings.append(CitedFinding(claim=finding.claim, citations=cited))
    model_id = model.partition(":")[2] or model
    return Answer(
        snapshot=str(snapshot),
        question=report.question,
        answer=report.answer,
        findings=findings,
        model=MODEL_NAMES.get(model_id, model_id),
        rejected=len(report.rejected),
        quarantined=report.quarantined,
        calls=len(report.calls),
        input_tokens=sum(call.input_tokens for call in report.calls),
        output_tokens=sum(call.output_tokens for call in report.calls),
        duration_s=round(report.duration_s, 1),
        steps=steps_from_events(events),
    )


def load_answers(path: Path) -> list[Answer]:
    return _ANSWERS.validate_json(path.read_bytes()) if path.exists() else []


def save_answer(path: Path, answer: Answer) -> None:
    """Add an example answer to the file, replacing one to the same question."""
    answers = [
        saved
        for saved in load_answers(path)
        if (saved.snapshot, saved.question) != (answer.snapshot, answer.question)
    ]
    answers.append(answer)
    saved = _ANSWERS.dump_json(answers, indent=2, exclude_computed_fields=True)
    path.write_bytes(saved + b"\n")


def _time(event: dict[str, object]) -> datetime:
    return datetime.fromisoformat(str(event["time"]))


def _lines(store: ChunkStore, report: Report, path: str) -> dict[int, str]:
    """A file's lines by number, from its Chunks, numbered like the Tools number them.

    Secrets are redacted in each whole Chunk, as the Tools redact them.
    """
    lines: dict[int, str] = {}
    for chunk in store.chunks(report.snapshot, [path]):
        for number, line in enumerate(redact_secrets(chunk.text).split("\n"), chunk.start_line):
            lines[number] = line
    return lines
