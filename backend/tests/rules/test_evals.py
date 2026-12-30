"""Checks the rule-rewriting evaluation. No network is used."""

import asyncio

from evals.rules.refine import RefinedRule, one_by_one
from evals.rules.run import HERE, load_people, lost_numbers


class FakeLLM:
    """Returns a rewrite of the one rule it was given."""

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def complete_json(self, role, system, parts, schema, *, max_tokens):
        self.prompts.append(parts[0].text)
        rule = parts[0].text.split("<rule>\n")[-1].split("\n</rule>")[0]
        return RefinedRule(refined=f"new {rule}")


def test_every_person_has_rules_and_none_is_repeated():
    people = load_people((HERE / "rules.md").read_text(encoding="utf-8"))
    assert all(people.values())
    assert all(len(set(rules)) == len(rules) for rules in people.values())


def test_one_by_one_keeps_the_order_and_shows_the_other_rules():
    llm = FakeLLM()
    assert asyncio.run(one_by_one(["a", "b"], llm)) == ["new a", "new b"]
    assert "<other_rules>\n- b\n</other_rules>" in llm.prompts[0]


def test_lost_number_is_noticed():
    assert lost_numbers("max 3 yrs", "The term must be short.") == ["3"]
    assert lost_numbers("max 3 yrs", "The term must not exceed 3 years.") == []
