"""Permission checks for group chats."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatMemberAdministrator, ChatMemberOwner, ChatMemberRestricted, Message

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MemberRights:
    is_member: bool
    is_admin: bool
    is_owner: bool
    can_restrict: bool
    status: str


async def get_member_rights(bot: Bot, chat_id: int, user_id: int) -> MemberRights:
    member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
    status = member.status
    is_owner = isinstance(member, ChatMemberOwner)
    is_admin = is_owner or isinstance(member, ChatMemberAdministrator)
    can_restrict = is_owner or (isinstance(member, ChatMemberAdministrator) and bool(member.can_restrict_members))
    is_member = status not in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED) and not (
        isinstance(member, ChatMemberRestricted) and not member.is_member
    )
    return MemberRights(is_member, is_admin, is_owner, can_restrict, str(status))


def is_anonymous_admin(message: Message) -> bool:
    """Messages from anonymous group admins are sent on behalf of the group itself."""
    return message.sender_chat is not None and message.sender_chat.id == message.chat.id


async def caller_is_admin(bot: Bot, message: Message, need_restrict: bool = False) -> bool:
    if is_anonymous_admin(message):
        # Only administrators can post anonymously; their individual rights are hidden.
        return True
    if message.from_user is None:
        return False
    try:
        rights = await get_member_rights(bot, message.chat.id, message.from_user.id)
    except TelegramAPIError:
        logger.warning("get_chat_member failed for chat %s", message.chat.id, exc_info=True)
        return False
    return rights.can_restrict if need_restrict else rights.is_admin
