import pytest

from retail.config import (
    ConfigError,
    DbtSettings,
    KafkaSettings,
    McpSettings,
    MetricsSettings,
    SnowflakeSettings,
    SourceSettings,
)

SF_ENV = {
    "SNOWFLAKE_ACCOUNT": "org-acc",
    "SNOWFLAKE_USER": "DE_SVC",
    "SNOWFLAKE_PRIVATE_KEY_PATH": "/run/secrets/rsa_key.p8",
    "SNOWFLAKE_ROLE": "DE_CANDIDATE",
    "SNOWFLAKE_WAREHOUSE": "DE_WH",
    "SNOWFLAKE_DATABASE": "DE_TEST",
}


def test_snowflake_reads_required_and_defaults_optional():
    s = SnowflakeSettings.from_env(SF_ENV)
    assert (s.account, s.user, s.database) == ("org-acc", "DE_SVC", "DE_TEST")
    assert (s.private_key_passphrase, s.schema_prefix) == (None, "")
    s = SnowflakeSettings.from_env(
        {**SF_ENV, "SNOWFLAKE_PRIVATE_KEY_PASSPHRASE": "", "SNOWFLAKE_SCHEMA_PREFIX": "DOMAIN_"}
    )
    assert (s.private_key_passphrase, s.schema_prefix) == (None, "DOMAIN_")


def test_missing_variable_is_named_in_the_error():
    env = {k: v for k, v in SF_ENV.items() if k != "SNOWFLAKE_USER"}
    with pytest.raises(ConfigError, match="SNOWFLAKE_USER"):
        SnowflakeSettings.from_env(env)


def test_inside_docker_the_docker_variants_win_and_outside_the_plain_ones():
    env = {
        "SOURCE_BASE_URL": "http://localhost:3001",
        "SOURCE_BASE_URL_DOCKER": "http://host.docker.internal:3001",
        "KAFKA_BOOTSTRAP_SERVERS": "localhost:19092",
        "KAFKA_BOOTSTRAP_SERVERS_DOCKER": "host.docker.internal:29092",
    }
    assert SourceSettings.from_env(env).base_url == "http://localhost:3001"
    assert KafkaSettings.from_env(env).bootstrap_servers == "localhost:19092"
    env["RETAIL_IN_DOCKER"] = "1"
    assert SourceSettings.from_env(env).base_url == "http://host.docker.internal:3001"
    assert KafkaSettings.from_env(env).bootstrap_servers == "host.docker.internal:29092"


def test_kafka_and_mcp_defaults_and_lists():
    kafka = KafkaSettings.from_env({"KAFKA_BOOTSTRAP_SERVERS": "b:9092", "REJECTED_TOPIC": ""})
    assert (kafka.group_prefix, kafka.rejected_topic) == ("", "sales.rejected")
    assert McpSettings.from_env({}).allowed_hosts == ()
    assert McpSettings.from_env({"MCP_ALLOWED_HOSTS": " mcp, grader.example ,,"}).allowed_hosts == (
        "mcp",
        "grader.example",
    )


def test_metrics_settings_default_read_the_environment_and_zero_means_off():
    assert MetricsSettings.from_env({}) == MetricsSettings(port=9100, summary_every_s=30.0)
    env = {"METRICS_PORT": "9200", "METRICS_SUMMARY_INTERVAL_S": "5"}
    assert MetricsSettings.from_env(env) == MetricsSettings(port=9200, summary_every_s=5.0)
    assert MetricsSettings.from_env({"METRICS_PORT": "0"}).port == 0


@pytest.mark.parametrize(
    ("name", "value"),
    [("METRICS_PORT", "70000"), ("METRICS_PORT", "abc"), ("METRICS_SUMMARY_INTERVAL_S", "-1")],
)
def test_invalid_metrics_settings_name_the_variable(name, value):
    with pytest.raises(ConfigError, match=name):
        MetricsSettings.from_env({name: value})


def test_dbt_settings_default_to_a_full_rebuild_and_incremental_is_opt_in():
    settings = DbtSettings.from_env({})
    assert (settings.incremental, settings.full_refresh, settings.lookback_hours) == (False, False, 6)
    assert settings.rebuild_everything is True
    incremental = DbtSettings.from_env({"DBT_INCREMENTAL": "yes"})
    assert incremental.incremental is True and incremental.rebuild_everything is False
    both = DbtSettings.from_env({"DBT_INCREMENTAL": "1", "DBT_FULL_REFRESH": "1"})
    assert both.rebuild_everything is True  # a one-off full refresh wins


@pytest.mark.parametrize(
    ("name", "value"),
    [("DBT_INCREMENTAL", "maybe"), ("DBT_FULL_REFRESH", "maybe"), ("DBT_LOOKBACK_HOURS", "1.5")],
)
def test_an_unrecognised_dbt_value_is_an_error_not_a_silent_default(name, value):
    with pytest.raises(ConfigError, match=name):
        DbtSettings.from_env({name: value})
