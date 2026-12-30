"""Shared schema for Groq output and the public chat response."""

from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from typing_extensions import Annotated

# Historical reference strings used only by legacy evaluation fixtures.
UNKNOWN_MESSAGE = "Cette information ne figure pas dans la politique."
REFUSAL_MESSAGE = (
    "Désolé, je peux uniquement vous renseigner sur les congés, le télétravail, "
    "les frais et le suivi RH."
)


class HRContent(BaseModel):
    reponse: str = Field(min_length=1)
    section_citee: Annotated[int, Field(ge=1, le=4)] | None
    confiance: float = Field(ge=0, le=1)


class HRResponse(HRContent):
    intention: Literal["question", "action", "hors"]
    mode: str


def parse_content(data):
    try:
        return HRContent.model_validate(data)
    except ValidationError as exc:
        from llm.llm_provider import GroqAPIError
        raise GroqAPIError("Le JSON de Groq ne respecte pas le format de réponse RH.") from exc


def format_answer(state, message, section=None, confidence=1.0, *, mode):
    return HRResponse(intention=state["route"], reponse=message, section_citee=section,
                      confiance=confidence, mode=mode).model_dump()

