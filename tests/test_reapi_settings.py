import pytest

from .conftest import make_settings
from visuai_atelier.db import Database
from visuai_atelier.errors import UserError
from visuai_atelier.reapi.settings import (
    DEFAULT_BASE_URL,
    DEFAULT_MCP_URL,
    ReapiConfig,
    env_leftovers,
    import_reapi_from_env,
    load_reapi_config,
    save_reapi_config,
    validate_service_url,
)


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "a.db")
    database.migrate()
    return database


def test_defaults_without_entries(db):
    assert load_reapi_config(db) == ReapiConfig("", DEFAULT_BASE_URL, DEFAULT_MCP_URL)


def test_import_takes_set_values_once(tmp_path, db):
    settings = make_settings(tmp_path, reapi_api_key="sk-abcdefgh1234", reapi_mcp_url="https://proxy.example/mcp")
    assert import_reapi_from_env(db, settings) == ["REAPI_API_KEY", "REAPI_MCP_URL"]
    assert load_reapi_config(db) == ReapiConfig("sk-abcdefgh1234", DEFAULT_BASE_URL, "https://proxy.example/mcp")
    assert import_reapi_from_env(db, settings) == []


def test_import_logs_warning(tmp_path, db, caplog):
    with caplog.at_level("WARNING", logger="visuai_atelier"):
        import_reapi_from_env(db, make_settings(tmp_path, reapi_api_key="sk-abcdefgh1234"))
    assert "reAPI settings taken over from .env (REAPI_API_KEY); delete them there" in caplog.text
    assert "sk-abcdefgh1234" not in caplog.text


def test_removed_key_is_not_imported_again(tmp_path, db):
    save_reapi_config(db, "", DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert import_reapi_from_env(db, make_settings(tmp_path, reapi_api_key="sk-abcdefgh1234")) == []
    assert load_reapi_config(db).api_key == ""


def test_import_skips_unsafe_address(tmp_path, db):
    assert import_reapi_from_env(db, make_settings(tmp_path, reapi_base_url="http://192.168.1.5/v1")) == []
    assert load_reapi_config(db).base_url == DEFAULT_BASE_URL


def test_import_skips_an_unusable_key_until_it_is_corrected(tmp_path, db, caplog):
    assert import_reapi_from_env(db, make_settings(tmp_path, reapi_api_key="sk-abc\u200bdef12345")) == []
    assert "REAPI_API_KEY from .env has characters that a key cannot have; ignored" in caplog.text
    assert "def12345" not in caplog.text
    assert import_reapi_from_env(db, make_settings(tmp_path, reapi_api_key="sk-abcdefgh1234")) == ["REAPI_API_KEY"]
    assert load_reapi_config(db).api_key == "sk-abcdefgh1234"


def test_import_skips_an_address_with_an_invisible_character(tmp_path, db):
    assert import_reapi_from_env(db, make_settings(tmp_path, reapi_base_url="https://api.reapi.ai/v1\u200b")) == []
    assert load_reapi_config(db).base_url == DEFAULT_BASE_URL


def test_env_leftovers(tmp_path):
    assert env_leftovers(make_settings(tmp_path, reapi_api_key="sk-x")) == ["REAPI_API_KEY"]
    assert env_leftovers(make_settings(tmp_path)) == []


def test_masked_key():
    assert ReapiConfig("sk-abcdefgh1234", "", "").masked_key == "••••1234"
    assert ReapiConfig("abc", "", "").masked_key == "••••"
    assert ReapiConfig("", "", "").masked_key == ""


def test_secret_and_has_key():
    config = ReapiConfig("sk-abcdefgh1234", "", "")
    assert config.has_key
    assert config.secret().get_secret_value() == "sk-abcdefgh1234"
    assert not ReapiConfig("", "", "").has_key


@pytest.mark.parametrize("url", ["http://api.reapi.ai/v1", "https://localhost/v1", "https://nas/v1",
    "https://10.0.0.5/v1", "https://[::1]/v1", "https://169.254.1.1/x", "https://box.local/x",
    "https://user:pw@api.reapi.ai/v1", "ftp://api.reapi.ai", "https://", "https://x.internal/a",
    "https://router.home.arpa/a", "https://0.0.0.0/a", "https://224.0.0.1/a", "https://127.0.0.1/a",
    "https://127.1/", "https://0x7f.0.0.1/", "https://127.0.1/", "https://0177.0.0.1/", "https://0x7f.1/",
    "https://2130706433.example.0x1/", "https://100.64.0.1/v1", "https://100.127.255.254/v1",
    "https://[fc00::1]/v1", "https://[2001:db8::1]/v1", "https://198.18.0.1/v1"])
def test_unsafe_addresses_refused(url):
    with pytest.raises(UserError) as error:
        validate_service_url(url)
    assert error.value.key == "settings.service.error.url"


def test_public_ip_literal_allowed():
    assert validate_service_url("https://8.8.8.8/v1") == "https://8.8.8.8/v1"
    assert validate_service_url("https://100.128.0.1/v1") == "https://100.128.0.1/v1"  # just past carrier NAT
    assert validate_service_url("https://[2606:4700::1111]/v1") == "https://[2606:4700::1111]/v1"


def test_key_stays_out_of_the_repr():
    config = ReapiConfig("sk-abcdefgh1234", DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert "sk-abcdefgh1234" not in repr(config) and "1234" not in repr(config)
    assert DEFAULT_BASE_URL in repr(config)


def test_address_is_trimmed():
    assert validate_service_url(" https://api.reapi.ai/v1/ ") == "https://api.reapi.ai/v1"


def test_save_keeps_key_when_none(db):
    save_reapi_config(db, "sk-abcdefgh1234", DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert save_reapi_config(db, None, DEFAULT_BASE_URL, DEFAULT_MCP_URL).api_key == "sk-abcdefgh1234"


def test_save_empty_removes_key(db):
    save_reapi_config(db, "sk-abcdefgh1234", DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert save_reapi_config(db, "", DEFAULT_BASE_URL, DEFAULT_MCP_URL).api_key == ""


def test_bad_address_saves_nothing(db):
    with pytest.raises(UserError):
        save_reapi_config(db, "sk-new-key-0000", "http://x.example", DEFAULT_MCP_URL)
    assert load_reapi_config(db).api_key == ""
