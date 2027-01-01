from pathlib import Path

import pytest

from keylume.config import AppConfig, ConfigError, ConfigStore
from keylume.modules import BUILTIN_MODULES


@pytest.fixture
def store(tmp_path: Path) -> ConfigStore:
    defaults = {m.id: m.Config().model_dump(mode="json") for m in BUILTIN_MODULES}
    return ConfigStore(tmp_path / "KeyLume" / "config.toml", defaults)


def test_first_run_writes_every_option(store: ConfigStore) -> None:
    store.ensure_exists()
    config = store.load()
    assert config.core == AppConfig().core
    for module in BUILTIN_MODULES:
        assert module.Config.model_validate(config.modules[module.id]) == module.Config()
    assert 'color = "#00c8ff"' in store.path.read_text(encoding="utf-8")


def test_toggle_keeps_the_other_values(store: ConfigStore) -> None:
    store.ensure_exists()
    text = store.path.read_text(encoding="utf-8").replace("fps = 30", "fps = 15")
    store.path.write_text(text, encoding="utf-8")
    store.update(("modules", "battery"), {"enabled": False})
    config = store.load()
    assert config.core.fps == 15
    assert config.modules["battery"]["enabled"] is False


@pytest.mark.parametrize(
    "text",
    [
        "esto no es toml",
        "[core]\nfps = 500",
        "[core]\nfpz = 30",
        '[core]\nbase_color = "azul"',
        "schema_version = 99",
        "schema_version = 0",
        "modules = 3",
    ],
)
def test_invalid_files(store: ConfigStore, text: str) -> None:
    store.path.parent.mkdir()
    store.path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        store.load()


def test_toggle_never_overwrites_a_broken_file(store: ConfigStore) -> None:
    store.path.parent.mkdir()
    for text in ("a medio editar =", "modules = 3"):
        store.path.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError):
            store.update(("modules", "battery"), {"enabled": True})
        assert store.path.read_text(encoding="utf-8") == text


def test_file_saved_by_notepad_with_bom(store: ConfigStore) -> None:
    store.path.parent.mkdir()
    store.path.write_text("[core]\nfps = 10\n", encoding="utf-8-sig")
    assert store.load().core.fps == 10


def test_migrates_the_battery_from_v1(store: ConfigStore) -> None:
    store.path.parent.mkdir()
    store.path.write_text(
        "schema_version = 1\n[modules.battery]\nenabled = false\nfull_from = 95\n"
        'medium_below = 50\nlow_below = 20\nmedium_color = "#ffa000"\nlow_color = "#aa0000"\n',
        encoding="utf-8",
    )
    assert store.load().modules["battery"] == {"enabled": False, "low_color": "#aa0000"}
    store.update(("modules", "battery"), {"enabled": True})
    assert "schema_version = 2" in store.path.read_text(encoding="utf-8")


def test_v1_with_broken_modules_is_rejected(store: ConfigStore) -> None:
    store.path.parent.mkdir()
    store.path.write_text("schema_version = 1\nmodules = 3", encoding="utf-8")
    with pytest.raises(ConfigError):
        store.load()
