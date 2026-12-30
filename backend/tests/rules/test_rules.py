import asyncio

import pytest

from app.llm import LLMError
from app.rules import NumberedRule, RefinedRules, refine_rules


class FakeLLM:
    """Returns the prepared rewrites, numbered as given."""

    def __init__(self, *rewrites: tuple[int, str]) -> None:
        self.answer = RefinedRules(rules=[NumberedRule(number=n, refined=r) for n, r in rewrites])
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, role, system, parts, schema, *, max_tokens):
        self.calls.append((role, parts[0].text))
        return self.answer


def test_all_rules_go_in_one_call_and_come_back_in_order():
    llm = FakeLLM((1, "clear a"), (2, "clear b"))
    guides = asyncio.run(refine_rules(["a", "b"], llm))
    assert [guide.interpretation for guide in guides] == ["clear a", "clear b"]
    assert llm.calls == [("rules", "<rules>\n1. a\n2. b\n</rules>")]


@pytest.mark.parametrize(
    "rewrites",
    [[(1, "clear a")], [(1, "a"), (2, "b"), (3, "c")], [(2, "clear b"), (1, "clear a")]],
    ids=["one missing", "one too many", "wrong order"],
)
def test_suggestions_that_cannot_be_matched_to_the_rules_are_rejected(rewrites):
    with pytest.raises(LLMError, match="one suggestion per rule"):
        asyncio.run(refine_rules(["a", "b"], FakeLLM(*rewrites)))
