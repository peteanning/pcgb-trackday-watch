from datetime import datetime, timezone

from pcgb_watch.state import dump_state, empty_state, from_iso, load_state, save_state, to_iso


def test_missing_file_is_none(tmp_path):
    assert load_state(tmp_path / "state.json") is None


def test_round_trip_and_stable_output(tmp_path):
    path = tmp_path / "state.json"
    state = empty_state()
    state["events"]["/b"] = {"title": "B", "price": "£1.00"}
    state["events"]["/a"] = {"title": "A", "price": "£2.00"}

    assert save_state(path, state) is True
    text = path.read_text(encoding="utf-8")
    assert text.index('"/a"') < text.index('"/b"')
    assert "£2.00" in text  # not escaped
    assert text.endswith("}\n")
    assert load_state(path) == state
    assert save_state(path, load_state(path)) is False


def test_missing_sections_are_filled(tmp_path):
    path = tmp_path / "state.json"
    path.write_text('{"events": {}}', encoding="utf-8")
    assert load_state(path) == empty_state()


def test_iso_round_trip():
    moment = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
    assert to_iso(moment) == "2026-12-08T10:00:00Z"
    assert from_iso("2026-12-08T10:00:00Z") == moment
    assert from_iso(None) is None
    assert dump_state(empty_state()).startswith("{\n  \"events\"")
