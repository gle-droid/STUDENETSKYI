""".geo: a place on the map by its address. The map service is played by a MockTransport."""

from __future__ import annotations

import httpx
import pytest
from aiogram.methods import SendVenue

from app.services.geo_service import GeoService
from tests.conftest import CONNECTION_ID, PARTNER_ID, App
from tests.test_business import connect, dm_texts

FOUND = [{"lat": "48.8582599", "lon": "2.2945006", "display_name": "Эйфелева башня, 5, Avenue Anatole France, Париж, Франция"}]


def answers(app: App, response: httpx.Response | Exception) -> list[httpx.Request]:
    """The map service gives this answer. Returns the list of what it was asked."""
    asked: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if isinstance(response, Exception):
            raise response
        return response

    app.services.geo = GeoService(transport=httpx.MockTransport(handler), pause=0)
    return asked


async def test_the_partner_gets_the_place(app: App) -> None:
    await connect(app)
    asked = answers(app, httpx.Response(200, json=FOUND))
    await app.owner_in_business_chat().send(".geo Париж, Эйфелева башня")
    assert asked[0].url.params["q"] == "Париж Эйфелева башня"
    sent = app.env.calls.last(SendVenue)
    assert (sent.chat_id, sent.business_connection_id) == (PARTNER_ID, CONNECTION_ID)
    assert (sent.latitude, sent.longitude) == (48.8582599, 2.2945006)
    assert sent.title == "Париж, Эйфелева башня"
    assert sent.address.startswith("Эйфелева башня, 5")


async def test_the_same_address_is_asked_once(app: App) -> None:
    await connect(app)
    asked = answers(app, httpx.Response(200, json=FOUND))
    for address in ("Париж", "париж "):
        app.services.dispatcher._last_use.clear()
        await app.owner_in_business_chat().send(f".geo {address}")
    assert len(asked) == 1 and app.env.calls.count(SendVenue) == 2


@pytest.mark.parametrize(
    ("response", "answer"),
    [
        (httpx.Response(200, json=[]), "Не нашёл"),
        (httpx.Response(500), "не отвечает"),
        (httpx.Response(200, text="<html>"), "не отвечает"),
        (httpx.Response(200, json=[{"lat": "abc"}]), "не отвечает"),
        (httpx.ConnectTimeout("slow"), "не отвечает"),
    ],
)
async def test_nothing_is_sent_without_a_place(app: App, response: httpx.Response | Exception, answer: str) -> None:
    await connect(app)
    answers(app, response)
    await app.owner_in_business_chat().send(".geo абвгд")
    assert app.env.calls.count(SendVenue) == 0
    assert answer in dm_texts(app)[-1]


async def test_without_the_right_the_map_is_not_asked(app: App) -> None:
    await connect(app)
    info = await app.services.business.get(CONNECTION_ID)
    assert info is not None
    info.rights["can_reply"] = False
    asked = answers(app, httpx.Response(200, json=FOUND))
    await app.owner_in_business_chat().send(".geo Париж")
    assert not asked and app.env.calls.count(SendVenue) == 0


def place(address: str, latitude: str = "1") -> dict[str, str]:
    return {"lat": latitude, "lon": "2", "display_name": address}


async def test_the_place_with_the_typed_house_is_chosen(app: App) -> None:
    await connect(app)
    answers(app, httpx.Response(200, json=[place("Тверская улица, Москва, 125009"), place("7, Тверская улица, Москва", "55")]))
    await app.owner_in_business_chat().send(".geo Москва Тверская 7")
    assert app.env.calls.last(SendVenue).latitude == 55


def street(name: str, local: str, address: str) -> dict[str, object]:
    return {**place(address), "address": {"road": name, "city": "Город"}, "namedetails": {"name": local}}


def by_query(app: App, known: dict[str, list[dict[str, object]]]) -> list[str]:
    """The map answers by what it is asked. Returns the list of what it was asked."""
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["q"])
        return httpx.Response(200, json=known.get(asked[-1], []))

    app.services.geo = GeoService(transport=httpx.MockTransport(handler), pause=0)
    return asked


async def test_the_house_is_looked_for_by_the_local_name_of_the_street(app: App) -> None:
    await connect(app)
    found = {
        "Одесса Дерибасовская 10": [street("Дерибасовская улица", "Дерибасівська вулиця", "Дерибасовская улица, Фонтанка, Одесский район")],
        "Дерибасівська вулиця 10, Одесса": [{**place("10, Дерибасівська вулиця, Одесса", "46")}],
    }
    asked = by_query(app, found)
    await app.owner_in_business_chat().send(".geo Одесса, ул. Дерибасовская, д. 10, кв. 5")
    assert asked == ["Одесса Дерибасовская 10", "Дерибасівська вулиця 10, Одесса"]
    assert app.env.calls.last(SendVenue).latitude == 46


async def test_only_the_street_is_offered_and_not_sent(app: App) -> None:
    await connect(app)
    by_query(app, {"Киев Крещатик 999": [street("Крещатик", "Хрещатик", "Крещатик, <Киев>")]})
    await app.owner_in_business_chat().send(".geo Киев Крещатик 999")
    assert app.env.calls.count(SendVenue) == 0
    assert "Крещатик, <Киев>" in dm_texts(app)[-1]


async def test_a_village_of_the_region_is_not_the_city(app: App) -> None:
    await connect(app)
    by_query(
        app, {"Одесса Пушкинская 5": [street("Пушкинская улица", "Пушкінська вулиця", "5, Пушкинская улица, Николаевка, Одесская область")]}
    )
    await app.owner_in_business_chat().send(".geo Одесса, улица Пушкинская 5")
    assert app.env.calls.count(SendVenue) == 0
