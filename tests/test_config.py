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
    assert s.private_key_passphrase is None
    assert s.schema_prefix == ""


def test_snowflake_empty_passphrase_is_none_and_prefix_is_read():
    s = SnowflakeSettings.from_env(
        {**SF_ENV, "SNOWFLAKE_PRIVATE_KEY_PASSPHRASE": "", "SNOWFLAKE_SCHEMA_PREFIX": "DOMAIN_"}
    )
    assert s.private_key_passphrase is None
    assert s.schema_prefix == "DOMAIN_"


def test_missing_variable_is_named_in_the_error():
    env = {k: v for k, v in SF_ENV.items() if k != "SNOWFLAKE_USER"}
    with pytest.raises(ConfigError, match="SNOWFLAKE_USER"):
        SnowflakeSettings.from_env(env)


def test_source_api_key_defaults_to_the_documented_dev_key():
    s = SourceSettings.from_env({"SOURCE_BASE_URL": "http://localhost:3001"})
    assert s.base_url == "http://localhost:3001"
    assert s.api_key == "de-test-2026"


def test_inside_docker_the_docker_variants_win():
    env = {
        "RETAIL_IN_DOCKER": "1",
        "SOURCE_BASE_URL": "http://localhost:3001",
        "SOURCE_BASE_URL_DOCKER": "http://host.docker.internal:3001",
        "KAFKA_BOOTSTRAP_SERVERS": "localhost:19092",
        "KAFKA_BOOTSTRAP_SERVERS_DOCKER": "host.docker.internal:29092",
    }
    assert SourceSettings.from_env(env).base_url == "http://host.docker.internal:3001"
    assert KafkaSettings.from_env(env).bootstrap_servers == "host.docker.internal:29092"


def test_inside_docker_falls_back_to_plain_variable_when_no_docker_variant():
    env = {"RETAIL_IN_DOCKER": "1", "KAFKA_BOOTSTRAP_SERVERS": "broker:9092"}
    assert KafkaSettings.from_env(env).bootstrap_servers == "broker:9092"


def test_outside_docker_the_plain_variables_win():
    env = {"KAFKA_BOOTSTRAP_SERVERS": "localhost:19092", "KAFKA_BOOTSTRAP_SERVERS_DOCKER": "x:1"}
    assert KafkaSettings.from_env(env).bootstrap_servers == "localhost:19092"


def test_kafka_group_prefix_default_is_empty():
    assert KafkaSettings.from_env({"KAFKA_BOOTSTRAP_SERVERS": "a:1"}).group_prefix == ""


def test_the_rejected_topic_defaults_to_sales_rejected():
    assert KafkaSettings.from_env({"KAFKA_BOOTSTRAP_SERVERS": "b:9092"}).rejected_topic == "sales.rejected"


def test_the_rejected_topic_can_be_set_from_the_environment():
    env = {"KAFKA_BOOTSTRAP_SERVERS": "b:9092", "REJECTED_TOPIC": "dlq.sales"}
    assert KafkaSettings.from_env(env).rejected_topic == "dlq.sales"


def test_an_empty_rejected_topic_falls_back_to_the_default():
    env = {"KAFKA_BOOTSTRAP_SERVERS": "b:9092", "REJECTED_TOPIC": ""}
    assert KafkaSettings.from_env(env).rejected_topic == "sales.rejected"


def test_mcp_allowed_hosts_default_to_none():
    assert McpSettings.from_env({}).allowed_hosts == ()


def test_mcp_allowed_hosts_is_a_comma_list_without_blanks():
    env = {"MCP_ALLOWED_HOSTS": " mcp, grader.example ,,"}

    assert McpSettings.from_env(env).allowed_hosts == ("mcp", "grader.example")


def test_metrics_settings_default_to_port_9100_and_a_summary_every_30_seconds():
    settings = MetricsSettings.from_env({})
    assert (settings.port, settings.summary_every_s) == (9100, 30.0)


def test_metrics_settings_read_the_environment_and_treat_empty_as_unset():
    env = {"METRICS_PORT": "9200", "METRICS_SUMMARY_INTERVAL_S": "5"}
    assert MetricsSettings.from_env(env) == MetricsSettings(port=9200, summary_every_s=5.0)
    assert MetricsSettings.from_env({"METRICS_PORT": "", "METRICS_SUMMARY_INTERVAL_S": ""}).port == 9100


def test_a_zero_summary_interval_is_allowed_and_means_off():
    assert MetricsSettings.from_env({"METRICS_SUMMARY_INTERVAL_S": "0"}).summary_every_s == 0


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("METRICS_PORT", "abc"),
        ("METRICS_PORT", "-1"),
        ("METRICS_PORT", "70000"),
        ("METRICS_SUMMARY_INTERVAL_S", "soon"),
        ("METRICS_SUMMARY_INTERVAL_S", "-1"),
    ],
)
def test_invalid_metrics_settings_name_the_variable(name, value):
    with pytest.raises(ConfigError, match=name):
        MetricsSettings.from_env({name: value})


def test_port_zero_turns_the_metrics_server_off():
    assert MetricsSettings.from_env({"METRICS_PORT": "0"}).port == 0


# --- how dbt builds silver and gold ---


def test_dbt_settings_default_to_a_full_rebuild_with_a_six_hour_lookback():
    settings = DbtSettings.from_env({})
    assert (settings.incremental, settings.full_refresh, settings.lookback_hours) == (False, False, 6)
    assert settings.rebuild_everything is True


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes"])
def test_incremental_is_opted_into_by_the_environment(value):
    settings = DbtSettings.from_env({"DBT_INCREMENTAL": value})
    assert settings.incremental is True and settings.rebuild_everything is False


def test_full_refresh_wins_over_incremental_for_a_one_off_rebuild():
    settings = DbtSettings.from_env({"DBT_INCREMENTAL": "1", "DBT_FULL_REFRESH": "1"})
    assert settings.rebuild_everything is True


def test_an_unrecognised_incremental_value_is_an_error_not_a_silent_off():
    with pytest.raises(ConfigError, match="DBT_INCREMENTAL"):
        DbtSettings.from_env({"DBT_INCREMENTAL": "maybe"})


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes"])
def test_dbt_full_refresh_is_switched_on_by_the_environment(value):
    assert DbtSettings.from_env({"DBT_FULL_REFRESH": value}).full_refresh is True


@pytest.mark.parametrize("value", ["", "0", "false", "no"])
def test_dbt_full_refresh_stays_off_for_anything_else_that_is_clearly_off(value):
    assert DbtSettings.from_env({"DBT_FULL_REFRESH": value}).full_refresh is False


def test_an_unrecognised_full_refresh_value_is_an_error_not_a_silent_off():
    with pytest.raises(ConfigError, match="DBT_FULL_REFRESH"):
        DbtSettings.from_env({"DBT_FULL_REFRESH": "maybe"})


def test_the_lookback_comes_from_the_environment_and_must_be_a_whole_number_of_hours():
    assert DbtSettings.from_env({"DBT_LOOKBACK_HOURS": "24"}).lookback_hours == 24
    for bad in ("soon", "-1", "1.5"):
        with pytest.raises(ConfigError, match="DBT_LOOKBACK_HOURS"):
            DbtSettings.from_env({"DBT_LOOKBACK_HOURS": bad})
