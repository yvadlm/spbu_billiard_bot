import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from classes import User


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 scripts/make_admin.py <chat_id>")
        return 1

    try:
        user_id = int(sys.argv[1])
    except ValueError:
        print("chat_id must be a number")
        return 1

    user = User.get_user(user_id)
    if user is None:
        print("User not found")
        return 1

    if User.set_admin(user_id, True):
        print(f"{user.name} ({user_id}) is now admin")
        return 0

    print("Failed to update user")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
