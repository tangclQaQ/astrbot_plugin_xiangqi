"""中国象棋纯逻辑引擎和紧凑棋盘渲染。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

RED = "red"
BLACK = "black"

KIND_NAMES = {
    "R": "车",
    "H": "马",
    "E": "象",
    "A": "士",
    "K": "将",
    "C": "炮",
    "P": "卒",
}
PIECE_ALIASES = {
    "车": "R",
    "馬": "H",
    "马": "H",
    "相": "E",
    "象": "E",
    "仕": "A",
    "士": "A",
    "帅": "K",
    "帥": "K",
    "将": "K",
    "將": "K",
    "炮": "C",
    "砲": "C",
    "兵": "P",
    "卒": "P",
}


class Phase(str, Enum):
    LOBBY = "lobby"
    PLAYING = "playing"
    ENDED = "ended"


@dataclass(frozen=True)
class Outbound:
    kind: str
    target: str
    text: str
    mention: str = ""


def group_message(text: str, *, mention: str = "") -> Outbound:
    return Outbound("group", "", text, mention)


def board_message(text: str, *, mention: str = "") -> Outbound:
    return Outbound("board", "", text, mention)


@dataclass(frozen=True)
class Piece:
    color: str
    kind: str

    @property
    def label(self) -> str:
        if self.kind == "K":
            return "帅" if self.color == RED else "将"
        if self.kind == "A":
            return "仕" if self.color == RED else "士"
        if self.kind == "E":
            return "相" if self.color == RED else "象"
        if self.kind == "P":
            return "兵" if self.color == RED else "卒"
        return KIND_NAMES[self.kind]


@dataclass
class Player:
    user_id: str
    name: str
    color: str

    @property
    def title(self) -> str:
        return f"{'红方' if self.color == RED else '黑方'} {self.name}"


@dataclass
class GameSettings:
    allow_draw_offer: bool = True

    @classmethod
    def from_mapping(cls, raw: Any) -> GameSettings:
        try:
            allow = bool(raw.get("allow_draw_offer", True))
        except (AttributeError, TypeError):
            allow = True
        return cls(allow_draw_offer=allow)


def safe_text(value: Any, limit: int = 30) -> str:
    text = " ".join(str(value or "").replace("\x00", "").split())
    text = text.replace("[CQ:", "［CQ：").replace("@全体成员", "@ 全体成员")
    return text[:limit]


@dataclass
class XiangqiGame:
    group_id: str
    creator_id: str = ""
    settings: GameSettings = field(default_factory=GameSettings)
    phase: Phase = Phase.LOBBY
    board: list[list[Piece | None]] = field(default_factory=list)
    players: dict[str, Player] = field(default_factory=dict)
    join_order: list[str] = field(default_factory=list)
    turn: str = RED
    winner: str = ""
    move_number: int = 1
    draw_offer_by: str = ""

    def __post_init__(self) -> None:
        if not self.board:
            self.board = self._initial_board()

    @staticmethod
    def _initial_board() -> list[list[Piece | None]]:
        board: list[list[Piece | None]] = [[None for _ in range(9)] for _ in range(10)]
        back = ["R", "H", "E", "A", "K", "A", "E", "H", "R"]
        for x, kind in enumerate(back):
            board[0][x] = Piece(BLACK, kind)
            board[9][x] = Piece(RED, kind)
        board[2][1] = Piece(BLACK, "C")
        board[2][7] = Piece(BLACK, "C")
        board[7][1] = Piece(RED, "C")
        board[7][7] = Piece(RED, "C")
        for x in (0, 2, 4, 6, 8):
            board[3][x] = Piece(BLACK, "P")
            board[6][x] = Piece(RED, "P")
        return board

    @property
    def finished(self) -> bool:
        return self.phase is Phase.ENDED

    def player(self, user_id: Any) -> Player | None:
        return self.players.get(str(user_id))

    def add_player(self, user_id: Any, name: Any) -> list[Outbound]:
        if self.phase is not Phase.LOBBY:
            return [group_message("棋局已经开始，不能再加入。")]
        uid = str(user_id)
        if uid in self.players:
            return [group_message(f"{self.players[uid].name} 已经在棋局中。")]
        if len(self.players) >= 2:
            return [group_message("象棋固定两人，房间已满。")]
        color = RED if not self.join_order else BLACK
        self.players[uid] = Player(
            uid, safe_text(name, 20) or ("红方" if color == RED else "黑方"), color
        )
        self.join_order.append(uid)
        player = self.players[uid]
        out = [group_message(f"{player.title} 加入象棋，当前 {len(self.players)}/2。")]
        if len(self.players) == 2:
            self.phase = Phase.PLAYING
            self.turn = RED
            out.append(group_message("【象棋开始】红方先走。"))
            out.append(
                board_message(
                    self.board_text(),
                    mention=self._player_id_by_color(RED),
                )
            )
        return out

    def remove_player(self, user_id: Any) -> list[Outbound]:
        if self.phase is not Phase.LOBBY:
            return [group_message("棋局已经开始，不能退出；可以发送「认输」。")]
        uid = str(user_id)
        player = self.players.pop(uid, None)
        if not player:
            return [group_message("你还没有加入象棋。")]
        self.join_order.remove(uid)
        # 保留剩余玩家的阵营；房间重新满员时按空位补色。
        if self.players and not any(p.color == RED for p in self.players.values()):
            next(iter(self.players.values())).color = RED
        return [group_message(f"{player.name} 已退出象棋，当前 {len(self.players)}/2。")]

    def _by_seat(self, x: int, y: int) -> Piece | None:
        if 0 <= x < 9 and 0 <= y < 10:
            return self.board[y][x]
        return None

    def board_text(self, *, heading: str = "") -> str:
        border = "┌" + "─" * 20 + "┐"
        footer = "└" + "─" * 20 + "┘"
        rows = [border, "│列  1 2 3 4 5 6 7 8 9│"]
        for y, row in enumerate(self.board):
            cells = " ".join(piece.label if piece else "·" for piece in row)
            row_label = str(y + 1)
            rows.append(f"│{row_label:>2} {cells}│")
        rows.append(footer)
        suffix = f"\n轮到 {self.turn_name}{'（被将军）' if self.is_in_check(self.turn) else ''}"
        header = heading.strip() or f"【象棋】第{self.move_number}回合"
        return header + "\n" + "\n".join(rows) + suffix

    @property
    def turn_name(self) -> str:
        for player in self.players.values():
            if player.color == self.turn:
                return player.title
        return "红方" if self.turn == RED else "黑方"

    def _find_king(self, color: str) -> tuple[int, int] | None:
        for y, row in enumerate(self.board):
            for x, piece in enumerate(row):
                if piece and piece.color == color and piece.kind == "K":
                    return x, y
        return None

    def _kings_facing(self, board: list[list[Piece | None]] | None = None) -> bool:
        grid = board or self.board
        red = black = None
        for y, row in enumerate(grid):
            for x, piece in enumerate(row):
                if piece and piece.kind == "K":
                    if piece.color == RED:
                        red = (x, y)
                    else:
                        black = (x, y)
        if not red or not black or red[0] != black[0]:
            return False
        x = red[0]
        low, high = sorted((red[1], black[1]))
        return all(grid[y][x] is None for y in range(low + 1, high))

    def _pseudo_moves(
        self, x: int, y: int, board: list[list[Piece | None]] | None = None
    ) -> list[tuple[int, int]]:
        grid = board or self.board
        piece = grid[y][x]
        if not piece:
            return []
        color = piece.color
        moves: list[tuple[int, int]] = []

        def can_land(nx: int, ny: int) -> bool:
            if not (0 <= nx < 9 and 0 <= ny < 10):
                return False
            target = grid[ny][nx]
            return target is None or target.color != color

        if piece.kind == "R":
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                while 0 <= nx < 9 and 0 <= ny < 10:
                    target = grid[ny][nx]
                    if target is None:
                        moves.append((nx, ny))
                    else:
                        if target.color != color:
                            moves.append((nx, ny))
                        break
                    nx += dx
                    ny += dy
        elif piece.kind == "C":
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                screen = False
                while 0 <= nx < 9 and 0 <= ny < 10:
                    target = grid[ny][nx]
                    if target is None:
                        if not screen:
                            moves.append((nx, ny))
                    elif not screen:
                        screen = True
                    else:
                        if target.color != color:
                            moves.append((nx, ny))
                        break
                    nx += dx
                    ny += dy
        elif piece.kind == "H":
            for dx, dy, lx, ly in (
                (1, 2, 0, 1),
                (-1, 2, 0, 1),
                (1, -2, 0, -1),
                (-1, -2, 0, -1),
                (2, 1, 1, 0),
                (2, -1, 1, 0),
                (-2, 1, -1, 0),
                (-2, -1, -1, 0),
            ):
                if (
                    0 <= y + ly < 10
                    and 0 <= x + lx < 9
                    and grid[y + ly][x + lx] is None
                    and can_land(x + dx, y + dy)
                ):
                    moves.append((x + dx, y + dy))
        elif piece.kind == "E":
            for dx, dy in ((2, 2), (2, -2), (-2, 2), (-2, -2)):
                nx, ny = x + dx, y + dy
                if not can_land(nx, ny):
                    continue
                if (color == RED and ny < 5) or (color == BLACK and ny > 4):
                    continue
                if grid[y + dy // 2][x + dx // 2] is None:
                    moves.append((nx, ny))
        elif piece.kind == "A":
            for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                nx, ny = x + dx, y + dy
                in_palace = (
                    3 <= nx <= 5 and 7 <= ny <= 9 if color == RED else 3 <= nx <= 5 and 0 <= ny <= 2
                )
                if in_palace and can_land(nx, ny):
                    moves.append((nx, ny))
        elif piece.kind == "K":
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                in_palace = (
                    3 <= nx <= 5 and 7 <= ny <= 9 if color == RED else 3 <= nx <= 5 and 0 <= ny <= 2
                )
                if in_palace and can_land(nx, ny):
                    moves.append((nx, ny))
        elif piece.kind == "P":
            forward = -1 if color == RED else 1
            if can_land(x, y + forward):
                moves.append((x, y + forward))
            crossed = y <= 4 if color == RED else y >= 5
            if crossed:
                for dx in (-1, 1):
                    if can_land(x + dx, y):
                        moves.append((x + dx, y))
        return moves

    @staticmethod
    def _copy_board(board: list[list[Piece | None]]) -> list[list[Piece | None]]:
        return [list(row) for row in board]

    def is_in_check(self, color: str, board: list[list[Piece | None]] | None = None) -> bool:
        grid = board or self.board
        king = None
        enemy = BLACK if color == RED else RED
        for y, row in enumerate(grid):
            for x, piece in enumerate(row):
                if piece and piece.color == color and piece.kind == "K":
                    king = (x, y)
                    break
        if not king:
            return True
        if self._kings_facing(grid):
            return True
        for y, row in enumerate(grid):
            for x, piece in enumerate(row):
                if piece and piece.color == enemy and king in self._pseudo_moves(x, y, grid):
                    return True
        return False

    def _apply_board(
        self, board: list[list[Piece | None]], start: tuple[int, int], end: tuple[int, int]
    ) -> tuple[Piece | None, Piece | None]:
        sx, sy = start
        ex, ey = end
        moving = board[sy][sx]
        captured = board[ey][ex]
        board[ey][ex] = moving
        board[sy][sx] = None
        return moving, captured

    def legal_moves(self, user_id: Any) -> list[tuple[tuple[int, int], tuple[int, int]]]:
        player = self.player(user_id)
        if not player or self.phase is not Phase.PLAYING or player.color != self.turn:
            return []
        result = []
        for y, row in enumerate(self.board):
            for x, piece in enumerate(row):
                if not piece or piece.color != player.color:
                    continue
                for nx, ny in self._pseudo_moves(x, y):
                    result.append(((x, y), (nx, ny)))
        return result

    def _has_any_legal_move(self, color: str) -> bool:
        for uid, player in self.players.items():
            if player.color == color:
                old_turn = self.turn
                self.turn = color
                moves = self.legal_moves(uid)
                self.turn = old_turn
                if moves:
                    return True
        return False

    def move(self, user_id: Any, command: str) -> list[Outbound]:
        if self.phase is not Phase.PLAYING:
            return [group_message("当前没有进行中的象棋棋局。")]
        player = self.player(user_id)
        if not player or player.color != self.turn:
            return [group_message("还没有轮到你走棋。")]
        parsed = self.parse_move(user_id, command)
        if isinstance(parsed, str):
            return [group_message(parsed, mention=player.user_id)]
        start, end = parsed
        moving = self.board[start[1]][start[0]]
        captured = self.board[end[1]][end[0]]
        if not moving:
            return [group_message("起点没有棋子。", mention=player.user_id)]
        if end not in self._pseudo_moves(start[0], start[1]):
            return [group_message("该棋子不能这样走。", mention=player.user_id)]
        self._apply_board(self.board, start, end)

        notation = command.split()[-1]
        out = [
            group_message(
                f"{player.title}：{notation}"
                + (f"，吃掉{self._enemy_label(captured)}" if captured else "")
            )
        ]
        if captured and captured.kind == "K":
            return out + self._finish(player.color, "将帅被吃")

        self._switch_turn()
        opponent_color = self.turn
        checked = self.is_in_check(opponent_color)
        if not self._has_any_legal_move(opponent_color):
            return out + self._finish(
                player.color,
                "将军绝杀" if checked else "困毙",
            )
        self.move_number += 1
        heading = "【象棋】"
        if checked:
            heading += "将军！"
        out.append(
            board_message(
                self.board_text(heading=heading),
                mention=self._player_id_by_color(self.turn),
            )
        )
        return out

    def _enemy_label(self, piece: Piece | None) -> str:
        return piece.label if piece else "棋子"

    def _player_id_by_color(self, color: str) -> str:
        for uid, player in self.players.items():
            if player.color == color:
                return uid
        return ""

    def _switch_turn(self) -> None:
        self.turn = BLACK if self.turn == RED else RED

    def _finish(self, winner_color: str, reason: str) -> list[Outbound]:
        if self.phase is Phase.ENDED:
            return []
        self.phase = Phase.ENDED
        self.winner = winner_color
        winner = self.players.get(self._player_id_by_color(winner_color))
        title = winner.title if winner else ("红方" if winner_color == RED else "黑方")
        return [
            group_message(f"【象棋结束】{title}获胜，原因：{reason}。"),
            board_message(self.board_text(heading="终局棋盘")),
        ]

    def resign(self, user_id: Any) -> list[Outbound]:
        player = self.player(user_id)
        if not player or self.phase is not Phase.PLAYING:
            return [group_message("当前不能认输。")]
        winner = BLACK if player.color == RED else RED
        return self._finish(winner, f"{player.title}认输")

    def offer_draw(self, user_id: Any) -> list[Outbound]:
        player = self.player(user_id)
        if not player or self.phase is not Phase.PLAYING:
            return [group_message("当前不能发起和棋。")]
        if not self.settings.allow_draw_offer:
            return [group_message("当前未开启和棋功能。")]
        if self.draw_offer_by == player.user_id:
            return [group_message("你已经发起过和棋，等待对手确认。")]
        opponent = next(p for p in self.players.values() if p.color != player.color)
        self.draw_offer_by = player.user_id
        return [
            group_message(
                f"{player.title} 发起和棋，对手发送「同意和棋」或「拒绝和棋」。",
                mention=opponent.user_id,
            )
        ]

    def answer_draw(self, user_id: Any, accept: bool) -> list[Outbound]:
        player = self.player(user_id)
        if not player or not self.draw_offer_by or player.user_id == self.draw_offer_by:
            return [group_message("当前没有等待你处理的和棋请求。")]
        self.draw_offer_by = ""
        if accept:
            self.phase = Phase.ENDED
            self.winner = "draw"
            return [group_message("双方和棋。")]
        return [
            group_message(
                f"{player.title} 拒绝和棋，棋局继续。",
                mention=self._player_id_by_color(self.turn),
            )
        ]

    def status_text(self) -> str:
        if self.phase is Phase.LOBBY:
            names = "、".join(p.title for p in self.players.values()) or "暂无"
            return f"【象棋大厅】{len(self.players)}/2\n{names}"
        if self.phase is Phase.ENDED:
            return f"【象棋】棋局已结束：{self.winner}"
        return self.board_text()

    def parse_move(
        self, user_id: Any, command: str
    ) -> tuple[tuple[int, int], tuple[int, int]] | str:
        text = " ".join(str(command or "").strip().split())
        if not text:
            return "请用「车2进3」或「马3进4」走棋。"
        coordinate = re.fullmatch(r"([1-9]),(10|[1-9])-([1-9]),(10|[1-9])", text)
        if coordinate:
            start = (int(coordinate.group(1)) - 1, int(coordinate.group(2)) - 1)
            end = (int(coordinate.group(3)) - 1, int(coordinate.group(4)) - 1)
            return start, end

        match = re.fullmatch(
            r"(前|后)?([车马炮相象仕士帅将兵卒])([1-9])(平|进|退)([1-9])",
            text,
        )
        if not match:
            return "无法识别走法，请使用「车2进3」「马3进4」或坐标「3,10-3,7」。"
        prefix, name, from_col, action, value = match.groups()
        player = self.players.get(str(user_id))
        if not player:
            return "你不是本局玩家。"
        kind = PIECE_ALIASES[name]
        x = int(from_col) - 1
        candidates = [
            (x, y)
            for y in range(10)
            if (piece := self.board[y][x]) and piece.color == player.color and piece.kind == kind
        ]
        if not candidates:
            return f"第{from_col}列没有你的{name}。"
        if prefix:
            candidates.sort(key=lambda pos: pos[1], reverse=player.color == BLACK)
            start = candidates[0] if prefix == "前" else candidates[-1]
        elif len(candidates) == 1:
            start = candidates[0]
        else:
            return f"第{from_col}列有多个{name}，请加「前」或「后」，或使用坐标写法。"
        legal = self.legal_moves(user_id)
        starts_and_ends = [move for move in legal if move[0] == start]
        targets = [end for _, end in starts_and_ends]
        target_value = int(value)
        if action == "平":
            exact = [end for end in targets if end[0] == target_value - 1 and end[1] == start[1]]
            if exact:
                return start, exact[0]
            # 兼容用户习惯：马/士/象的“平N”按目标列理解。
            by_col = [end for end in targets if end[0] == target_value - 1]
            if by_col:
                forward = -1 if player.color == RED else 1
                preferred = [end for end in by_col if (end[1] - start[1]) * forward > 0]
                if len(preferred) == 1:
                    return start, preferred[0]
                if len(by_col) == 1:
                    return start, by_col[0]
            return f"{name}{from_col}平{value}不是当前合法落点。"
        forward = -1 if player.color == RED else 1
        sign = forward if action == "进" else -forward
        if kind in {"H", "E", "A"}:
            possible = [end for end in targets if end[0] == target_value - 1]
            directed = [end for end in possible if (end[1] - start[1]) * sign > 0]
            if len(directed) == 1:
                return start, directed[0]
            if len(directed) > 1:
                return f"{action}{value}有多个合法落点，请改用坐标写法。"
            return f"{name}{from_col}{action}{value}不是当前合法落点。"
        distance = target_value
        end = (start[0], start[1] + sign * distance)
        if end not in targets:
            return f"{name}{from_col}{action}{value}不是当前合法走法。"
        return start, end

    def abort(self) -> list[Outbound]:
        if self.phase is Phase.ENDED:
            return []
        self.phase = Phase.ENDED
        self.winner = "aborted"
        return [group_message("象棋棋局已取消。")]
