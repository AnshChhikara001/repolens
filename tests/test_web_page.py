"""The web page in a real browser, against the app with a scripted model."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fakes import NOTHING_NEW, SHA, FakeEmbedder, FixtureSource, ScriptedLLM
from playwright.sync_api import Page, expect
from pydantic import SecretStr

from repolens import limits
from repolens.code_navigator import AgentAction
from repolens.config import Settings
from repolens.ingest import ingest
from repolens.report import Citation, Finding
from repolens.report_writer import ReportDraft
from repolens.snapshot import RepoRef
from repolens.store import ChunkStore
from repolens.web.app import create_app

pytestmark = pytest.mark.usefixtures("clean_env")

SNAPSHOT = f"acme/shop@{SHA}"
SALT_URL = f"https://github.com/acme/shop/blob/{SHA}/app/auth.py#L3-L3"
EXAMPLE: dict[str, Any] = {
    "snapshot": SNAPSHOT,
    "question": "Where is the salt?",
    "answer": "In the `SALT` constant [1], not in `salts[1]`.",
    "findings": [
        {
            "claim": "The salt is a module constant.",
            "citations": [
                {
                    "path": "app/auth.py",
                    "start_line": 3,
                    "end_line": 3,
                    "symbol": None,
                    "url": SALT_URL,
                    "code": 'SALT = "pepper"',
                }
            ],
        }
    ],
    "model": "Claude Sonnet 5",
    "rejected": 0,
    "quarantined": ["app/auth.py:20-30 backdoor"],
    "calls": 3,
    "input_tokens": 30_000,
    "output_tokens": 900,
    "duration_s": 40.0,
    "steps": [
        {
            "action": "search_code",
            "args": {"query": "Where is the salt?"},
            "shown": ["app/auth.py:1-3", "app/auth.py:6-7 hash_password"],
            "at_s": 1.5,
        },
        {"action": "answer", "args": {}, "shown": [], "at_s": 20.0},
    ],
}
HASHED = Finding(
    claim="Passwords are hashed with SHA-256 and a fixed salt.",
    citations=[Citation(path="app/auth.py", start_line=6, end_line=7, symbol="hash_password")],
)


@pytest.fixture
def site(store: ChunkStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The app on a free local port, allowing one question an hour on our key."""
    ingest(RepoRef("acme", "shop"), FixtureSource(), FakeEmbedder(), store)
    examples = tmp_path / "examples.json"
    examples.write_text(json.dumps([EXAMPLE]))

    def scripted_model(settings: Settings, api_key: str | None = None) -> ScriptedLLM:
        return ScriptedLLM(
            NOTHING_NEW,
            AgentAction(action="answer", findings=[HASHED]),
            ReportDraft(answer="Salted SHA-256 [1]."),
        )

    monkeypatch.setattr(limits, "build_llm", scripted_model)
    settings = Settings(
        database_url=store.url,
        runs_dir=tmp_path / "runs",
        google_api_key=SecretStr("our-key"),
        demo_runs_per_hour=1,
    )
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    app = create_app(settings, FakeEmbedder(), None, examples)
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


def test_an_example_answer_shows_on_load_with_the_code_and_the_steps_behind_it(
    site: str, page: Page
) -> None:
    page.goto(site)

    expect(page.get_by_role("button", name="shop acme")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#asked")).to_have_text("Where is the salt?")
    answer = page.locator("#answer")
    expect(answer).to_have_text("In the SALT constant1, not in salts[1].")  # 1 is a button
    expect(answer.get_by_role("button")).to_have_count(1)
    expect(page.locator("#facts")).to_have_text(
        "Claude Sonnet 5, 3 model calls, 30,900 tokens, 40.0 s"
    )
    expect(page.locator("#quarantined")).to_have_text(
        "Hidden from the model because it looks like a prompt injection: app/auth.py:20-30 backdoor"
    )

    code = page.locator("#code")
    expect(code.locator(".claim")).to_have_text("Claim 1: The salt is a module constant.")
    expect(code.locator("pre .line")).to_have_text('3SALT = "pepper"')  # line number, line
    expect(code.locator("pre .t-s")).to_have_text('"pepper"')
    expect(code.get_by_role("link", name="Open these lines on GitHub")).to_have_attribute(
        "href", SALT_URL
    )

    expect(page.locator("#source")).to_have_text("Recorded run")
    steps = page.locator("#steps > li")
    expect(steps).to_have_count(3)
    expect(steps.nth(0)).to_contain_text("1.5 sSearched the code")
    expect(steps.nth(0)).to_contain_text("your question, word for word")
    expect(steps.nth(0).locator(".hit")).to_have_count(2)
    expect(steps.nth(0).get_by_role("button")).to_have_text("1")  # only one excerpt is cited
    expect(steps.nth(1)).to_contain_text("1 of 1 point at lines the agent read")
    expect(steps.nth(2)).to_contain_text("Wrote the answer")


def test_a_question_shows_its_steps_and_answer_then_the_limit_offers_an_own_key(
    site: str, page: Page
) -> None:
    page.goto(site)
    question = page.get_by_label("Or ask your own")

    question.fill("How are passwords stored?")
    question.press("Enter")

    answer = page.locator("#answer")
    expect(answer).to_have_text("Salted SHA-2561.")
    expect(answer).to_be_focused()
    expect(page.locator("#asked")).to_have_text("How are passwords stored?")
    expect(page.locator("#source")).to_have_text("Live run")
    expect(page.locator("#facts")).to_contain_text("scripted, 3 model calls")
    expect(page.locator("#steps > li strong")).to_have_text(
        [
            "Searched the code",
            "Looked up a definition",
            "Checked every citation",
            "Wrote the answer",
        ]
    )
    expect(page.locator("#code pre")).to_contain_text("def hash_password(password: str)")

    page.get_by_role("button", name="Ask", exact=True).click()

    expect(page.get_by_role("alert")).to_contain_text("1 questions an hour")
    expect(page.get_by_label("Gemini API key")).to_be_focused()
    expect(answer).to_have_text("Salted SHA-2561.")  # the last answer stays
