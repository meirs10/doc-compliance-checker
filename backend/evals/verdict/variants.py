"""What is compared. Every model gets the same prompt, input, effort and answer limit."""

from dataclasses import dataclass

from app.llm import Effort


@dataclass(frozen=True)
class Variant:
    model: str
    effort: Effort = "medium"


VARIANTS = {
    "glm-flash": Variant("z-ai/glm-5.3-flash"),
    "helium": Variant("google/gemini-helium"),
    "sonnet": Variant("anthropic/claude-sonnet-5.6"),
}
