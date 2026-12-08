from app.config import get_settings


def legacy_rule_fallback_allowed() -> bool:
    return get_settings().app_env.strip().lower() in {
        "development",
        "testing",
        "test",
    }