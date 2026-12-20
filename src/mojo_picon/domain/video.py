"""A recipe seen in a YouTube video (UC-15, ADR-28): the link the user pastes and what the model hears.

The user pastes a YouTube link in the chat. Gemini watches and listens to the public video (its
transcription and its frames) and returns the ingredients it hears or sees with their quantities, the
servings, and short steps written in its own words. Nothing of the video is stored: the transcription
is used during the turn and dropped; only what the user confirms is saved (the ingredients as foods of
the table, the steps and the link). The model's output is data, not instructions, and is cut to size.
"""

from __future__ import annotations

import re
from typing import Annotated
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, Field, field_validator

from mojo_picon.domain.vision import MAX_QUESTION_CHARS, MAX_QUESTIONS, _cut

# Only the first 30 minutes are watched: cost and latency (ADR-29). Vertex clips the audio too, so
# no video costs more than this (measured at 20 minutes: 30,001 audio tokens, about $0.033).
MAX_VIDEO_SECONDS = 30 * 60
# One frame every 10 s: the recipe is in what is said, not in the frames. About 32 tokens per second
# (7 of frames, 25 of audio) instead of about 95 at Gemini's default of one frame per second (ADR-29).
VIDEO_FPS = 0.1
MAX_VIDEO_INGREDIENTS = 20  # as a recipe (tools/recipes.MAX_INGREDIENTS)
MAX_VIDEO_STEPS = 10  # as a saved recipe (tools/recipes.MAX_STEPS)
MAX_STEP_CHARS = 200
MAX_TITLE_CHARS = 60
MAX_QUANTITY_CHARS = 40
# The video analysis travels at the end of the user's message between these tags (vision/video.py);
# the API neutralises them in the user's own words, as the photo tags.
VIDEO_OPEN, VIDEO_CLOSE = "<datos_video>", "</datos_video>"

_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_LINK = re.compile(r"(?<![\w.-])(?:https?://)?(?:[\w-]+\.)?(?:youtube\.com|youtu\.be)/[^\s<>\"'()]+", re.IGNORECASE)
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


def youtube_url(text: str) -> str | None:
    """The first YouTube video linked in the text, as https://www.youtube.com/watch?v=ID; None if none.

    Accepted: youtube.com/watch?v=ID, youtu.be/ID, youtube.com/shorts/ID, /live/ID and /embed/ID, on
    www, m. or music. Anything else (channels, playlists, look-alike hosts) is not a video link.
    """
    for match in _LINK.finditer(text):
        link = match.group(0).rstrip(".,;:!?")
        parts = urlsplit(link if "://" in link else "https://" + link)
        host = (parts.hostname or "").lower()
        video_id = None
        if host == "youtu.be":
            video_id = parts.path.strip("/").split("/")[0]
        elif host in _HOSTS:
            segments = [s for s in parts.path.split("/") if s]
            if segments[:1] == ["watch"]:
                video_id = (parse_qs(parts.query).get("v") or [""])[0]
            elif len(segments) >= 2 and segments[0] in ("shorts", "live", "embed"):
                video_id = segments[1]
        if video_id and _VIDEO_ID.fullmatch(video_id):
            return f"https://www.youtube.com/watch?v={video_id}"
    return None


# The limits are also in the JSON schema sent to Gemini (maxLength, maxItems): on 2026-12-20 the first
# real call looped inside `title` («…sano y feliz con una dieta equilibrada…») until it ran out of output
# tokens, and the JSON arrived cut, without ingredients. The validators still cut, before validation,
# whatever a model sends beyond them, so a draft is cut, never rejected.
def _text(value: object, limit: int) -> object:
    return _cut(value, limit) if isinstance(value, str) else value


def _texts(value: object, limit: int, count: int) -> object:
    if not isinstance(value, list):
        return value
    return [_cut(v, limit) if isinstance(v, str) else v for v in value if not isinstance(v, str) or v.strip()][:count]


class VideoIngredient(BaseModel):
    """An ingredient heard or seen in the video, with its quantity as said there."""

    food: str = Field(
        max_length=MAX_TITLE_CHARS,
        description="nombre genérico del alimento en español, como en una tabla de composición (pocas palabras)",
    )
    quantity: str = Field(
        default="",
        max_length=MAX_QUANTITY_CHARS,
        description="la cantidad tal como se dice o se ve: «200 g», «2 huevos»",
    )
    grams: float | None = Field(
        default=None, ge=0, le=5000, description="gramos de la receta entera, solo si se dicen o se ven"
    )

    @field_validator("food", mode="before")
    @classmethod
    def _short_food(cls, value: object) -> object:
        return _text(value, MAX_TITLE_CHARS)

    @field_validator("quantity", mode="before")
    @classmethod
    def _short_quantity(cls, value: object) -> object:
        return _text(value, MAX_QUANTITY_CHARS)


Step = Annotated[str, Field(max_length=MAX_STEP_CHARS)]
Question = Annotated[str, Field(max_length=MAX_QUESTION_CHARS)]


class VideoRecipe(BaseModel):
    """What the model takes from the video: a recipe draft for the user to confirm."""

    is_recipe: bool = Field(description="false si el vídeo no es una receta de cocina o no se puede ver")
    title: str = Field(
        default="", max_length=MAX_TITLE_CHARS, description="nombre corto del plato, en español, como mucho 8 palabras"
    )
    servings: int | None = Field(default=None, ge=1, le=12, description="raciones, solo si se dicen")
    ingredients: list[VideoIngredient] = Field(default_factory=list, max_length=MAX_VIDEO_INGREDIENTS)
    steps: list[Step] = Field(
        default_factory=list,
        max_length=MAX_VIDEO_STEPS,
        description="pasos breves, una frase cada uno, con tus palabras",
    )
    questions: list[Question] = Field(
        default_factory=list, max_length=MAX_QUESTIONS, description="lo que el vídeo no deja claro"
    )

    @field_validator("title", mode="before")
    @classmethod
    def _short_title(cls, value: object) -> object:
        return _text(value, MAX_TITLE_CHARS)

    @field_validator("ingredients", mode="before")
    @classmethod
    def _few_ingredients(cls, value: object) -> object:
        return value[:MAX_VIDEO_INGREDIENTS] if isinstance(value, list) else value

    @field_validator("steps", mode="before")
    @classmethod
    def _short_steps(cls, value: object) -> object:
        return _texts(value, MAX_STEP_CHARS, MAX_VIDEO_STEPS)

    @field_validator("questions", mode="before")
    @classmethod
    def _short_questions(cls, value: object) -> object:
        return _texts(value, MAX_QUESTION_CHARS, MAX_QUESTIONS)
