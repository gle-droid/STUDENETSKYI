"""Parser for GHOSTBOX dot-commands: `.name arg1 "quoted arg" 10`.

Supported quotes: "…", «…», “…”, „…“. Inside quotes a backslash escapes the next character.
Emoji, Cyrillic and any other Unicode text are kept as-is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# Other names of commands. Any other Russian word after a dot is ordinary text.
ALIASES = {
    "рифма": "rhyme",
    "анрифма": "unrhyme",
    "роль": "roll",
    "анроль": "unroll",
    "двойник": "twin",
    "андвойник": "untwin",
    "role": "roll",
    "unrole": "unroll",
}
COMMAND_RE = re.compile(rf"^\.([A-Za-z][A-Za-z0-9_]{{0,31}}|{'|'.join(ALIASES)})(?=\s|$)(.*)\Z", re.DOTALL | re.IGNORECASE)
QUOTES = {'"': '"', "«": "»", "“": "”", "„": "“"}


class ParseError(ValueError):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class Token:
    value: str
    quoted: bool = False


@dataclass(frozen=True)
class ParsedCommand:
    name: str
    raw_args: str
    tokens: list[Token] = field(default_factory=list)
    error: str | None = None  # tokenizer error key (e.g. unclosed quote)

    @property
    def args(self) -> list[str]:
        return [t.value for t in self.tokens]


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch in QUOTES:
            closing = QUOTES[ch]
            i += 1
            buf: list[str] = []
            closed = False
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    buf.append(text[i + 1])
                    i += 2
                    continue
                if c == closing:
                    closed = True
                    i += 1
                    break
                buf.append(c)
                i += 1
            if not closed:
                raise ParseError("unclosed_quote")
            tokens.append(Token("".join(buf), quoted=True))
            continue
        start = i
        while i < n and not text[i].isspace():
            i += 1
        tokens.append(Token(text[start:i]))
    return tokens


def looks_like_command(text: str | None) -> bool:
    return bool(text) and COMMAND_RE.match(text.strip()) is not None  # type: ignore[union-attr]


def parse_command(text: str | None) -> ParsedCommand | None:
    """Return a ParsedCommand if `text` is a dot-command, otherwise None."""
    if not text:
        return None
    match = COMMAND_RE.match(text.strip())
    if not match:
        return None
    name = match.group(1).lower()
    name = ALIASES.get(name, name)
    raw_args = match.group(2).strip()
    try:
        tokens = tokenize(raw_args)
    except ParseError as exc:
        return ParsedCommand(name=name, raw_args=raw_args, tokens=[], error=exc.key)
    return ParsedCommand(name=name, raw_args=raw_args, tokens=tokens)
