import pytest

from siakad import config


def test_scale_values():
    assert config.SCALE == {
        "Sangat Baik": 4, "Baik": 3, "Cukup": 2, "Kurang": 1,
    }


def test_default_rating_is_sangat_baik():
    assert config.DEFAULT_RATING == "Sangat Baik"


def test_aliases_resolve_to_canonical_labels():
    for alias in ("sangat-baik", "sangat_baik", "sb", "SANGAT BAIK"):
        assert config.resolve_rating(alias) == "Sangat Baik"
    for alias in ("baik", "b"):
        assert config.resolve_rating(alias) == "Baik"


def test_unknown_rating_raises():
    with pytest.raises(ValueError):
        config.resolve_rating("sangat jelek")


def test_chromium_engines():
    assert config.CHROMIUM_ENGINES == frozenset(
        {"chromium", "chrome", "msedge", "brave"}
    )
    assert "firefox" not in config.CHROMIUM_ENGINES


def test_profile_dir_is_per_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROFILE_ROOT", tmp_path)
    assert config.profile_dir("firefox") != config.profile_dir("chrome")
    assert "firefox" in str(config.profile_dir("firefox"))
