# Progress (handoff between sessions)

All functions from the table in README.md work and are covered by tests (`pytest`, also on PostgreSQL through `TEST_DATABASE_URL`).

Where things are:
- `app/handlers/business.py` — the order in which a message of a connected chat is processed; `app/services/update_order.py` keeps a
  message, its edit and its deletion in order.
- `app/services/chat_modes.py` — every mode of a chat (echo, sokrat, ghost, mute...), read with one query and kept in memory.
  A new value that depends on the old one (a counter, a list of words) is saved with `change`, otherwise parallel messages lose it.
- `app/services/feature_switch.py` — what happens when a function or a chat is switched off.
- `app/services/nodelete_service.py` — `.nodelete`: the owner's messages are kept in the memory only and sent again when the other person deletes them.
- `app/services/auto_answers.py` — when both people in a chat have the bot, their automatic modes must not answer each other.
- `app/integrations/telegram.py` — retries, limits and the explanation of Telegram errors for people;
  `app/integrations/telegram_session.py` — answers aiogram gives up on (a web page instead of JSON, an update of an unknown kind).
- The menu: a handler returns a `Screen` (a film, a text, rows of buttons), `app/ui/screen.py` shows it as a rich message and, if that is
  refused or the person chose /simple, as an ordinary one; `app/ui/rich.py` turns the text into blocks (its docstring lists the marks);
  the films are in `app/assets/banners`, their sources in `design/banners`.
- Films on an iPhone: the app plays a film of a rich message only if it has the whole file at the moment it draws the message, so the first
  time the picture stands still. `ScreenPresenter._wake` changes the name of an anchor nobody sees, the app draws the message again, and
  the film goes. On Android such a change starts the film from the beginning, therefore every film is as long as the pause between the
  changes (`WAKE_AFTER`) and is calm at its ends. In /simple the film is an ordinary GIF of Telegram and needs none of this.
- Payments: `app/handlers/pro.py`, `app/services/{pro_service,growth_service,payment_restore}.py`; a failed database — `app/handlers/errors.py`.
- `tests/crawler.py` presses every button, `tests/test_command_matrix.py` runs every command in every kind of chat.
- `tests/fake_api.py` runs the whole process against a fake Telegram server (start, stop, crash, backlog).

Rules that must stay:
- the days of a purchase and its record are saved in one transaction; a gift is used up by `redeemed_at`, never by `redeemed_by`
  (that one becomes empty when the person deletes their data);
- one running copy of the bot; `.spam` at most 100 messages, one at a time, and the partner's "стоп" stops it;
- donations are not reported to the admin; no way around Telegram's limits; view-once media are not saved;
- messages are stored only when the person has switched it on.

Known limits:
- filters (`.antimat`, `.ban`) look at new messages, not at edited ones; media replaced by an edit are not recorded;
- a refund of Stars does not take Pro back;
- a group that becomes a supergroup gets a new chat id: a `.spam` running there stops.
