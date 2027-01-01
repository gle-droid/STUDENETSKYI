"""Service container: builds every service once and wires dependencies explicitly."""

from __future__ import annotations

from dataclasses import dataclass

from aiogram import Bot

from app.commands.dispatcher import CommandDispatcher
from app.commands.registry import CommandRegistry
from app.config import Settings
from app.database.database import Database
from app.database.models import User
from app.i18n import count, t
from app.services.admin_stats import AdminStats
from app.services.afk_service import AfkService
from app.services.ai_service import AIService
from app.services.anim_service import AnimService
from app.services.antidelete_service import AntideleteService
from app.services.archive_service import ArchiveService
from app.services.audit import AuditLog
from app.services.auto_answers import AutoAnswers
from app.services.bull_service import BullService
from app.services.burn_service import BurnService
from app.services.business_service import BusinessService
from app.services.channel_gate import ChannelGate
from app.services.chat_modes import ChatModes
from app.services.clips import ClipMaker
from app.services.context_cache import ContextCache
from app.services.disk import Disk
from app.services.echo_service import EchoService
from app.services.feature_switch import FeatureSwitch
from app.services.geo_service import GeoService
from app.services.ghost_service import GhostService
from app.services.growth_service import GrowthService
from app.services.keyword_service import KeywordService
from app.services.maintenance import MaintenanceService
from app.services.meme_mode import AutoMemeService
from app.services.meme_source import MemeSource
from app.services.message_store import MessageStore
from app.services.mic_service import MicService
from app.services.moderation_service import ModerationService
from app.services.nodelete_service import NoDeleteService
from app.services.payment_restore import PaymentRestore
from app.services.pikmi_service import PikmiService
from app.services.privacy_service import PrivacyService, RetentionService
from app.services.pro_service import ProService
from app.services.promo_service import PromoNews
from app.services.recap_service import RecapService
from app.services.rhyme_service import RhymeMode
from app.services.roast_mode import AutoRoastService
from app.services.roast_service import RoastService
from app.services.role_mode import RoleMode
from app.services.say_service import SayService
from app.services.settings_service import MAX_CATCH_CHATS, SettingsService
from app.services.sokrat_service import SokratService
from app.services.sound_service import SoundService
from app.services.spam_service import SpamService
from app.services.task_manager import TaskManager
from app.services.twin_mode import TwinMode
from app.services.typing_service import TypingService
from app.services.update_order import MessageOrder
from app.services.user_service import UserService
from app.services.warn_service import WarnCounter
from app.ui.banners import BannerStore
from app.ui.icons import IconStore
from app.ui.screen import ScreenPresenter
from app.utils.crypto import SecretBox


@dataclass
class Services:
    config: Settings
    db: Database
    bot: Bot
    registry: CommandRegistry
    secrets: SecretBox
    audit: AuditLog
    users: UserService
    settings: SettingsService
    pro: ProService
    promo: PromoNews
    channel: ChannelGate
    growth: GrowthService
    ghost: GhostService
    burn: BurnService
    afk: AfkService
    keywords: KeywordService
    recap: RecapService
    rhyme_mode: RhymeMode
    role_mode: RoleMode
    twin_mode: TwinMode
    sound: SoundService
    say: SayService
    mic: MicService
    geo: GeoService
    business: BusinessService
    modes: ChatModes
    switch: FeatureSwitch
    context_cache: ContextCache
    auto_answers: AutoAnswers
    ai: AIService
    tasks: TaskManager
    spam: SpamService
    anim: AnimService
    typing: TypingService
    echo: EchoService
    nodelete: NoDeleteService
    pikmi: PikmiService
    warn: WarnCounter
    sokrat: SokratService
    roast: RoastService
    roast_mode: AutoRoastService
    meme_mode: AutoMemeService
    bull: BullService
    store: MessageStore
    order: MessageOrder
    antidelete: AntideleteService
    archive: ArchiveService
    moderation: ModerationService
    privacy: PrivacyService
    retention: RetentionService
    maintenance: MaintenanceService
    payment_restore: PaymentRestore
    admin_stats: AdminStats
    dispatcher: CommandDispatcher
    banners: BannerStore
    icons: IconStore
    ui: ScreenPresenter

    async def pro_needed(self, user_id: int, lang: str) -> str:
        """Why nothing works for this person: the trial is over, or has not begun because the bot is not connected."""
        if await self.pro.trial_waits(user_id):
            return t(lang, "pro.trial_waits", days=count(lang, "day", self.config.pro_trial_days))
        return t(lang, "pro.required", price=self.config.pro_price_stars)

    async def antidelete_offered(self, user: User) -> bool:
        """Whether to show the button of anti-delete: it is off, and would work (the bot is paid)."""
        return not (await self.settings.prefs(user.id)).antidelete_any and await self._paid(user)

    async def catch_deleted(self, user: User, on: bool, chat_id: int | None = None) -> bool:
        """Switch anti-delete for one chat or, without `chat_id`, for all. False: not switched on, without Pro it would catch nothing.

        On in one chat means "not everywhere"; off in one chat while it is on everywhere switches it off everywhere.
        """
        if on:
            if not await self._paid(user):
                return False
            await self.switch.set(user.id, "antidelete", True)
        if chat_id is None:
            await self.settings.set_many(user.id, {"antidelete.enabled": on, "antidelete.chats": []})
        else:

            def change(chats: list[str]) -> list[str]:
                rest = [chat for chat in chats if chat != str(chat_id)]
                return [*rest, str(chat_id)][-MAX_CATCH_CHATS:] if on else rest

            await self.settings.change(user.id, "antidelete.chats", change)
            await self.settings.set(user.id, "antidelete.enabled", False)
        await self.audit.log(user.id, "antidelete", state=on, chat_id=chat_id)
        return True

    async def _paid(self, user: User) -> bool:
        return user.telegram_id in self.config.admin_ids or await self.pro.is_pro(user.id)

    async def close(self) -> None:
        await self.ui.shutdown()
        await self.sokrat.shutdown()
        await self.roast_mode.shutdown()
        await self.meme_mode.shutdown()
        await self.rhyme_mode.shutdown()
        await self.role_mode.shutdown()
        await self.twin_mode.shutdown()
        await self.burn.shutdown()
        await self.antidelete.shutdown()
        await self.tasks.shutdown()
        await self.recap.save()
        await self.store.stop_workers()
        await self.ai.close()
        await self.sound.close()
        await self.geo.close()


def build_services(config: Settings, db: Database, bot: Bot, registry: CommandRegistry) -> Services:
    secrets = SecretBox(config.encryption_key.get_secret_value() if config.encryption_key else None)
    audit = AuditLog(db)
    users = UserService(db)
    settings = SettingsService(db, config)
    modes = ChatModes(db, settings)
    cache = ContextCache()
    ai = AIService(db, config, secrets)
    channel = ChannelGate(bot, config)
    pro = ProService(settings, config, channel)
    ai.pro = pro
    growth = GrowthService(db, bot, settings, pro, config, audit)
    pro.on_trial = growth.on_trial
    tasks = TaskManager(db, config.max_active_tasks_per_user)
    disk = Disk(config.storage_dir, db)
    store = MessageStore(db, bot, config, disk)
    archive = ArchiveService(db, bot, store, config)
    business = BusinessService(db, bot, settings)

    async def connected(user_id: int) -> bool:
        return await business.active_for_user(user_id) is not None

    pro.connected = connected
    clips = ClipMaker(bot)
    recap = RecapService(bot, db, settings, business, pro, clips.slot)
    answers = AutoAnswers()
    nodelete = NoDeleteService(answers)
    sokrat = SokratService(bot, ai, modes, cache, config, audit, answers)
    roast_mode = AutoRoastService(bot, ai, modes, cache, config, audit, answers, settings)
    meme_mode = AutoMemeService(bot, ai, modes, cache, config, audit, answers, MemeSource(config.meme_subreddits))
    rhyme_mode = RhymeMode(bot, ai, modes, cache, config, audit, answers, settings=settings)
    role_mode = RoleMode(bot, ai, modes, cache, config, audit, answers)
    twin_mode = TwinMode(bot, ai, modes, cache, config, audit, answers, db=db)
    switch = FeatureSwitch(registry, settings, modes, tasks, (sokrat, roast_mode, meme_mode, rhyme_mode, role_mode, twin_mode), audit)
    banners = BannerStore()
    icons = IconStore()
    bot.session.middleware(icons.in_answers)
    services = Services(
        config=config,
        db=db,
        bot=bot,
        registry=registry,
        secrets=secrets,
        audit=audit,
        users=users,
        settings=settings,
        pro=pro,
        promo=PromoNews(settings, config),
        channel=channel,
        growth=growth,
        ghost=GhostService(bot, modes, business),
        burn=BurnService(bot, modes),
        afk=AfkService(bot, settings, users, answers, audit),
        keywords=KeywordService(settings, answers),
        recap=recap,
        rhyme_mode=rhyme_mode,
        role_mode=role_mode,
        twin_mode=twin_mode,
        sound=SoundService(bot, settings),
        say=SayService(clips),
        mic=MicService(clips),
        geo=GeoService(),
        business=business,
        modes=modes,
        switch=switch,
        context_cache=cache,
        ai=ai,
        tasks=tasks,
        spam=SpamService(bot, tasks, config, audit),
        anim=AnimService(bot, tasks, audit),
        typing=TypingService(bot, tasks, config, audit),
        auto_answers=answers,
        echo=EchoService(modes, answers),
        nodelete=nodelete,
        pikmi=PikmiService(),
        warn=WarnCounter(modes),
        sokrat=sokrat,
        roast=RoastService(ai, db, cache),
        roast_mode=roast_mode,
        meme_mode=meme_mode,
        bull=BullService(settings),
        store=store,
        order=MessageOrder(),
        antidelete=AntideleteService(bot, store, archive, audit),
        archive=archive,
        moderation=ModerationService(bot, db, audit),
        privacy=PrivacyService(db, config, users, store, tasks, settings, modes, switch, business, cache, audit, pro, recap, nodelete),
        retention=RetentionService(db, config, store, settings, archive, recap),
        maintenance=MaintenanceService(bot, db, config, disk),
        payment_restore=PaymentRestore(bot, db, pro, config),
        admin_stats=AdminStats(db, config.default_timezone),
        dispatcher=None,  # type: ignore[arg-type]  # set below (needs the container itself)
        banners=banners,
        icons=icons,
        ui=ScreenPresenter(bot, banners, icons),
    )
    services.dispatcher = CommandDispatcher(registry, services)
    return services
