from datetime import datetime, timedelta, timezone

import pytest

from src.vnext.security.session import (
    InMemoryOwnerSessionStore,
    OwnerSessionManager,
    SessionAuthenticationError,
)


OWNER_ID = "22222222-2222-4222-8222-222222222222"
NOW = datetime(2026, 12, 19, 20, 0, tzinfo=timezone.utc)


class MutableClock:
    def __init__(self) -> None:
        self.value = NOW

    def __call__(self) -> datetime:
        return self.value


def manager(clock: MutableClock) -> OwnerSessionManager:
    return OwnerSessionManager(InMemoryOwnerSessionStore(), clock=clock)


def test_owner_session_authenticates_without_storing_secrets_in_repr() -> None:
    clock = MutableClock()
    sessions = manager(clock)

    credentials = sessions.issue_after_owner_authentication(OWNER_ID)

    assert sessions.authenticate(credentials.session_token) == OWNER_ID
    assert credentials.session_token not in repr(credentials)
    assert credentials.csrf_token not in repr(credentials)


def test_mutation_requires_matching_csrf_token() -> None:
    clock = MutableClock()
    sessions = manager(clock)
    credentials = sessions.issue_after_owner_authentication(OWNER_ID)

    with pytest.raises(SessionAuthenticationError):
        sessions.authenticate(credentials.session_token, require_csrf=True)
    with pytest.raises(SessionAuthenticationError):
        sessions.authenticate(credentials.session_token, "wrong", require_csrf=True)

    assert (
        sessions.authenticate(
            credentials.session_token,
            credentials.csrf_token,
            require_csrf=True,
        )
        == OWNER_ID
    )


def test_expired_and_revoked_sessions_fail_closed() -> None:
    clock = MutableClock()
    sessions = manager(clock)
    credentials = sessions.issue_after_owner_authentication(OWNER_ID)
    clock.value += timedelta(minutes=16)

    with pytest.raises(SessionAuthenticationError):
        sessions.authenticate(credentials.session_token)

    fresh = sessions.issue_after_owner_authentication(OWNER_ID)
    sessions.revoke(fresh.session_token)
    with pytest.raises(SessionAuthenticationError):
        sessions.authenticate(fresh.session_token)


def test_rotation_invalidates_old_credentials() -> None:
    clock = MutableClock()
    sessions = manager(clock)
    original = sessions.issue_after_owner_authentication(OWNER_ID)

    rotated = sessions.rotate(original.session_token, original.csrf_token)

    with pytest.raises(SessionAuthenticationError):
        sessions.authenticate(original.session_token)
    assert sessions.authenticate(rotated.session_token) == OWNER_ID
    assert rotated.session_token != original.session_token
