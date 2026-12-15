"""Runtime credential checks without real secrets or network access."""
import pytest
from app.config import Settings


def settings(**overrides):
    values = dict(
        mongodb_uri="mongodb://localhost:27017",
        groq_api_key="synthetic-unit-test-key",
        jwt_secret_key="synthetic-unit-test-jwt-secret-123456789",
        dev_user_api_key="synthetic-user-key",
        dev_reviewer_api_key="synthetic-reviewer-key",
    )
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_valid_runtime_configuration():
    settings().validate_runtime_credentials()


@pytest.mark.parametrize("field,value,expected", [
    ("mongodb_uri", "", "MONGODB_URI"),
    ("groq_api_key", " ", "GROQ_API_KEY"),
    ("jwt_secret_key", "short", "JWT_SECRET_KEY"),
])
def test_invalid_runtime_configuration(field, value, expected):
    with pytest.raises(RuntimeError, match=expected):
        settings(**{field: value}).validate_runtime_credentials()


def test_settings_repr_omits_credentials():
    config = settings()
    for field in ("mongodb_uri", "groq_api_key", "jwt_secret_key",
                  "dev_user_api_key", "dev_reviewer_api_key"):
        assert getattr(config, field) not in repr(config)
        assert getattr(config, field) not in str(config)
