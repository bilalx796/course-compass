"""Settings read from the environment (docs/spec.md, Hosting and deploy → Settings)."""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    app_env: str
    public_host: str
    model_provider: str
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_database: str

    @property
    def is_dev(self) -> bool:
        return self.app_env == "dev"

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ
        return cls(
            # Default to prod so a missing setting never turns on dev-only behaviour.
            app_env=env.get("APP_ENV", "prod"),
            public_host=env.get("PUBLIC_HOST", ""),
            model_provider=env.get("MODEL_PROVIDER", "mock"),
            mysql_host=env.get("MYSQL_HOST", "localhost"),
            mysql_port=int(env.get("MYSQL_PORT", "3306")),
            mysql_user=env.get("MYSQL_USER", "compass"),
            mysql_password=env.get("MYSQL_PASSWORD", ""),
            mysql_database=env.get("MYSQL_DATABASE", "compass"),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
