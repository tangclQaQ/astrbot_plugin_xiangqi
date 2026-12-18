from __future__ import annotations

from io import BytesIO

from astrbot_plugin_xiangqi.engine import BLACK, RED, Phase, Piece, XiangqiGame
from astrbot_plugin_xiangqi.renderer import render_board
from PIL import Image


def make_game() -> XiangqiGame:
    game = XiangqiGame("10001", creator_id="r")
    game.add_player("r", "红方玩家")
    game.add_player("b", "黑方玩家")
    assert game.phase is Phase.PLAYING
    return game


def test_initial_board_border_and_mobile_line_width() -> None:
    game = make_game()
    board = game.board_text()
    lines = board.splitlines()
    framed = lines[1 : 1 + 12]
    assert all(len(line) == 22 for line in framed)
    assert all(len(line) <= 30 for line in lines)
    assert "车 马 象 士 将 士 象 马 车" in board
    assert "车 马 相 仕 帅 仕 相 马 车" in board


def test_rendered_board_is_fixed_image_without_text_wrapping() -> None:
    game = make_game()
    data = render_board(game)
    image = Image.open(BytesIO(data))
    assert image.size == (620, 720)
    assert image.format == "PNG"
    assert len(data) < 250_000


def test_standard_horse_and_rook_notation() -> None:
    game = make_game()
    outputs = game.move("r", "马2进3")
    assert any("马2进3" in item.text for item in outputs)
    assert any(item.kind == "board" for item in outputs)
    horse = game.board[7][2]
    assert horse == Piece(RED, "H")

    outputs = game.move("b", "车9进1")
    assert any("车9进1" in item.text for item in outputs)
    assert game.board[1][8] == Piece(BLACK, "R")


def test_horse_leg_blocking_rejects_illegal_move() -> None:
    game = make_game()
    game.board[8][1] = Piece(RED, "P")
    result = game.move("r", "马2进3")
    assert "不是当前合法落点" in result[0].text
    assert game.turn == RED


def test_cannon_screen_and_coordinate_notation() -> None:
    game = make_game()
    # 兵移开后，黑炮可隔一个象作炮架吃红炮的坐标测试先直接构造。
    game.board[6][1] = None
    game.board[5][1] = Piece(BLACK, "C")
    result = game.move("r", "炮2平5")
    assert "炮2平5" in result[0].text
    assert game.board[7][4] == Piece(RED, "C")

    result = game.move("b", "1,4-1,5")
    assert any("1,4-1,5" in item.text for item in result)


def test_user_horse_ping_compat_is_supported_when_unique() -> None:
    game = make_game()
    game.board[9][2] = Piece(RED, "H")
    game.board[9][1] = None
    # 马3平4兼容写法：目标列4，优先向对方方向走。
    outputs = game.move("r", "马3平4")
    assert any("马3平4" in item.text for item in outputs)
    assert game.board[7][3] == Piece(RED, "H")


def test_elephant_cannot_cross_river() -> None:
    game = XiangqiGame("10001", creator_id="r")
    game.add_player("r", "红方")
    game.add_player("b", "黑方")
    game.board[9][2] = None
    game.board[5][2] = Piece(RED, "E")
    result = game.move("r", "相3进5")
    assert "不是当前合法落点" in result[0].text


def test_turn_and_resign_finish_game() -> None:
    game = make_game()
    denied = game.move("b", "马8进7")
    assert "还没有轮到你" in denied[0].text
    outputs = game.resign("r")
    assert game.finished
    assert game.winner == BLACK
    assert "认输" in outputs[0].text


def test_draw_offer_and_accept() -> None:
    game = make_game()
    offer = game.offer_draw("r")
    assert "发起和棋" in offer[0].text
    assert offer[0].mention == "b"
    accepted = game.answer_draw("b", True)
    assert game.finished
    assert "双方和棋" in accepted[0].text


def test_self_check_move_is_allowed_and_opponent_can_capture_king() -> None:
    game = make_game()
    game.board = [[None for _ in range(9)] for _ in range(10)]
    game.board[9][4] = Piece(RED, "K")
    game.board[8][4] = Piece(RED, "R")
    game.board[0][4] = Piece(BLACK, "R")
    game.board[0][0] = Piece(BLACK, "K")

    # 红车让开中线后，红帅会被黑车直接将军；现在允许这步棋。
    result = game.move("r", "车5平4")
    assert any("车5平4" in item.text for item in result)
    assert game.board[8][3] == Piece(RED, "R")
    assert game.turn == BLACK

    capture = game.move("b", "车5进9")
    assert game.finished
    assert game.board[9][4] == Piece(BLACK, "R")
    assert any("车5进9" in item.text and "吃掉帅" in item.text for item in capture)
