"""
The two characters of dialogue videos (research_notes/dialogue-framework.md): who explains, who learns, what they
look and sound like.

Read from `cast.json` in the characters directory: `media/characters/` at the repo root (gitignored, since the
images are not ours to publish), or the directory in $SYLLABYTE_CAST_DIR. Swapping the characters means editing
that one file and its images:

    {
      "explainer": {"name": "Peter",  "image": "peter.png",  "voice": "am_michael", "side": "right"},
      "peer":      {"name": "Stewie", "image": "stewie.png", "voice": "bm_george",  "side": "left"}
    }

`voice` is a Kokoro voice id; its first letter is its accent ("a" American, "b" British).
`elevenlabs_voice` (optional) is the ElevenLabs voice id the character speaks in when the videos' voices come from
ElevenLabs (SYLLABYTE_TTS=elevenlabs on the worker; animation_agent/tts.py ElevenLabsBackend).
`caption_colour` (optional, "#RRGGBB") is the colour of that character's captions, so a viewer can tell who is
speaking from the words alone. Left out, the explainer's are white and the peer's pale lavender: both stay apart
from the colour-key colours (models.KeyColour) that captions use for the diagram's terms.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from syllabyte_common.models import Speaker

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CAST_DIR = REPO_ROOT / "media" / "characters"
CAST_FILE = "cast.json"
DEFAULT_CAPTION_COLOURS = {"explainer": "#FFFFFF", "peer": "#C9B8FF"}


class Character(BaseModel):
    name: str
    image: str  # file in the cast directory: a PNG with a transparent background
    voice: str  # Kokoro voice id
    elevenlabs_voice: str | None = None  # ElevenLabs voice id, for SYLLABYTE_TTS=elevenlabs
    side: Literal["left", "right"]
    caption_colour: str | None = None  # "#RRGGBB"; None: the role's default (DEFAULT_CAPTION_COLOURS)


class Cast(BaseModel):
    explainer: Character
    peer: Character

    def of(self, speaker: Speaker) -> Character:
        return self.explainer if speaker == "explainer" else self.peer

    def voice_for(self, speaker: Speaker, backend: str = "kokoro") -> str:
        """The voice `speaker` speaks in with `backend` ("elevenlabs": the elevenlabs_voice; otherwise Kokoro's)."""
        character = self.of(speaker)
        if backend != "elevenlabs":
            return character.voice
        if not character.elevenlabs_voice:
            raise CastError(f"{character.name} has no elevenlabs_voice in {cast_dir() / CAST_FILE}")
        return character.elevenlabs_voice

    def caption_colour(self, speaker: Speaker) -> tuple[int, int, int]:
        hex_ = (self.of(speaker).caption_colour or DEFAULT_CAPTION_COLOURS[speaker]).lstrip("#")
        return tuple(int(hex_[i: i + 2], 16) for i in (0, 2, 4))


class CastError(Exception):
    pass


def cast_dir() -> Path:
    return Path(os.environ.get("SYLLABYTE_CAST_DIR", DEFAULT_CAST_DIR))


def load_cast(directory: Path | None = None) -> Cast:
    directory = directory or cast_dir()
    path = directory / CAST_FILE
    if not path.exists():
        raise CastError(f"dialogue videos need {path} (see syllabyte_common/cast.py for its format)")
    cast = Cast.model_validate_json(path.read_text())
    for role in ("explainer", "peer"):
        image = directory / getattr(cast, role).image
        if not image.exists():
            raise CastError(f"{path}: the {role}'s image {image} does not exist")
    if cast.explainer.side == cast.peer.side:
        raise CastError(f"{path}: the two characters need different sides")
    for role in ("explainer", "peer"):
        colour = getattr(cast, role).caption_colour
        if colour is not None and not re.fullmatch(r"#[0-9A-Fa-f]{6}", colour):
            raise CastError(f"{path}: the {role}'s caption_colour {colour!r} is not #RRGGBB")
    if cast.caption_colour("explainer") == cast.caption_colour("peer"):
        raise CastError(f"{path}: the two characters need different caption colours")
    return cast


def image_path(character: Character, directory: Path | None = None) -> Path:
    return (directory or cast_dir()) / character.image


def cast_fingerprint(directory: Path | None = None) -> str:
    """Changes when the cast file or either image changes, so cached dialogue videos are remade."""
    directory = directory or cast_dir()
    cast = load_cast(directory)
    h = hashlib.sha256((directory / CAST_FILE).read_bytes())
    for character in (cast.explainer, cast.peer):
        h.update(image_path(character, directory).read_bytes())
    return h.hexdigest()
