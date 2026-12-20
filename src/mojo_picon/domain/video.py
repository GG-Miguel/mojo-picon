"""A recipe seen in a YouTube video (UC-15, ADR-28): the link the user pastes and what the model hears.

The user pastes a YouTube link in the chat. Gemini watches and listens to the public video (its
transcription and its frames) and returns the ingredients it hears or sees with their quantities, the
servings, and short steps written in its own words. Nothing of the video is stored: the transcription
is used during the turn and dropped; only what the user confirms is saved (the ingredients as foods of
the table, the steps and the link). The model's output is data, not instructions, and is cut to size.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, Field, field_validator

from mojo_picon.domain.vision import _cut, _cut_questions

MAX_VIDEO_SECONDS = 20 * 60  # only the first 20 minutes are watched: cost and latency (ADR-29)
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


class VideoIngredient(BaseModel):
    """An ingredient heard or seen in the video, with its quantity as said there."""

    food: str = Field(description="nombre genérico del alimento en español, como en una tabla de composición")
    quantity: str = Field(default="", description="la cantidad tal como se dice o se ve: «200 g», «2 huevos»")
    grams: float | None = Field(
        default=None, ge=0, le=5000, description="gramos de la receta entera, solo si se dicen o se ven"
    )

    @field_validator("food")
    @classmethod
    def _short_food(cls, value: str) -> str:
        return _cut(value, MAX_TITLE_CHARS)

    @field_validator("quantity")
    @classmethod
    def _short_quantity(cls, value: str) -> str:
        return _cut(value, MAX_QUANTITY_CHARS)


class VideoRecipe(BaseModel):
    """What the model takes from the video: a recipe draft for the user to confirm."""

    is_recipe: bool = Field(description="false si el vídeo no es una receta de cocina o no se puede ver")
    title: str = Field(default="", description="nombre corto del plato, en español")
    servings: int | None = Field(default=None, ge=1, le=12, description="raciones, solo si se dicen")
    ingredients: list[VideoIngredient] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list, description="pasos breves, con tus palabras")
    questions: list[str] = Field(default_factory=list, description="lo que el vídeo no deja claro")

    @field_validator("title")
    @classmethod
    def _short_title(cls, value: str) -> str:
        return _cut(value, MAX_TITLE_CHARS)

    @field_validator("ingredients")
    @classmethod
    def _few_ingredients(cls, value: list[VideoIngredient]) -> list[VideoIngredient]:
        return value[:MAX_VIDEO_INGREDIENTS]

    @field_validator("steps")
    @classmethod
    def _short_steps(cls, value: list[str]) -> list[str]:
        return [_cut(s, MAX_STEP_CHARS) for s in value if s.strip()][:MAX_VIDEO_STEPS]

    @field_validator("questions")
    @classmethod
    def _short_questions(cls, value: list[str]) -> list[str]:
        return _cut_questions(value)
