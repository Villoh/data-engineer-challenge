"""Environment-based settings. The only module allowed to read os.environ.

One settings class per external system, so a component only needs the variables it uses
(the stream never needs Snowflake credentials).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

DEV_SOURCE_API_KEY = "de-test-2026"
DEFAULT_REJECTED_TOPIC = "sales.rejected"


class ConfigError(RuntimeError):
    pass


def _in_docker(env: Mapping[str, str]) -> bool:
    return env.get("RETAIL_IN_DOCKER") == "1"


def _required(env: Mapping[str, str], name: str) -> str:
    value = env.get(name)
    if not value:
        raise ConfigError(f"Missing required environment variable {name}")
    return value


def _docker_aware(env: Mapping[str, str], name: str) -> str:
    """Inside a container, NAME_DOCKER wins over NAME when it is set."""
    if _in_docker(env) and env.get(f"{name}_DOCKER"):
        return env[f"{name}_DOCKER"]
    return _required(env, name)


@dataclass(frozen=True, slots=True)
class SnowflakeSettings:
    account: str
    user: str
    private_key_path: str
    private_key_passphrase: str | None
    role: str
    warehouse: str
    database: str
    schema_prefix: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SnowflakeSettings:
        env = os.environ if env is None else env
        return cls(
            account=_required(env, "SNOWFLAKE_ACCOUNT"),
            user=_required(env, "SNOWFLAKE_USER"),
            private_key_path=_required(env, "SNOWFLAKE_PRIVATE_KEY_PATH"),
            private_key_passphrase=env.get("SNOWFLAKE_PRIVATE_KEY_PASSPHRASE") or None,
            role=_required(env, "SNOWFLAKE_ROLE"),
            warehouse=_required(env, "SNOWFLAKE_WAREHOUSE"),
            database=_required(env, "SNOWFLAKE_DATABASE"),
            schema_prefix=env.get("SNOWFLAKE_SCHEMA_PREFIX", ""),
        )


@dataclass(frozen=True, slots=True)
class SourceSettings:
    base_url: str
    api_key: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SourceSettings:
        env = os.environ if env is None else env
        return cls(
            base_url=_docker_aware(env, "SOURCE_BASE_URL"),
            api_key=env.get("SOURCE_API_KEY") or DEV_SOURCE_API_KEY,
        )


@dataclass(frozen=True, slots=True)
class KafkaSettings:
    bootstrap_servers: str
    group_prefix: str
    rejected_topic: str = DEFAULT_REJECTED_TOPIC

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> KafkaSettings:
        env = os.environ if env is None else env
        return cls(
            bootstrap_servers=_docker_aware(env, "KAFKA_BOOTSTRAP_SERVERS"),
            group_prefix=env.get("KAFKA_GROUP_PREFIX", ""),
            rejected_topic=env.get("REJECTED_TOPIC") or DEFAULT_REJECTED_TOPIC,
        )


@dataclass(frozen=True, slots=True)
class McpSettings:
    allowed_hosts: tuple[str, ...]  # host names (not IPs) besides localhost that may reach the MCP server

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> McpSettings:
        env = os.environ if env is None else env
        names = (name.strip() for name in env.get("MCP_ALLOWED_HOSTS", "").split(","))
        return cls(allowed_hosts=tuple(name for name in names if name))


@dataclass(frozen=True, slots=True)
class MetricsSettings:
    port: int  # where the stream serves /metrics inside its container; 0 = do not serve
    summary_every_s: float  # seconds between the stream's summary log lines; 0 = off

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> MetricsSettings:
        env = os.environ if env is None else env
        port = _number(env, "METRICS_PORT", "9100", int)
        interval = _number(env, "METRICS_SUMMARY_INTERVAL_S", "30", float)
        if not 0 <= port <= 65535:
            raise ConfigError(f"METRICS_PORT must be between 0 and 65535, got {port}")
        if interval < 0:
            raise ConfigError(f"METRICS_SUMMARY_INTERVAL_S must not be negative, got {interval:g}")
        return cls(port=port, summary_every_s=interval)


def _number[T: (int, float)](env: Mapping[str, str], name: str, default: str, kind: type[T]) -> T:
    raw = env.get(name) or default
    try:
        return kind(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from None


@dataclass(frozen=True, slots=True)
class DbtSettings:
    incremental: (
        bool  # DBT_INCREMENTAL: opt in to the incremental silver lines and fact in run-day / backfill
    )
    full_refresh: bool  # DBT_FULL_REFRESH: rebuild everything once, even when incremental is on
    lookback_hours: int  # overlap re-read below the bronze watermark by the incremental silver models

    @property
    def rebuild_everything(self) -> bool:
        """Incremental is opt-in: at this volume a full build is already cheap (docs/incrementalidad.md)."""
        return self.full_refresh or not self.incremental

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> DbtSettings:
        env = os.environ if env is None else env
        hours = env.get("DBT_LOOKBACK_HOURS") or "6"
        if not hours.isdigit():
            raise ConfigError(f"DBT_LOOKBACK_HOURS must be a whole number of hours, got {hours!r}")
        return cls(
            incremental=_flag(env, "DBT_INCREMENTAL"),
            full_refresh=_flag(env, "DBT_FULL_REFRESH"),
            lookback_hours=int(hours),
        )


_TRUE = {"1", "true", "yes"}
_FALSE = {"", "0", "false", "no"}


def _flag(env: Mapping[str, str], name: str) -> bool:
    value = (env.get(name) or "").strip().lower()
    if value not in _TRUE | _FALSE:
        raise ConfigError(f"{name} must be 1/true/yes or 0/false/no, got {value!r}")
    return value in _TRUE
