from types import SimpleNamespace

import pytest

from vrpa import ClaudeProvider, LocatorStore, VisionRequest
from vrpa.cli import main


def test_review_lists_and_approves(tmp_path, capsys):
    db = tmp_path / "l.db"
    s = LocatorStore(db)
    s.put_baseline("login.submit", "#login-btn", {"tag": "button"}, None)
    heal_id = s.record_heal("login.submit", "#login-btn", 'role=button[name="Log in"]', "visual", 0.71, 0.2, True,
                            "pending", {"broken_reason": "no element matches", "attempts": []}, {"tag": "button"}, None)
    s.close()

    assert main(["--db", str(db), "review"]) == 0
    out = capsys.readouterr().out
    assert "- #login-btn" in out and '+ role=button[name="Log in"]' in out and "no element matches" in out

    assert main(["--db", str(db), "review", "approve", str(heal_id)]) == 0
    assert LocatorStore(db).get("login.submit").active_selector == 'role=button[name="Log in"]'


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.response


def fake_client(stop_reason="end_turn", text='{"index": 3, "confidence": 0.88, "reason": "same label"}'):
    resp = SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=2000, output_tokens=100))
    return SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages(resp)))


REQ = VisionRequest(prompt="pick", screenshot_png=b"\x89PNGshot", reference_png=b"\x89PNGref", n_marks=5)


def test_claude_provider_request_and_parse():
    client = fake_client()
    choice = ClaudeProvider(client=client).choose(REQ)
    assert (choice.index, choice.confidence) == (3, 0.88)
    assert abs(choice.cost_usd - (2000 * 4 + 100 * 20) / 1e6) < 1e-9
    kw = client.beta.messages.kwargs
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["fallbacks"] == "default"
    images = [b for b in kw["messages"][0]["content"] if b["type"] == "image"]
    assert len(images) == 2  # reference crop, then the numbered screenshot


def test_claude_refusal_is_no_match():
    choice = ClaudeProvider(client=fake_client(stop_reason="refusal", text="")).choose(REQ)
    assert choice.index == -1 and choice.confidence == 0.0


def test_call_budget_stops_at_the_cap():
    from bench.run import CallBudget
    from vrpa import MockProvider

    budget = CallBudget(MockProvider.fixed(1), max_calls=2)
    budget.choose(REQ)
    budget.choose(REQ)
    with pytest.raises(RuntimeError):
        budget.choose(REQ)
    assert budget.calls == 2
