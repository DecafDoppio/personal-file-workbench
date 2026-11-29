from pathlib import Path

from personal_file_manager.bootstrap import BootstrapSettings


def test_bootstrap_pointer_round_trip_and_clear(tmp_path: Path):
    settings = BootstrapSettings(tmp_path / "config/bootstrap.json")
    shared = tmp_path / "shared"; shared.mkdir(); settings.save(shared)
    assert settings.load()["shared_data"] == str(shared.resolve())
    settings.clear(); assert settings.load() == {}
