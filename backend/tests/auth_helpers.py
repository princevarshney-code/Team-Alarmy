from app.auth.schemas import Role
from app.auth.security import hash_password
from app.database.models import User

TEST_PASSWORD = "test-password-123!"


def create_test_user(
    app,
    *,
    username: str,
    role: Role,
    password: str = TEST_PASSWORD,
    is_active: bool = True,
) -> User:
    with app.state.session_factory() as session:
        user = User(
            username=username,
            hashed_password=hash_password(password),
            role=role.value,
            is_active=is_active,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user


def authenticate_client(client, role: Role = Role.ADMIN) -> None:
    username = f"test-{role.value.lower()}"
    with client.app.state.session_factory() as session:
        user = session.query(User).filter_by(username=username).one_or_none()
        if user is None:
            user = User(
                username=username,
                hashed_password=hash_password(TEST_PASSWORD),
                role=role.value,
                is_active=True,
            )
            session.add(user)
            session.commit()
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
