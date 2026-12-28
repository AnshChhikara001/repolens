from repolens.web.answers import Step, steps_from_events


def test_steps_are_the_tool_calls_and_the_answer_timed_from_the_start_of_the_run() -> None:
    events: list[dict[str, object]] = [
        {"time": "2026-12-28T10:00:00+00:00", "event": "start", "question": "Where is the salt?"},
        {
            "time": "2026-12-28T10:00:02.640000+00:00",
            "event": "tool",
            "tool": "read_lines",
            "args": {"path": "app/auth.py", "start_line": 1, "end_line": 3},
            "shown": ["app/auth.py:1-3"],
            "quarantined": [],
        },
        {"time": "2026-12-28T10:00:03+00:00", "event": "call", "input_tokens": 10},
        {"time": "2026-12-28T10:00:03+00:00", "event": "step", "step": 1, "action": "read"},
        {"time": "2026-12-28T10:01:04+00:00", "event": "step", "step": 2, "action": "answer"},
        {"time": "2026-12-28T10:01:09+00:00", "event": "end", "answer": "In a constant [1]."},
    ]

    assert steps_from_events(events) == [
        Step(
            action="read_lines",
            args={"path": "app/auth.py", "start_line": 1, "end_line": 3},
            shown=["app/auth.py:1-3"],
            at_s=2.6,
        ),
        Step(action="answer", at_s=64.0),
    ]


def test_a_run_without_events_has_no_steps() -> None:
    assert steps_from_events([]) == []
