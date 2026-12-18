"""AstrBot 双人 QQ 群中国象棋插件入口。"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .engine import GameSettings, Outbound, Phase, XiangqiGame
from .renderer import render_board

LOG_TAG = "[象棋]"
SEND_TIMEOUT_MS = 30_000

HELP_TEXT = """【中国象棋】
开始象棋 / 加入象棋 / 退出象棋 / 取消象棋
直接发送：车2进3 / 马3进4 / 马3平4
坐标备用：3,10-3,7（列,行）
棋盘 / 象棋状态 / 认输 / 和棋
同意和棋 / 拒绝和棋
棋盘以图片发送，不会因手机字体或自动换行而错位。"""


@dataclass
class GameSession:
    game: XiangqiGame
    bot: Any = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class XiangqiPlugin(Star):
    def __init__(self, context: Context, config: Any) -> None:
        super().__init__(context)
        self.context = context
        self.settings = GameSettings.from_mapping(config)
        self.sessions: dict[str, GameSession] = {}

    async def _maybe_send(self, bot: Any, method_name: str, action_name: str, **kwargs: Any) -> Any:
        method = getattr(bot, method_name, None)
        if callable(method):
            result = method(**kwargs)
            return await result if hasattr(result, "__await__") else result
        action = getattr(bot, "call_action", None)
        if callable(action):
            return await action(action_name, **kwargs)
        raise RuntimeError(f"机器人连接不支持 {action_name}")

    @staticmethod
    def _raise_failure(response: Any) -> None:
        if not isinstance(response, dict):
            return
        status = str(response.get("status") or response.get("retcode") or "").lower()
        if status in {"failed", "error"} or str(response.get("retcode")) not in {"0", "None"}:
            raise RuntimeError(str(response.get("message") or response.get("wording") or response))

    async def _send_group(self, bot: Any, group_id: str, text: str, *, mention: str = "") -> None:
        segment = [{"type": "text", "data": {"text": text}}]
        if mention:
            segment.append({"type": "at", "data": {"qq": str(mention)}})
        response = await self._maybe_send(
            bot,
            "send_group_msg",
            "send_group_msg",
            group_id=int(group_id),
            message=segment,
            timeout=SEND_TIMEOUT_MS,
        )
        self._raise_failure(response)

    async def _send_board(
        self,
        bot: Any,
        game: XiangqiGame,
        fallback_text: str,
        *,
        mention: str = "",
    ) -> None:
        try:
            image = await asyncio.to_thread(render_board, game)
            segment = [
                {
                    "type": "image",
                    "data": {"file": "base64://" + base64.b64encode(image).decode("ascii")},
                }
            ]
            if mention:
                segment.append({"type": "at", "data": {"qq": str(mention)}})
            response = await self._maybe_send(
                bot,
                "send_group_msg",
                "send_group_msg",
                group_id=int(game.group_id),
                message=segment,
                timeout=SEND_TIMEOUT_MS,
            )
            self._raise_failure(response)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"{LOG_TAG} 棋盘图片生成或发送失败，回退文字棋盘：{exc}")
            await self._send_group(bot, game.group_id, fallback_text, mention=mention)

    async def _execute(
        self, session: GameSession, outputs: list[Outbound], event: AstrMessageEvent
    ) -> None:
        bot = session.bot or event.bot
        session.bot = bot
        for item in outputs:
            try:
                if item.kind == "board":
                    await self._send_board(
                        bot,
                        session.game,
                        item.text,
                        mention=item.mention,
                    )
                else:
                    await self._send_group(
                        bot,
                        session.game.group_id,
                        item.text,
                        mention=item.mention,
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"{LOG_TAG} 群 {session.game.group_id} 发送失败：{exc}")
        group_id = session.game.group_id
        if session.game.finished:
            self.sessions.pop(group_id, None)

    @staticmethod
    def _command_and_rest(event: AstrMessageEvent) -> tuple[str, str]:
        text = (getattr(event, "message_str", "") or "").strip().lstrip("/")
        command, _, rest = text.partition(" ")
        return command.strip(), rest.strip()

    def _session(self, group_id: str) -> GameSession | None:
        return self.sessions.get(str(group_id))

    async def _event_is_admin(self, event: AstrMessageEvent, group_id: str) -> bool:
        raw = getattr(event.message_obj, "raw_message", None)
        sender = raw.get("sender") if isinstance(raw, dict) else getattr(raw, "sender", None)
        if isinstance(sender, dict):
            role = str(sender.get("role") or "").lower()
            if role in {"owner", "admin"}:
                return True
        try:
            info = await self._maybe_send(
                event.bot,
                "get_group_member_info",
                "get_group_member_info",
                group_id=int(group_id),
                user_id=int(event.get_sender_id()),
                no_cache=True,
            )
            data = info.get("data", info) if isinstance(info, dict) else {}
            return str((data or {}).get("role") or "").lower() in {"owner", "admin"}
        except Exception:  # noqa: BLE001
            return False

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("开始象棋")
    async def start_game(self, event: AstrMessageEvent):
        group_id = str(event.get_group_id())
        if self._session(group_id):
            event.set_result(event.plain_result("本群已经有一局象棋。"))
            return
        game = XiangqiGame(
            group_id,
            creator_id=str(event.get_sender_id()),
            settings=self.settings,
        )
        self.sessions[group_id] = GameSession(game=game, bot=event.bot)
        await self._send_group(
            event.bot,
            group_id,
            "【象棋报名】固定两人局。红方先手，发送「加入象棋」报名。",
        )

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("加入象棋")
    async def join_game(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群还没有象棋房间。"))
            return
        async with session.lock:
            await self._execute(
                session,
                session.game.add_player(
                    event.get_sender_id(),
                    event.get_sender_name(),
                ),
                event,
            )

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("退出象棋")
    async def leave_game(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        async with session.lock:
            await self._execute(session, session.game.remove_player(event.get_sender_id()), event)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("取消象棋")
    async def cancel_game(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        uid = str(event.get_sender_id())
        if uid != session.game.creator_id and not await self._event_is_admin(
            event, session.game.group_id
        ):
            event.set_result(event.plain_result("只有开房者或群管理员可以取消。"))
            return
        async with session.lock:
            await self._execute(session, session.game.abort(), event)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("棋盘", alias={"象棋棋盘"})
    async def show_board(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        await self._send_board(
            event.bot,
            session.game,
            session.game.board_text(),
            mention=(
                session.game._player_id_by_color(session.game.turn)
                if session.game.phase is Phase.PLAYING
                else ""
            ),
        )

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("象棋状态")
    async def game_status(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        await self._send_group(
            event.bot,
            session.game.group_id,
            session.game.status_text(),
        )

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("走", alias={"走棋"})
    async def make_move(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        _, rest = self._command_and_rest(event)
        async with session.lock:
            await self._execute(session, session.game.move(event.get_sender_id(), rest), event)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("认输")
    async def resign(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        async with session.lock:
            await self._execute(session, session.game.resign(event.get_sender_id()), event)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("和棋")
    async def offer_draw(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        async with session.lock:
            await self._execute(session, session.game.offer_draw(event.get_sender_id()), event)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("同意和棋")
    async def accept_draw(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        async with session.lock:
            await self._execute(
                session,
                session.game.answer_draw(event.get_sender_id(), True),
                event,
            )

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("拒绝和棋")
    async def reject_draw(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            event.set_result(event.plain_result("本群当前没有象棋。"))
            return
        async with session.lock:
            await self._execute(
                session,
                session.game.answer_draw(event.get_sender_id(), False),
                event,
            )

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.command("象棋帮助", alias={"象棋玩法"})
    async def help_command(self, event: AstrMessageEvent):
        event.set_result(event.plain_result(HELP_TEXT))

    @staticmethod
    def _has_explicit_wake(event: AstrMessageEvent) -> bool:
        if event.get_extra("_consumed_wake_prefix"):
            return True
        self_id = str(event.get_self_id())
        for message in event.get_messages():
            name = type(message).__name__
            if name == "AtAll":
                return True
            if name == "At" and str(getattr(message, "qq", "")) == self_id:
                return True
            if name == "Reply" and str(getattr(message, "sender_id", "")) == self_id:
                return True
        return False

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.regex(
        r"^(?:开始象棋|加入象棋|退出象棋|取消象棋|棋盘|象棋棋盘|象棋状态|"
        r"认输|和棋|同意和棋|拒绝和棋|象棋帮助|象棋玩法)$",
        priority=-100,
    )
    async def bare_command(self, event: AstrMessageEvent):
        if self._has_explicit_wake(event):
            return
        command, _ = self._command_and_rest(event)
        handlers = {
            "开始象棋": self.start_game,
            "加入象棋": self.join_game,
            "退出象棋": self.leave_game,
            "取消象棋": self.cancel_game,
            "棋盘": self.show_board,
            "象棋棋盘": self.show_board,
            "象棋状态": self.game_status,
            "认输": self.resign,
            "和棋": self.offer_draw,
            "同意和棋": self.accept_draw,
            "拒绝和棋": self.reject_draw,
            "象棋帮助": self.help_command,
            "象棋玩法": self.help_command,
        }
        handler = handlers.get(command)
        if handler:
            await handler(event)
            event.should_call_llm(False)

    @filter.platform_adapter_type(filter.PlatformAdapterType.AIOCQHTTP)
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    @filter.regex(
        r"^/?(?:(?:前|后)?[车马炮相象仕士帅将兵卒][1-9](?:平|进|退)[1-9]|"
        r"[1-9],(?:10|[1-9])-[1-9],(?:10|[1-9]))$",
        priority=-90,
    )
    async def direct_move(self, event: AstrMessageEvent):
        session = self._session(str(event.get_group_id()))
        if not session:
            return
        text = (getattr(event, "message_str", "") or "").strip().lstrip("/")
        async with session.lock:
            await self._execute(session, session.game.move(event.get_sender_id(), text), event)
        event.stop_event()
