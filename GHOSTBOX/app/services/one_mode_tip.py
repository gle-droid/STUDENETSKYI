"""A friendly tip for the owner: two functions that answer in one chat talk over each other.

Only the functions that write to the other person count. Deleting (`.antimat`, `.mute`) or archives go well with any of them.
Nothing is switched off: the owner decides.
"""

from __future__ import annotations

import time

from app.commands.registry import CommandRegistry
from app.i18n import t
from app.services.chat_modes import ECHO, MEME, RHYME, ROAST, ROLE, SOKRAT, TWIN, ChatModes
from app.utils.formatting import h

ANSWERING = (RHYME, ROLE, TWIN, "bull", ROAST, MEME, SOKRAT, ECHO)


async def answering_modes(modes: ChatModes, user_id: int, chat_id: int) -> set[str]:
    """Which functions answer the other person in this chat now."""
    found = set()
    for mode in ANSWERING:
        enabled, config = await modes.active(user_id, chat_id, mode)
        until = config.get("until")
        if enabled and (until is None or until > time.time()):
            found.add(mode)
    return found


def tip(registry: CommandRegistry, lang: str, title: str, before: set[str], after: set[str]) -> str | None:
    """The text, when one more function has just been switched on next to another one."""
    if len(after) < 2 or not after - before:
        return None
    lines = []
    for mode in ANSWERING:
        if mode in after and (feature := registry.feature(mode)) is not None:
            lines.append(
                f"{feature.emoji} {t(lang, f'feat.{mode}.title')}: <code>{h(t(lang, f'cmd.{feature.commands[-1]}.syntax'))}</code>"
            )
    return t(lang, "tip.one_mode", chat=h(title), modes="\n".join(lines))
