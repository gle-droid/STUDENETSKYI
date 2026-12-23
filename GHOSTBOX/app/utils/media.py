"""Extract media information from Telegram messages."""

from __future__ import annotations

from dataclasses import dataclass

from aiogram.types import Message


@dataclass(frozen=True)
class MediaInfo:
    media_type: str
    file_id: str
    file_unique_id: str | None
    file_size: int | None
    mime_type: str | None
    file_name: str | None


DEFAULT_EXT = {
    "photo": "jpg",
    "video": "mp4",
    "animation": "mp4",
    "video_note": "mp4",
    "voice": "ogg",
    "audio": "mp3",
    "sticker": "webp",
    "document": "bin",
}


def extract_media(message: Message) -> MediaInfo | None:
    if message.photo:
        photo = message.photo[-1]  # largest size
        return MediaInfo("photo", photo.file_id, photo.file_unique_id, photo.file_size, "image/jpeg", None)
    for media_type in ("video", "animation", "document", "audio", "voice", "video_note", "sticker"):
        obj = getattr(message, media_type, None)
        if obj is None:
            continue
        return MediaInfo(
            media_type,
            obj.file_id,
            getattr(obj, "file_unique_id", None),
            getattr(obj, "file_size", None),
            getattr(obj, "mime_type", None),
            getattr(obj, "file_name", None),
        )
    return None


def is_sticker_or_gif(message: Message) -> bool:
    """A sticker, a GIF, or a .gif sent as a file. Emoji in a text are not stickers."""
    file = message.document
    return bool(message.sticker or message.animation or (file and file.mime_type == "image/gif"))


def message_type(message: Message) -> str:
    media = extract_media(message)
    if media is not None:
        return media.media_type
    for kind in ("location", "contact", "poll", "dice", "venue", "story", "checklist"):
        if getattr(message, kind, None) is not None:
            return kind
    return "text"


def message_text(message: Message) -> str | None:
    """Plain text of a message (text or caption), with short placeholders for special types."""
    if message.text:
        return message.text
    if message.caption:
        return message.caption
    if message.sticker and message.sticker.emoji:
        return message.sticker.emoji
    if message.location:
        return f"{message.location.latitude:.5f}, {message.location.longitude:.5f}"
    if message.contact:
        name = " ".join(p for p in (message.contact.first_name, message.contact.last_name) if p)
        return f"{name} {message.contact.phone_number}".strip()
    if message.poll:
        return message.poll.question
    if message.dice:
        return f"{message.dice.emoji} {message.dice.value}"
    return None


def extension_for(media: MediaInfo) -> str:
    if media.file_name and "." in media.file_name:
        ext = media.file_name.rsplit(".", 1)[-1].lower()
        if ext.isalnum() and len(ext) <= 8:
            return ext
    if media.mime_type and "/" in media.mime_type:
        sub = media.mime_type.split("/", 1)[1].split(";")[0].lower()
        mapping = {"jpeg": "jpg", "quicktime": "mov", "mpeg": "mp3", "x-tgsticker": "tgs", "ogg": "ogg"}
        sub = mapping.get(sub, sub)
        if sub.isalnum() and len(sub) <= 8:
            return sub
    return DEFAULT_EXT.get(media.media_type, "bin")
