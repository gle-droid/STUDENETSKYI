""".geo: send a place on the map by its address.

It goes as a venue, a card with a name and an address: not as "my location", which would
claim that the owner is there.
"""

from __future__ import annotations

import html

from app.commands.context import CommandContext
from app.commands.errors import CommandError, UsageError
from app.commands.implementations.automation import ALL
from app.commands.parser import ParsedCommand
from app.commands.registry import Category, CommandRegistry, CommandSpec, Feature
from app.services.geo_service import GeoUnavailable

MAX_ADDRESS = 200
MAX_TITLE = 100


def parse_geo(parsed: ParsedCommand) -> str:
    address = " ".join(parsed.raw_args.split())
    if not 2 <= len(address) <= MAX_ADDRESS:
        raise UsageError("usage.geo")
    return address


async def geo(ctx: CommandContext, address: str) -> None:
    try:
        place = await ctx.services.geo.find(address, ctx.lang)
    except GeoUnavailable:
        raise CommandError("geo.unavailable") from None
    if place is None:
        raise CommandError("geo.not_found")
    if not place.exact:
        raise CommandError("geo.no_house", place=html.escape(place.address[:MAX_ADDRESS]))
    await ctx.sender.send_venue(place.latitude, place.longitude, address[:MAX_TITLE], place.address[:MAX_ADDRESS])


def register(registry: CommandRegistry) -> None:
    registry.add_feature(Feature("geo", Category.TOOLS, "📍", ("geo",), order=9))
    registry.add(CommandSpec("geo", "geo", geo, ALL, parse=parse_geo, any_text=True, sends_to_chat=True, cooldown=5.0))
