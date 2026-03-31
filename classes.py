import sqlite3
from dataclasses import dataclass
import config
import math

class User:
    def __init__(self, chat_id="", name="", group_id="", admin=True):
        self.chat_id = chat_id
        self.name = name
        self.group_id = group_id
        self.admin = admin

    def write_user(self, cur=None, conn=None):
        conn = sqlite3.connect(config.DATABASE_LOC)
        cur = conn.cursor()
        cur.execute(
            '''INSERT OR REPLACE INTO users VALUES (?, ?, ?, ?)''',
            (self.chat_id, self.name, self.group_id, self.admin),
        )
        conn.commit()
        conn.close()

    @classmethod
    def get_user(cls, user_id):
        conn = sqlite3.connect(config.DATABASE_LOC)
        db_cur = conn.cursor()
        db_cur.execute("SELECT * FROM users WHERE id = ?", (int(user_id),))
        res = db_cur.fetchone()
        conn.close()

        cls.chat_id = ""
        cls.name = ""
        cls.group_id = ""
        cls.admin = False

        if res is None:
            return None

        return cls(
            chat_id=res[0],
            name=res[1],
            group_id=res[2],
            admin=bool(res[3]),
        )

    @classmethod
    def set_admin(cls, user_id, is_admin=True):
        conn = sqlite3.connect(config.DATABASE_LOC)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE users
            SET admin = ?
            WHERE id = ?
            """,
            (int(is_admin), int(user_id)),
        )
        conn.commit()
        updated_rows = cur.rowcount
        conn.close()
        return updated_rows > 0

@dataclass
class Game:
    id: int
    round_number: int
    game_number: int
    player_one_id: int | None
    player_one_name: str | None
    player_two_id: int | None
    player_two_name: str | None
    winner_id: int | None
    winner_name: str | None
    next_game_id: int | None
    active: bool
    status: str


def get_connection() -> sqlite3.Connection:
    return sqlite3.connect(config.DATABASE_LOC)



class GameService:
    def create_game(
        self,
        round_number: int,
        game_number: int,
        player_one_id: int | None = None,
        player_one_name: str | None = None,
        player_two_id: int | None = None,
        player_two_name: str | None = None,
        next_game_id: int | None = None,
        active: bool = True,
    ) -> int:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO games (
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                winner_id,
                winner_name,
                next_game_id,
                active,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?)
            """,
            (
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                next_game_id,
                int(active),
                "pending",
            ),
        )
        game_id = cur.lastrowid
        conn.commit()
        conn.close()
        return int(game_id)

    def build_bracket_from_users(self, include_admins: bool = False) -> list[Game]:
        players = self._get_players_from_users(include_admins=include_admins)
        if len(players) < 2:
            raise ValueError("Для построения сетки нужно минимум 2 игрока")

        self.clear_games()

        bracket_size = self._next_power_of_two(len(players))
        rounds_count = int(math.log2(bracket_size))

        conn = get_connection()
        cur = conn.cursor()

        created_game_ids: dict[tuple[int, int], int] = {}

        for round_number in range(1, rounds_count + 1):
            games_in_round = bracket_size // (2 ** round_number)
            for game_number in range(1, games_in_round + 1):
                cur.execute(
                    """
                    INSERT INTO games (
                        round_number,
                        game_number,
                        player_one_id,
                        player_one_name,
                        player_two_id,
                        player_two_name,
                        winner_id,
                        winner_name,
                        next_game_id,
                        active,
                        status
                    )
                    VALUES (?, ?, NULL, NULL, NULL, NULL, NULL, NULL, NULL, 1, ?)
                    """,
                    (round_number, game_number, "pending"),
                )
                created_game_ids[(round_number, game_number)] = int(cur.lastrowid)

        for round_number in range(1, rounds_count):
            games_in_round = bracket_size // (2 ** round_number)
            for game_number in range(1, games_in_round + 1):
                current_game_id = created_game_ids[(round_number, game_number)]
                next_game_number = (game_number + 1) // 2
                next_game_id = created_game_ids[(round_number + 1, next_game_number)]
                cur.execute(
                    "UPDATE games SET next_game_id = ? WHERE id = ?",
                    (next_game_id, current_game_id),
                )

        first_round_games = [
            created_game_ids[(1, game_number)]
            for game_number in range(1, bracket_size // 2 + 1)
        ]

        seeded_players = list(players)
        seeded_players.extend([None] * (bracket_size - len(seeded_players)))

        for index, game_id in enumerate(first_round_games):
            left = seeded_players[index * 2]
            right = seeded_players[index * 2 + 1]
            cur.execute(
                """
                UPDATE games
                SET
                    player_one_id = ?,
                    player_one_name = ?,
                    player_two_id = ?,
                    player_two_name = ?
                WHERE id = ?
                """,
                (
                    left[0] if left is not None else None,
                    left[1] if left is not None else None,
                    right[0] if right is not None else None,
                    right[1] if right is not None else None,
                    game_id,
                ),
            )

        conn.commit()
        conn.close()

        self._auto_advance_byes()
        return self.get_active_games()

    def get_game(self, game_id: int) -> Game | None:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                id,
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                winner_id,
                winner_name,
                next_game_id,
                active,
                status
            FROM games
            WHERE id = ?
            """,
            (game_id,),
        )
        row = cur.fetchone()
        conn.close()

        if row is None:
            return None

        return Game(
            id=row[0],
            round_number=row[1],
            game_number=row[2],
            player_one_id=row[3],
            player_one_name=row[4],
            player_two_id=row[5],
            player_two_name=row[6],
            winner_id=row[7],
            winner_name=row[8],
            next_game_id=row[9],
            active=bool(row[10]),
            status=row[11],
        )

    def get_active_games(self) -> list[Game]:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                id,
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                winner_id,
                winner_name,
                next_game_id,
                active,
                status
            FROM games
            WHERE active = 1
            ORDER BY round_number, game_number
            """
        )
        rows = cur.fetchall()
        conn.close()

        return [
            Game(
                id=row[0],
                round_number=row[1],
                game_number=row[2],
                player_one_id=row[3],
                player_one_name=row[4],
                player_two_id=row[5],
                player_two_name=row[6],
                winner_id=row[7],
                winner_name=row[8],
                next_game_id=row[9],
                active=bool(row[10]),
                status=row[11],
            )
            for row in rows
        ]

    def get_open_games(self) -> list[Game]:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                id,
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                winner_id,
                winner_name,
                next_game_id,
                active,
                status
            FROM games
            WHERE active = 1
              AND status = ?
              AND player_one_id IS NOT NULL
              AND player_two_id IS NOT NULL
              AND winner_id IS NULL
            ORDER BY round_number, game_number
            """,
            ("pending",),
        )
        rows = cur.fetchall()
        conn.close()

        return [
            Game(
                id=row[0],
                round_number=row[1],
                game_number=row[2],
                player_one_id=row[3],
                player_one_name=row[4],
                player_two_id=row[5],
                player_two_name=row[6],
                winner_id=row[7],
                winner_name=row[8],
                next_game_id=row[9],
                active=bool(row[10]),
                status=row[11],
            )
            for row in rows
        ]

    def get_finished_games(self) -> list[Game]:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                id,
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                winner_id,
                winner_name,
                next_game_id,
                active,
                status
            FROM games
            WHERE active = 0
              AND player_one_id IS NOT NULL
              AND player_two_id IS NOT NULL
            ORDER BY round_number, game_number
            """,
        )
        rows = cur.fetchall()
        conn.close()

        return [
            Game(
                id=row[0],
                round_number=row[1],
                game_number=row[2],
                player_one_id=row[3],
                player_one_name=row[4],
                player_two_id=row[5],
                player_two_name=row[6],
                winner_id=row[7],
                winner_name=row[8],
                next_game_id=row[9],
                active=bool(row[10]),
                status=row[11],
            )
            for row in rows
        ]

    def set_winner(self, game_id: int, winner_id: int) -> None:
        game = self.get_game(game_id)
        if game is None:
            raise ValueError("Игра не найдена")

        if game.winner_id is not None or game.status == "done":
            raise ValueError("Игра уже завершена")

        if winner_id == game.player_one_id:
            winner_name = game.player_one_name
        elif winner_id == game.player_two_id:
            winner_name = game.player_two_name
        else:
            raise ValueError("Победитель не участвует в этой игре")

        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE games
            SET winner_id = ?, winner_name = ?, status = ?, active = 0
            WHERE id = ?
            """,
            (winner_id, winner_name, "done", game_id),
        )

        if game.next_game_id is not None:
            cur.execute(
                """
                SELECT player_one_id, player_two_id
                FROM games
                WHERE id = ?
                """,
                (game.next_game_id,),
            )
            next_row = cur.fetchone()
            if next_row is None:
                conn.close()
                raise ValueError("Следующая игра не найдена")

            next_player_one_id, next_player_two_id = next_row

            if next_player_one_id is None:
                cur.execute(
                    """
                    UPDATE games
                    SET player_one_id = ?, player_one_name = ?
                    WHERE id = ?
                    """,
                    (winner_id, winner_name, game.next_game_id),
                )
            elif next_player_two_id is None:
                cur.execute(
                    """
                    UPDATE games
                    SET player_two_id = ?, player_two_name = ?
                    WHERE id = ?
                    """,
                    (winner_id, winner_name, game.next_game_id),
                )
            else:
                conn.close()
                raise ValueError("Следующая игра уже заполнена")

        conn.commit()
        conn.close()

    def get_next_ready_game(self, game_id: int) -> Game | None:
        game = self.get_game(game_id)
        if game is None or game.next_game_id is None:
            return None

        next_game = self.get_game(game.next_game_id)
        if next_game is None:
            return None

        if next_game.player_one_id is None or next_game.player_two_id is None:
            return None

        if next_game.winner_id is not None or next_game.status == "done":
            return None

        return next_game

    def get_player_active_game(self, user_id: int) -> Game | None:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            """
            SELECT
                id,
                round_number,
                game_number,
                player_one_id,
                player_one_name,
                player_two_id,
                player_two_name,
                winner_id,
                winner_name,
                next_game_id,
                active,
                status
            FROM games
            WHERE active = 1
              AND winner_id IS NULL
              AND (player_one_id = ? OR player_two_id = ?)
            ORDER BY round_number, game_number
            LIMIT 1
            """,
            (user_id, user_id),
        )
        row = cur.fetchone()
        conn.close()

        if row is None:
            return None

        return Game(
            id=row[0],
            round_number=row[1],
            game_number=row[2],
            player_one_id=row[3],
            player_one_name=row[4],
            player_two_id=row[5],
            player_two_name=row[6],
            winner_id=row[7],
            winner_name=row[8],
            next_game_id=row[9],
            active=bool(row[10]),
            status=row[11],
        )

    def give_up_player(self, user_id: int) -> tuple[Game, int | None, str | None, Game | None]:
        game = self.get_player_active_game(user_id)
        if game is None:
            raise ValueError("У вас нет активной игры")

        if game.player_one_id == user_id:
            opponent_id = game.player_two_id
            opponent_name = game.player_two_name
            player_column_id = "player_one_id"
            player_column_name = "player_one_name"
        elif game.player_two_id == user_id:
            opponent_id = game.player_one_id
            opponent_name = game.player_one_name
            player_column_id = "player_two_id"
            player_column_name = "player_two_name"
        else:
            raise ValueError("Игрок не найден в активной игре")

        if opponent_id is not None:
            self.set_winner(game.id, opponent_id)
            next_game = self.get_next_ready_game(game.id)
            return game, opponent_id, opponent_name, next_game

        conn = get_connection()
        cur = conn.cursor()
        cur.execute(
            f"""
            UPDATE games
            SET {player_column_id} = NULL,
                {player_column_name} = NULL,
                active = 0,
                status = 'done'
            WHERE id = ?
            """,
            (game.id,),
        )
        conn.commit()
        conn.close()

        self._auto_advance_byes()
        return game, None, None, None

    def clear_games(self) -> None:
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("DELETE FROM games")
        conn.commit()
        conn.close()

    def render_active_games_text(self) -> str:
        games = self.get_active_games()
        if not games:
            return "Игр пока нет."

        lines: list[str] = []
        current_round = None

        for game in games:
            if game.round_number != current_round:
                current_round = game.round_number
                lines.append(f"Раунд {game.round_number}")

            left = game.player_one_name or "-"
            right = game.player_two_name or "-"
            winner = f" | победитель: {game.winner_name}" if game.winner_name else ""
            lines.append(f"Игра {game.game_number}, ID:{game.id}: {left} vs {right}{winner}")

        return "\n".join(lines)
    
    def render_finished_games_text(self) -> str:
        games = self.get_finished_games()
        if not games:
            return "Игр пока нет."

        lines: list[str] = []
        current_round = None

        for game in games:
            if game.round_number != current_round:
                current_round = game.round_number
                lines.append(f"Раунд {game.round_number}")

            left = game.player_one_name or "-"
            right = game.player_two_name or "-"
            winner = f" | победитель: {game.winner_name}" if game.winner_name else ""
            lines.append(f"Игра {game.game_number}, ID:{game.id}: {left} vs {right}{winner}")

        return "\n".join(lines)

    def _get_players_from_users(self, include_admins: bool = False) -> list[tuple[int, str]]:
        conn = get_connection()
        cur = conn.cursor()

        if include_admins:
            cur.execute(
                """
                SELECT id, name
                FROM users
                WHERE name IS NOT NULL AND TRIM(name) != ''
                ORDER BY id
                """
            )
        else:
            cur.execute(
                """
                SELECT id, name
                FROM users
                WHERE (admin IS NULL OR admin = 0)
                  AND name IS NOT NULL
                  AND TRIM(name) != ''
                ORDER BY id
                """
            )

        rows = cur.fetchall()
        conn.close()
        return [(row[0], row[1]) for row in rows]

    def _auto_advance_byes(self) -> None:
        while True:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute(
                """
                SELECT id, player_one_id, player_two_id
                FROM games
                WHERE active = 1
                  AND status = ?
                  AND winner_id IS NULL
                ORDER BY round_number, game_number
                """,
                ("pending",),
            )
            rows = cur.fetchall()
            conn.close()

            changed = False
            for game_id, player_one_id, player_two_id in rows:
                if player_one_id is not None and player_two_id is None:
                    self.set_winner(game_id, player_one_id)
                    changed = True
                    break
                if player_two_id is not None and player_one_id is None:
                    self.set_winner(game_id, player_two_id)
                    changed = True
                    break

            if not changed:
                return

    @staticmethod
    def _next_power_of_two(value: int) -> int:
        power = 1
        while power < value:
            power *= 2
        return power



game_service = GameService()


def notify_next_game_players(game: Game) -> None:
    text = (
        "Ваша следующая игра готова!\n"
        f"Раунд {game.round_number}, игра {game.game_number}\n"
        f"{game.player_one_name} vs {game.player_two_name}"
    )

    notified_ids = set()
    for player_id in (game.player_one_id, game.player_two_id):
        if player_id is None or player_id in notified_ids:
            continue

        try:
            bot.send_message(player_id, text)
            notified_ids.add(player_id)
        except Exception:
            pass