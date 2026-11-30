from getpass import getpass
import re

from dotenv import load_dotenv
from sqlalchemy import select

from app.auth.schemas import Role
from app.auth.security import hash_password
from app.database.connection import create_database_engine, create_session_factory
from app.database.models import Base, User
from app.database.schema_updates import upgrade_database_schema


def main() -> None:
    load_dotenv()
    username = input("Admin username: ").strip()
    password = getpass("Admin password (minimum 12 characters): ")
    confirmation = getpass("Confirm admin password: ")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", username):
        raise SystemExit(
            "Username must be 3-64 characters using letters, numbers, '.', '_' or '-'."
        )
    if password != confirmation:
        raise SystemExit("Passwords do not match.")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")

    engine = create_database_engine()
    try:
        Base.metadata.create_all(bind=engine)
        upgrade_database_schema(engine)
        session_factory = create_session_factory(engine)
        with session_factory() as session:
            if session.scalar(select(User).where(User.username == username)) is not None:
                raise SystemExit(f"User {username!r} already exists.")
            session.add(
                User(
                    username=username,
                    hashed_password=hash_password(password),
                    role=Role.ADMIN.value,
                    is_active=True,
                )
            )
            session.commit()
        print(f"Administrator {username!r} created.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
