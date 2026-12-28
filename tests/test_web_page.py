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
from fakes import NOTHING_NEW, SHA, FailingLLM, FakeEmbedder, FixtureSource, ScriptedLLM
from playwright.sync_api import Page, Route, expect
from pydantic import BaseModel, SecretStr

from repolens import limits
from repolens.code_navigator import AgentAction
from repolens.config import Settings
from repolens.ingest import ingest
from repolens.llm import LLM, LLMError, Reply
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
TWO_CLAIMS: dict[str, Any] = {
    **EXAMPLE,
    "question": "How does login work?",
    "answer": "It compares hashes [1]. Each hash is salted [2].",
    "findings": [
        {
            "claim": "Login compares the stored hash with a new one.",
            "citations": [
                {
                    "path": "app/auth.py",
                    "start_line": 15,
                    "end_line": 15,
                    "symbol": "login",
                    "url": f"https://github.com/acme/shop/blob/{SHA}/app/auth.py#L15-L15",
                    "code": "        return self.users.get(name) == hash_password(password)",
                }
            ],
        },
        EXAMPLE["findings"][0],
    ],
    "quarantined": [],
}
# One sentence for claims 1 and 2, and none for claim 3. One excerpt backs them all.
THREE_CLAIMS: dict[str, Any] = {
    **TWO_CLAIMS,
    "question": "What does login compare?",
    "answer": "It compares salted hashes [1][2].",
    "findings": [
        *TWO_CLAIMS["findings"],
        {**EXAMPLE["findings"][0], "claim": "The salt never changes."},
    ],
    "steps": [
        {
            "action": "read_lines",
            "args": {"path": "app/auth.py", "start_line": 1, "end_line": 15},
            "shown": ["app/auth.py:1-15"],
            "at_s": 1.5,
        },
        {"action": "answer", "args": {}, "shown": [], "at_s": 20.0},
    ],
}
HASHED = Finding(
    claim="Passwords are hashed with SHA-256 and a fixed salt.",
    citations=[Citation(path="app/auth.py", start_line=6, end_line=7, symbol="hash_password")],
)


class WaitingLLM:
    """Keeps a Run waiting for its model until `release` is set, then fails the call."""

    name = "fake:waiting"

    def __init__(self) -> None:
        self.release = threading.Event()

    def structured[T: BaseModel](self, system: str, user: str, schema: type[T]) -> Reply[T]:
        self.release.wait(timeout=30)
        raise LLMError("released")


def use_model(monkeypatch: pytest.MonkeyPatch, llm: LLM) -> None:
    """Answer the next questions with `llm`."""

    def build(settings: Settings, api_key: str | None = None) -> LLM:
        return llm

    monkeypatch.setattr(limits, "build_llm", build)


def open_two_claims(page: Page, site: str) -> None:
    page.goto(site)
    page.get_by_role("button", name="How does login work?").click()
    expect(page.locator("#asked")).to_have_text("How does login work?")


def ask(page: Page, text: str) -> None:
    page.get_by_label("Or ask your own").fill(text)
    page.get_by_role("button", name="Ask", exact=True).click()


@pytest.fixture
def site(store: ChunkStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The app on a free local port, allowing one question an hour on our key."""
    ingest(RepoRef("acme", "shop"), FixtureSource(), FakeEmbedder(), store)
    examples = tmp_path / "examples.json"
    examples.write_text(json.dumps([EXAMPLE, TWO_CLAIMS, THREE_CLAIMS]))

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
    expect(steps.nth(0).locator(".excerpt")).to_have_count(2)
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

    page.get_by_role("button", name="Where is the salt?").click()

    expect(page.get_by_label("Gemini API key")).to_be_hidden()  # it would cover the code


def test_a_click_on_a_citation_mark_opens_the_code_of_its_claim(site: str, page: Page) -> None:
    open_two_claims(page, site)
    code = page.locator("#code")
    expect(code.locator(".claim")).to_contain_text("Claim 1: Login compares")

    mark = page.locator("#answer").get_by_role("button", name="Claim 2: show its code")
    mark.click()

    expect(code.locator(".claim")).to_have_text("Claim 2: The salt is a module constant.")
    expect(code.locator("pre")).to_contain_text('SALT = "pepper"')
    expect(mark).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#flags").get_by_role("button", pressed=True)).to_have_text("Claim 2")


def test_a_sentence_with_two_claims_takes_the_colour_of_the_open_one(site: str, page: Page) -> None:
    page.goto(site)
    page.get_by_role("button", name="What does login compare?").click()
    colour = "node => getComputedStyle(node).getPropertyValue('--c')"
    sentence, code = page.locator(".seg-text"), page.locator("#proof")
    first = code.evaluate(colour)
    assert sentence.evaluate(colour) == first

    page.locator("#answer").get_by_role("button", name="Claim 2: show its code").click()

    assert code.evaluate(colour) != first
    assert sentence.evaluate(colour) == code.evaluate(colour)


def test_a_replay_is_labelled_as_recorded_and_ends_with_the_answer(site: str, page: Page) -> None:
    page.clock.install()
    page.goto(site)

    page.get_by_role("button", name="Replay").click()

    expect(page.locator("#source")).to_have_text("Recorded run, played faster")
    expect(page.locator("#answer")).to_contain_text("The answer appears here")
    expect(page.locator("#steps > li").first).to_contain_text("Searched the code")

    page.clock.run_for(10_000)

    expect(page.locator("#source")).to_have_text("Recorded run")
    expect(page.locator("#answer")).to_have_text("In the SALT constant1, not in salts[1].")
    expect(page.locator("#answer")).to_be_focused()
    expect(page.locator("#steps > li")).to_have_count(3)


def test_the_arrow_keys_go_through_the_claims_but_not_from_the_question_box(
    site: str, page: Page
) -> None:
    open_two_claims(page, site)
    claim = page.locator("#code .claim")

    page.keyboard.press("ArrowRight")
    expect(claim).to_contain_text("Claim 2")
    page.keyboard.press("ArrowRight")  # there is no claim 3
    expect(claim).to_contain_text("Claim 2")
    page.keyboard.press("ArrowLeft")
    expect(claim).to_contain_text("Claim 1")

    page.keyboard.press("Shift+ArrowRight")  # selects text
    expect(claim).to_contain_text("Claim 1")
    page.get_by_label("Or ask your own").press("ArrowRight")
    expect(claim).to_contain_text("Claim 1")


def test_the_first_tab_stop_skips_to_the_answer(site: str, page: Page) -> None:
    page.goto(site)
    expect(page.locator("#asked")).to_have_text("Where is the salt?")

    page.keyboard.press("Tab")
    expect(page.get_by_role("link", name="Skip to the answer")).to_be_focused()
    page.keyboard.press("Enter")

    expect(page.locator("#answer")).to_be_focused()


def test_on_a_phone_the_code_opens_under_the_clicked_sentence(site: str, page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    open_two_claims(page, site)
    first = page.locator(".seg", has_text="It compares hashes")
    second = page.locator(".seg", has_text="Each hash is salted")
    code_under = page.locator("css=:scope + #proof")
    expect(first.locator(code_under)).to_be_visible()

    second.locator(".seg-text").click()

    expect(second.locator(code_under)).to_contain_text("Claim 2: The salt is a module constant.")
    assert page.evaluate("document.documentElement.scrollWidth") == 390  # only code scrolls

    page.set_viewport_size({"width": 1440, "height": 900})
    expect(page.locator("#main > #proof")).to_be_visible()  # back beside the answer


def test_on_a_phone_a_claim_without_a_sentence_opens_from_the_steps(site: str, page: Page) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(site)
    page.get_by_role("button", name="What does login compare?").click()

    page.locator("#steps").get_by_role("button", name="Claim 3: show its code").click()

    claim = page.locator("#code .claim")
    expect(claim).to_have_text("Claim 3: The salt never changes.")
    expect(claim).to_be_in_viewport()


def test_a_failed_question_brings_back_the_last_answer_and_can_be_tried_again(
    site: str, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    scripted_model = limits.build_llm
    use_model(monkeypatch, FailingLLM(LLMError("out of quota")))
    page.goto(site)
    page.get_by_text("Use your own Gemini key").click()
    page.get_by_label("Gemini API key").fill("their-key")  # past the limit of one question

    ask(page, "How are passwords stored?")

    alert = page.get_by_role("alert")
    expect(alert).to_contain_text("The model failed: out of quota")
    expect(page.locator("#asked")).to_have_text("Where is the salt?")
    expect(page.locator("#answer")).to_have_text("In the SALT constant1, not in salts[1].")
    expect(page.locator("#source")).to_have_text("Recorded run")

    expect(alert.get_by_role("button", name="Try again")).to_be_focused()

    monkeypatch.setattr(limits, "build_llm", scripted_model)
    alert.get_by_role("button", name="Try again").click()

    expect(page.locator("#asked")).to_have_text("How are passwords stored?")
    expect(page.locator("#answer")).to_have_text("Salted SHA-2561.")
    expect(alert).to_be_hidden()
    expect(page.get_by_label("Gemini API key")).to_be_hidden()


def test_a_question_the_code_does_not_answer_shows_no_claims(
    site: str, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, ScriptedLLM(NOTHING_NEW, AgentAction(action="answer")))
    page.goto(site)

    ask(page, "Who wrote the login page?")

    expect(page.locator("#answer")).to_have_text(
        f"Nothing in acme/shop@{SHA[:7]} answers this question."
    )
    expect(page.locator("#code")).to_have_text(
        "No code to show. The agent found nothing it could cite."
    )
    expect(page.locator("#flags").get_by_role("button")).to_have_count(0)
    expect(page.locator("#steps > li").last).to_contain_text("it found no code to cite")


def test_an_example_opened_while_a_question_runs_stops_that_question(
    site: str, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = WaitingLLM()
    use_model(monkeypatch, model)
    page.goto(site)
    try:
        ask(page, "How are passwords stored?")
        expect(page.locator("#source")).to_have_text("Live run")
        expect(page.locator("#steps > li")).to_have_count(1)  # the search; the model is next

        page.get_by_role("button", name="How does login work?").click()

        expect(page.locator("#answer")).to_have_text("It compares hashes1. Each hash is salted2.")
        expect(page.get_by_role("button", name="Ask", exact=True)).to_be_enabled()
    finally:
        model.release.set()
    expect(page.locator("#asked")).to_have_text("How does login work?")
    expect(page.get_by_role("alert")).to_be_hidden()


def test_repos_that_fail_to_load_can_be_tried_again(site: str, page: Page) -> None:
    def fail(route: Route) -> None:
        route.fulfill(status=500)

    page.route("**/api/repos", fail)
    page.goto(site)
    expect(page.locator("#repos").get_by_role("alert")).to_contain_text("can't be loaded")
    expect(page.locator("#main")).to_be_hidden()

    page.unroute("**/api/repos")
    page.get_by_role("button", name="Try again").click()

    expect(page.locator("#asked")).to_have_text("Where is the salt?")
