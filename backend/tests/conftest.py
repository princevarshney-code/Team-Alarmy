import pytest


@pytest.fixture(autouse=True)
def jwt_test_configuration(monkeypatch):
    monkeypatch.setenv(
        "JWT_SECRET_KEY",
        "test-only-signing-key-never-use-outside-automated-tests",
    )
    monkeypatch.setenv("JWT_ACCESS_TOKEN_MINUTES", "30")
