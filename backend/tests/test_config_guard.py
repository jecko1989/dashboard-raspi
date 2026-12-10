"""validate_security_settings: nessun avvio con segreti placeholder.

Nuovo file (nessun test esistente copre questo modulo di config).
"""
import pytest

from app.core.config import Settings, validate_security_settings

OK = {"jwt_secret_key": "x" * 32, "admin_password": "una-password-vera"}


def _s(**kw) -> Settings:
    return Settings(_env_file=None, **{**OK, **kw})


def test_valid_settings_pass():
    validate_security_settings(_s())


@pytest.mark.parametrize(
    "kw",
    [
        {"jwt_secret_key": "CHANGE_ME"},
        {"jwt_secret_key": "CHANGE_ME_generate_a_long_random_secret"},
        {"jwt_secret_key": "corta"},
        {"admin_password": "CHANGE_ME"},
        {"admin_password": "CHANGE_ME_strong_password"},
        {"admin_password": "admin", "environment": "production"},
    ],
)
def test_insecure_settings_rejected(kw):
    with pytest.raises(RuntimeError):
        validate_security_settings(_s(**kw))


def test_admin_admin_ok_in_development():
    validate_security_settings(_s(admin_password="admin", environment="development"))
