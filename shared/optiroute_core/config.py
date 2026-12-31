"""Explicit environment configuration; no deployment credentials in source."""
import os

def required(name: str, *, min_length: int = 1) -> str:
    value = os.environ.get(name, "")
    if len(value) < min_length or value in {"change-me", "replace-me"}:
        raise RuntimeError(f"Required environment variable {name} is missing or invalid")
    return value

def database_url() -> str:
    return required("DATABASE_URL")

def signing_key() -> str:
    return required("JWT_SECRET", min_length=32)

def broker_url() -> str:
    return required("RABBITMQ_URL")
