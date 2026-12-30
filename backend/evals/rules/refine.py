"""The two ways of asking that were compared. "All in one" is what the app uses."""

import asyncio

from pydantic import BaseModel

from app.llm import LLMClient, TextPart
from app.rules import INSTRUCTIONS, refine_rules

MAX_TOKENS = 4_000
"""Room for models that reason before they answer. OpenRouter reserves credit for all of it."""

ONE_BY_ONE = """

You get one rule to rewrite. The person's other rules, if any, are there only to help you \
understand what they mean. Do not carry requirements from them into this rule."""


class RefinedRule(BaseModel):
    refined: str


async def all_in_one(rules: list[str], llm: LLMClient) -> list[str]:
    """One call for all rules of a person."""
    return [guide.interpretation for guide in await refine_rules(rules, llm)]


async def one_by_one(rules: list[str], llm: LLMClient) -> list[str]:
    """One call per rule, with the person's other rules as background."""

    async def refine(rule: str) -> str:
        others = "\n".join(f"- {other}" for other in rules if other != rule) or "(none)"
        answer = await llm.complete_json(
            "rules",
            INSTRUCTIONS + ONE_BY_ONE,
            [TextPart(f"<other_rules>\n{others}\n</other_rules>\n<rule>\n{rule}\n</rule>")],
            RefinedRule,
            max_tokens=MAX_TOKENS,
        )
        return answer.refined

    return await asyncio.gather(*(refine(rule) for rule in rules))
