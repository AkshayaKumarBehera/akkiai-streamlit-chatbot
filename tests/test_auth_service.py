import pytest

from services.auth_service import AuthService
from tests.conftest import FakeAuthRepository
from utils.exceptions import InvalidCredentials, UsernameTaken

_VALID_PASSWORD = "hunter2pass"


def test_register_creates_user():
    service = AuthService(repository=FakeAuthRepository())

    user = service.register("alice", _VALID_PASSWORD)

    assert user.username == "alice"


def test_register_rejects_short_password():
    service = AuthService(repository=FakeAuthRepository())

    with pytest.raises(InvalidCredentials):
        service.register("alice", "short")


def test_register_rejects_short_username():
    service = AuthService(repository=FakeAuthRepository())

    with pytest.raises(InvalidCredentials):
        service.register("ab", _VALID_PASSWORD)


def test_register_rejects_duplicate_username():
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)

    with pytest.raises(UsernameTaken):
        service.register("alice", "a-different-password")


def test_login_succeeds_with_correct_password():
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)

    user = service.login("alice", _VALID_PASSWORD)

    assert user.username == "alice"


def test_login_rejects_wrong_password():
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)

    with pytest.raises(InvalidCredentials):
        service.login("alice", "wrong-password")


def test_login_rejects_unknown_username():
    service = AuthService(repository=FakeAuthRepository())

    with pytest.raises(InvalidCredentials):
        service.login("ghost", _VALID_PASSWORD)


def test_login_error_message_is_identical_for_unknown_user_and_wrong_password():
    # Same message either way, so a login form never leaks which usernames exist.
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)

    with pytest.raises(InvalidCredentials) as unknown_user_exc:
        service.login("ghost", _VALID_PASSWORD)
    with pytest.raises(InvalidCredentials) as wrong_password_exc:
        service.login("alice", "wrong-password")

    assert str(unknown_user_exc.value) == str(wrong_password_exc.value)


def test_passwords_are_hashed_not_stored_in_plaintext():
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)

    service.register("alice", _VALID_PASSWORD)

    record = repository.find_by_username("alice")
    assert _VALID_PASSWORD not in record.password_hash


def test_login_locks_out_after_repeated_failures():
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)

    for _ in range(5):
        with pytest.raises(InvalidCredentials):
            service.login("alice", "wrong-password")

    # The 6th failure crosses _FREE_ATTEMPTS and should trigger a backoff —
    # even the *correct* password is rejected while locked out.
    with pytest.raises(InvalidCredentials):
        service.login("alice", "wrong-password")
    with pytest.raises(InvalidCredentials, match="Too many failed attempts"):
        service.login("alice", _VALID_PASSWORD)


def test_login_lockout_message_differs_from_the_generic_invalid_login_message():
    # Deliberately distinct — see the comment in AuthService.login for the
    # tradeoff (usability for a locked-out legitimate user vs. confirming a
    # username exists, which the identical-message guard elsewhere mitigates
    # for the cheaper unknown-username-vs-wrong-password enumeration path).
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)
    for _ in range(6):
        with pytest.raises(InvalidCredentials):
            service.login("alice", "wrong-password")

    with pytest.raises(InvalidCredentials) as locked_out_exc:
        service.login("alice", _VALID_PASSWORD)

    assert "Too many failed attempts" in str(locked_out_exc.value)
    assert str(locked_out_exc.value) != "Incorrect username or password."


def test_login_lockout_clears_after_the_backoff_expires(monkeypatch):
    import time as time_module

    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)
    for _ in range(6):
        with pytest.raises(InvalidCredentials):
            service.login("alice", "wrong-password")

    # Simulate the backoff window having already elapsed by jumping the
    # clock forward well past the (capped at 15-minute) maximum backoff.
    future = time_module.time() + 3600
    monkeypatch.setattr(time_module, "time", lambda: future)

    user = service.login("alice", _VALID_PASSWORD)

    assert user.username == "alice"


def test_successful_login_resets_the_failed_attempt_counter():
    repository = FakeAuthRepository()
    service = AuthService(repository=repository)
    service.register("alice", _VALID_PASSWORD)
    for _ in range(3):
        with pytest.raises(InvalidCredentials):
            service.login("alice", "wrong-password")

    service.login("alice", _VALID_PASSWORD)

    record = repository.find_by_username("alice")
    assert record.failed_attempts == 0
    assert record.locked_until is None
