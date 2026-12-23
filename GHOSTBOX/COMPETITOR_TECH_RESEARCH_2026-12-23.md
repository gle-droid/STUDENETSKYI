# GHOSTBOX competitor technology review

**Research date:** 2026-12-23  
**Scope:** public product pages, public repositories, Telegram's current Bot API and MTProto documentation, and the live GHOSTBOX Railway deployment.  
**Important:** competitor feature descriptions are vendor claims unless confirmed by source code or Telegram documentation. No competitor credentials, private systems, or non-public interfaces were accessed.

## Executive summary

There are two architectures in this market:

1. **Telegram Business bot / Bot API** — the bot receives updates for the owner's connected private chats. This is the architecture GHOSTBOX already uses.
2. **MTProto userbot** — a client session logged into the owner's Telegram account. One public project, tgsave, documents this design using Telethon. A user session is highly privileged and its session file is equivalent to account access; it is not a safe default for a multi-user public service.

Several commercial products advertise View Once capture by replying to the message before opening it. Public evidence does not establish that this is a stable, generally available Bot API feature. Another open-source Business bot (Vestige) explicitly says Telegram no longer passes View Once media to bots consistently, and that its optional handler only applies if media actually arrives in a reply. Telegram's Bot API does not document a stable `ttl_seconds` or `view_once` field. Treat reply-before-open as a conditional behavior to test, not as a guaranteed API contract.

## Competitor architecture matrix

| Project | Publicly stated architecture | Publicly stated View Once behaviour | Evidence quality |
|---|---|---|---|
| SaveContent | Hosted Telegram bot; Telegram Business / Chat Automation for private chats | Claims replying before opening can make the original available to its connected bot | Product claim; hosted implementation is not public |
| Zorge | Telegram Business / Chat Automation | Claims a visible reply before opening is required; sender sees the reply | Product claim |
| Amber | Telegram Business API | Claims reply-before-open support for disappearing media | Product claim |
| Vestige (open source) | Python, aiogram, official Telegram Business Bot API, SQLite | Says Telegram no longer passes View Once media to bots reliably; handler only works if a media object is actually present in a reply | Public source and documentation |
| Vaulty (open source) | Python, aiogram, SQLAlchemy; SQLite locally and PostgreSQL option; polling/webhook; Managed Bots | Claims support for media that is actually exposed through Business API, including reply-related cases; README cautions availability depends on Telegram | Public source and documentation |
| AZiPA Telegram Chat Automation (open source) | Node.js on Telegram Serverless via `@tgcloud/cli`, built-in SQLite, GitHub Actions deployment | Claims a reply-before-open workflow | Public source and documentation |
| tgsave (open source) | Python + Telethon (MTProto) userbot; separate bot process for UI | Claims capture via a logged-in user session | Public source; high account-security cost |

### What is worth learning from competitors

- Business API competitors share GHOSTBOX's base architecture; a second full user-account session is not automatically necessary.
- The strongest product patterns are private-chat selection, immediate archival of ordinary media, deleted/edit history, search, clear retention controls, export, and an in-chat control panel.
- Some projects stream media to the archive without persisting raw media on their own host; others cache it to survive Telegram file-reference expiry. GHOSTBOX already has a disk-backed queue and HTML archive, so storage and retention can be tuned without changing the chat integration.
- Some competitors offer a free trial and then Stars subscriptions. Public pages currently show Zorge at 69 Stars for the first month (when eligible), then 149 Stars/month; Amber lists 69 Stars/month and 479 Stars/year. SaveContent advertises free and optional paid plans but does not expose a simple fixed price on its public FAQ.

## Telegram protocol facts

- Telegram's Business bot documentation describes connected business accounts, their permissions, and the message/edit/delete update types.
- The current Bot API documentation includes `reply_to_message`, but explicitly says it may be absent when replying to an ephemeral message.
- Bot API `has_protected_content` means the message cannot be forwarded. It is not a documented View Once marker.
- A search of the current Bot API reference found no documented `ttl_seconds` field.
- The MTProto schema does include `ttl_seconds` on photo/document media. Telegram's client guidance says View Once media should be locally deleted after the viewer/player closes. This protocol visibility does not mean that a bot can obtain it or that client-side deletion rules can be ignored.

## GHOSTBOX audit

Current public code reviewed in the live branch:

- `GHOSTBOX/app/handlers/business.py`: handles Telegram Business updates and has a structure-only diagnostic for owner replies.
- `GHOSTBOX/app/commands/implementations/messages.py` and `GHOSTBOX/app/services/ghost_service.py`: `.onesave` requires the owner to reply to a message. `GhostService.copy_to_owner` first tries to send the exposed `file_id` as the original media type; after Telegram returns `SelfDestructingPhoto`, it makes one additional Bot API `copyMessage` attempt. Production logs now confirm that this fallback is also rejected for the tested View Once cases. It does not disguise the media as another type.
- `GHOSTBOX/app/utils/media.py`: extracts photo, video, animation, document, audio, voice, video note and sticker objects from Bot API messages.
- `GHOSTBOX/app/services/message_store.py`: stores incoming Business messages and media metadata, then downloads available files through a bounded background queue. It retries transient download failures, marks oversized or unavailable files, enforces disk/user quotas, and removes orphaned files.
- `GHOSTBOX/app/services/archive_service.py`: streams paginated messages into size-limited, self-contained HTML parts, embeds saved media as base64, and uses HTML autoescaping plus a restrictive Content Security Policy.
- Test coverage: `tests/test_media.py` currently concentrates on photo download/storage failure cases; `tests/test_archive.py` covers archive media embedding and missing-file states; `tests/test_ghost.py` covers ordinary message/sticker copy and reply behavior. There is no dedicated `.onesave` regression test, and media extraction is not comprehensively parameterized across video, round video, voice, audio and document types.

### Observed live Railway evidence

The production service is `ghostbox-bot` in Railway project `Ghostbox`.

- Latest deployment at the time of review: SUCCESS; one replica online; no active service warnings or criticals.
- Persistent volume: 500 MB, mounted at `/app/storage`.
- Railway runtime logs from 2026-12-23 show the original `sendPhoto`/file-id path was rejected with `SelfDestructingPhoto` in the tested cases.
- A fresh RailQL read found **six** explicit `Telegram copyMessage also rejected view-once media` log entries across two deployments (11:20, 11:23, 11:29, 11:44, 11:47 and 11:53 UTC). This confirms that the extra server-side copy attempt did not save the tested media either.
- The 11:44–11:53 UTC window contained **five** `business reply media probe` events: three nested replies contained a `photo` object plus `has_protected_content`, and two contained text only with no media object. The three `.onesave` starts in that window match three failed fallback attempts.
- The photo objects exposed only ordinary Bot API metadata (`file_id`, `file_size`, `file_unique_id`, `height`, `width`). No explicit `ttl_seconds` or stable View Once marker appeared in the logged fields. These logs prove only that a photo object can appear in some reply updates. They do **not** prove those photos were downloadable or that Telegram permits copying them. The `has_protected_content` flag alone is not a View Once discriminator.
- The dispatcher currently logs `command.onesave status=started`; the handler does not write a terminal audit status, so the absence of a later `success` entry is an observability gap, not by itself proof of a crash.

A pre-existing Railway patch also contains a staged creation for a service named `courageous-elegance`. It is not part of the running bot and must not be committed as part of this investigation without a separate review.

## Recommended next steps

1. Keep the main production integration on Telegram Business / Bot API. Do not add a user-account MTProto session to a public multi-user product: its session is account-wide authority and creates a major credential-compromise risk.
2. Keep the existing diagnostic limited to field names and media type. Do not log file IDs, message content, media bytes, phone numbers, session material or user identifiers.
3. Use a controlled test account and test-only media to determine what Telegram actually includes in the reply update. Record separately: ordinary photo reply, protected ordinary photo reply, and View Once reply-before-open. The last case must not be inferred from `has_protected_content`.
4. Add focused unit tests for `extract_media` and `.onesave` across photo, video, round video, voice, audio and document; include Telegram rejection and ordinary-media success cases.
5. Remove the now-proven-useless `copyMessage` fallback after those regression tests pass: keep the first supported send attempt, report Telegram's explicit denial, and do not make a second request after the server has classified the media as self-destructing.
6. Add terminal audit outcomes for `.onesave` (`saved`, `no_media`, `protected`, `telegram_rejected`) without logging raw API error text, file IDs, or message contents.
7. Continue improving the parts that are fully supported: ordinary media capture, retry queue, file-size handling, retention, archive exports, per-chat controls, status visibility, and consent/retention disclosures.
8. Never commit the staged Railway service creation as part of this code work. Test source changes in an isolated branch and sandbox; deploy only a reviewed change.

## Public references

- Telegram Bot API: https://core.telegram.org/bots/api
- Telegram Business bot overview: https://core.telegram.org/bots/features#business-bots
- Telegram MTProto photo TTL schema: https://core.telegram.org/constructor/messageMediaPhoto
- Telegram MTProto document TTL schema: https://core.telegram.org/constructor/messageMediaDocument
- Telegram client guidance for expiring and View Once media: https://core.telegram.org/api/views
- SaveContent: https://savecontent.app/view-once/
- Zorge: https://zorgebot.com/en/telegram-view-once/
- Amber: https://getamber.me/en
- Vestige source: https://github.com/manch1915/vestige-bot
- Vaulty source: https://github.com/makkaX2/Vaulty
- AZiPA source: https://github.com/AZiPA/telegram-chat-automation
- tgsave source: https://github.com/VPNmAsteRR/tgsave
