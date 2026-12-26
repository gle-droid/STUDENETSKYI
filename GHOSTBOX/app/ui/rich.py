"""Menu texts as the blocks of a Telegram rich message.

A text stays ordinary Telegram HTML, so the same one serves both kinds of menu. Its layout is read line by line:

    <b>a line all in bold</b>      heading
    <i>a line all in italics</i>   small grey note
    • item  /  1. item             list
    left<TAB>right                 row of a table; a line that starts with a tab is its header
    <blockquote>…</blockquote>     quotation
    anything else                  paragraph
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from html.parser import HTMLParser
from itertools import groupby

from aiogram.types import (
    InlineKeyboardButton,
    InputRichBlockBlockQuotation,
    InputRichBlockButtons,
    InputRichBlockFooter,
    InputRichBlockList,
    InputRichBlockListItem,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockTable,
    InputRichBlockUnion,
    RichBlockTableCell,
    RichMessageButton,
    RichTextBold,
    RichTextCode,
    RichTextCustomEmoji,
    RichTextItalic,
    RichTextStrikethrough,
    RichTextUnderline,
    RichTextUnion,
    RichTextUrl,
)

Tag = tuple[str, str]  # name, link
Run = tuple[str, tuple[Tag, ...]]  # a piece of text and the tags around it
Line = list[Run]

TITLE_SIZE, HEADING_SIZE = 3, 4  # 1 is the largest; the text itself is about 5
STYLES: dict[str, Callable[..., RichTextUnion]] = {
    "b": RichTextBold,
    "i": RichTextItalic,
    "u": RichTextUnderline,
    "s": RichTextStrikethrough,
    "code": RichTextCode,
}
_ITEM_RE = re.compile(r"(?:•|(\d+)\.) +")


class _Runs(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[Tag] = []
        self.runs: list[Run] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs).get("emoji-id" if tag == "tg-emoji" else "href") or ""))

    def handle_endtag(self, tag: str) -> None:
        for i in reversed(range(len(self.tags))):
            if self.tags[i][0] == tag:
                del self.tags[i]
                return

    def handle_data(self, data: str) -> None:
        self.runs.append((data, tuple(self.tags)))


def _split(runs: Iterable[Run], separator: str) -> list[Line]:
    parts: list[Line] = [[]]
    for text, tags in runs:
        first, *rest = text.split(separator)
        for i, piece in enumerate((first, *rest)):
            if i:
                parts.append([])
            if piece:
                parts[-1].append((piece, tags))
    return parts


def _lines(text: str) -> list[Line]:
    parser = _Runs()
    parser.feed(text)
    parser.close()
    return _split(parser.runs, "\n")


def _all_in(line: Line, name: str) -> bool:
    """Everything that can be read is inside this tag; an emoji before it does not count."""
    words = [tags for text, tags in line if any(c.isalnum() for c in text)]
    return bool(words) and all(any(tag == name for tag, _ in tags) for tags in words)


def _rich(line: Line, without: str = "") -> RichTextUnion:
    parts: list[RichTextUnion] = []
    for text, tags in line:
        value: RichTextUnion = text
        for name, link in reversed(tags):
            if name == "a" and link:
                value = RichTextUrl(text=value, url=link)
            elif name == "tg-emoji":
                value = RichTextCustomEmoji(custom_emoji_id=link, alternative_text=text)
            elif name in STYLES and name != without:
                value = STYLES[name](text=value)
        parts.append(value)
    return parts[0] if len(parts) == 1 else parts


def _marker(line: Line) -> re.Match[str] | None:
    """The bullet or the number. It stands outside of tags, so a chat called "1. Work" in bold is not a list."""
    return _ITEM_RE.match(line[0][0]) if line and not line[0][1] else None


def _kind(line: Line) -> str:
    if not "".join(text for text, _ in line).strip():
        return ""
    if any(tag == "blockquote" for _, tags in line for tag, _ in tags):
        return "quote"
    if any("\t" in text for text, _ in line):
        return "table"
    if marker := _marker(line):
        return "numbers" if marker[1] else "list"
    return "heading" if _all_in(line, "b") else "note" if _all_in(line, "i") else "paragraph"


def _item(line: Line) -> InputRichBlockListItem:
    marker = _marker(line)
    assert marker is not None
    text, tags = line[0]
    rest = [(text[marker.end() :], tags), *line[1:]] if text[marker.end() :] else line[1:]
    blocks: list[InputRichBlockUnion] = [InputRichBlockParagraph(text=_rich(rest) if rest else "")]
    return InputRichBlockListItem(blocks=blocks, value=int(marker[1]), type="1") if marker[1] else InputRichBlockListItem(blocks=blocks)


def _row(line: Line) -> list[RichBlockTableCell]:
    cells = _split(line, "\t")
    header = not cells[0]
    return [
        RichBlockTableCell(text=_rich(cell) if cell else None, align="right" if i else "left", valign="top", is_header=header or None)
        for i, cell in enumerate(cells)
    ]


def text_blocks(text: str, size: int = TITLE_SIZE) -> list[InputRichBlockUnion]:
    """`size`: of the first heading; the others are HEADING_SIZE."""
    blocks: list[InputRichBlockUnion] = []
    for kind, group in groupby(_lines(text), _kind):
        lines = list(group)
        if kind == "table":
            blocks.append(InputRichBlockTable(cells=[_row(line) for line in lines], is_compact=True))
        elif kind in {"list", "numbers"}:
            blocks.append(InputRichBlockList(items=[_item(line) for line in lines]))
        elif kind == "quote":
            blocks.append(InputRichBlockBlockQuotation(blocks=[InputRichBlockParagraph(text=_rich(line)) for line in lines]))
        elif kind == "note":
            blocks += [InputRichBlockFooter(text=_rich(line, without="i")) for line in lines]
        elif kind == "heading":
            for line in lines:
                blocks.append(InputRichBlockSectionHeading(text=_rich(line, without="b"), size=size))
                size = HEADING_SIZE
        elif kind == "paragraph":
            blocks += [InputRichBlockParagraph(text=_rich(line)) for line in lines]
    return blocks


def buttons_block(row: Iterable[InlineKeyboardButton], label: Callable[[str], RichTextUnion] = str) -> InputRichBlockButtons:
    """`label` makes the text of a button."""

    def rich(b: InlineKeyboardButton) -> RichMessageButton:
        return RichMessageButton(text=label(b.text), style=b.style, callback_data=b.callback_data, url=b.url, copy_text=b.copy_text)

    return InputRichBlockButtons(buttons=[rich(b) for b in row])
