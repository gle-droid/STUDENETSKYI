"""The short films on top of the menu screens.

They are ready-made files (sources in `design/banners`): `<screen>.<language>.mp4`, or `<screen>.mp4` when nothing in the
picture is written in a language. A film is uploaded the first time it is shown; after that its Telegram `file_id` is enough.
"""

from __future__ import annotations

from pathlib import Path

FILMS = Path(__file__).resolve().parent.parent / "assets" / "banners"
WIDTH, HEIGHT = 1280, 640


class BannerStore:
    def __init__(self, directory: Path = FILMS) -> None:
        self.directory = directory
        self._file_ids: dict[Path, str] = {}

    def path(self, key: str, lang: str) -> Path | None:
        """The film's file. None: there is no such film, and the menu is shown without it."""
        names = (f"{key}.{'en' if lang == 'en' else 'ru'}.mp4", f"{key}.mp4")
        return next((path for name in names if (path := self.directory / name).is_file()), None)

    def file_id(self, path: Path) -> str | None:
        return self._file_ids.get(path)

    def remember(self, path: Path, file_id: str) -> None:
        self._file_ids[path] = file_id

    def forget(self, path: Path) -> None:
        self._file_ids.pop(path, None)
