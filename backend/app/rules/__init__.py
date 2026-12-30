"""Component 1: rules handling.

PLACEHOLDER. Brief: docs/sessions/1-rules.md
"""

from app.contracts import RuleGuide, TrickyExample
from app.llm import LLMClient

IS_PLACEHOLDER = True


async def refine_rule(text: str, llm: LLMClient) -> RuleGuide:
    """Draft the guide that tells both LLMs how to apply the user's rule."""
    return RuleGuide(
        interpretation=f"[SAMPLE] Flag any passage that breaks this rule: {text}",
        scope="passage",
        counts=["[SAMPLE] A number that reveals performance, such as a range of 50 km"],
        does_not_count=["[SAMPLE] Dates, section numbers and part numbers"],
        tricky_examples=[
            TrickyExample(
                text="[SAMPLE] It can spot a truck from across the valley.",
                violates=True,
                why="Reveals range without giving a number.",
            )
        ],
    )
