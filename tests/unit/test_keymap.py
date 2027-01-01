import json
from importlib.resources import files
from pathlib import Path

import pytest

from keylume.calibration import KEY_CODES, CalibrationSession
from keylume.core.keymap import DEFAULT_MODEL, KeyMap, KeyMapError
from keylume.sdk import FUNCTION_ROW, NUMBER_ROW, KeyId


def test_default_map_separates_the_rows_used_by_modules() -> None:
    keymap = KeyMap.default()
    assert not keymap.calibrated
    for row in (FUNCTION_ROW, NUMBER_ROW):
        cells = [c for key in row for c in keymap.cells(key)]
        assert len(cells) == len(set(cells)) >= len(row)
        assert all(keymap.cells(key) for key in row)
        assert cells == sorted(cells)


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "keymap.json"
    KeyMap({KeyId.ENTER: ((13, 2), (13, 3))}, calibrated=True).save(path)
    loaded = KeyMap.load(path)
    assert loaded.cells(KeyId.ENTER) == ((13, 2), (13, 3))
    assert loaded.calibrated


@pytest.mark.parametrize(
    "text",
    [
        "{",
        '{"model": "x", "keys": {"NOPE": [[0, 0]]}}',
        '{"model": "x", "keys": {"A": [[22, 0]]}}',
        '{"model": "x", "grid": [10, 6], "keys": {}}',
    ],
)
def test_invalid_maps(tmp_path: Path, text: str) -> None:
    path = tmp_path / "keymap.json"
    path.write_text(text)
    with pytest.raises(KeyMapError):
        KeyMap.load(path)


def test_missing_map(tmp_path: Path) -> None:
    with pytest.raises(KeyMapError):
        KeyMap.load(tmp_path / "nada.json")


def test_calibration_session() -> None:
    session = CalibrationSession()
    session.answer(KeyId.ESC)
    session.answer(KeyId.F2)
    session.back()
    session.answer(KeyId.F1)
    session.answer(KeyId.F1)
    frame = session.frame()
    assert frame.pixels is not None and frame.pixels.index((255, 255, 255)) == 3
    while not session.finished:
        session.answer(None)
    session.answer(KeyId.Z)  # de más: se ignora
    keymap = session.to_keymap()
    assert keymap.calibrated
    assert keymap.keys() == (KeyId.ESC, KeyId.F1)
    assert keymap.cells(KeyId.F1) == ((1, 0), (2, 0))


def test_key_codes_cover_the_whole_drawn_keyboard() -> None:
    layout = files("keylume") / "assets" / "layouts" / f"{DEFAULT_MODEL}.json"
    drawn = [KeyId(key[0]) for key in json.loads(layout.read_text(encoding="utf-8"))["keys"]]
    assert len(drawn) == len(set(drawn))
    assert set(drawn) - set(KEY_CODES.values()) == {KeyId.FN}  # Windows nunca ve Fn
    assert len(set(KEY_CODES.values())) == len(KEY_CODES)
