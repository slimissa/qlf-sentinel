"""Per-client release subject pattern (sentinel.toml `release_subject`)."""

from __future__ import annotations

from pathlib import Path

import pytest

from qlf_sentinel.clients.collect import collect
from qlf_sentinel.clock import RunDate
from qlf_sentinel.config import DEFAULT_RELEASE_SUBJECT, ClientConfig, ConfigError, load, release_subject_error

import repo_builder as rb

ROOT = Path(__file__).resolve().parents[1]
RUN = RunDate.parse("2026-11-23")
CHORE = r"^chore: release v(\d+\.\d+\.\d+)$"


@pytest.fixture(scope="module")
def chore_repo(tmp_path_factory):
    r = rb.Repo(tmp_path_factory.mktemp("chore") / "chore-release")
    r.write("VERSION", "1.0.0\n").commit("chore: release v1.0.0", "2026-10-01")
    r.tag("v1.0.0", "2026-10-01")
    r.write("VERSION", "2.0.0\n").commit("chore: release v2.0.0", "2026-11-01")
    r.write("NOTES.md", "x\n").commit("Release v9.9.9 is not this repo's subject", "2026-11-02")
    return r


def test_chore_subject_matched_only_with_matching_pattern(chore_repo) -> None:
    default = collect(ClientConfig("iso3166", "slimissa/iso3166", "public"), chore_repo.path, RUN)
    assert [c.version for c in default.release_commits] == []
    chore = collect(ClientConfig("iso3166", "slimissa/iso3166", "public", CHORE), chore_repo.path, RUN)
    assert [c.version for c in chore.release_commits] == ["1.0.0", "2.0.0"]
    assert chore.release_tags["2.0.0"].tag_commit is None  # visible to R2 now: v2.0.0 was never tagged
    assert chore.release_tags["1.0.0"].on_main is True


def test_default_pattern() -> None:
    assert DEFAULT_RELEASE_SUBJECT == r"^Release v(\d+\.\d+\.\d+)$"
    assert release_subject_error(DEFAULT_RELEASE_SUBJECT) is None
    assert ClientConfig("x", "a/b", "public").release_subject == DEFAULT_RELEASE_SUBJECT


@pytest.mark.parametrize(
    "pattern,needle",
    [
        (r"Release v(\d+\.\d+\.\d+)", "anchored"),
        (r"^Release v(\d+\.\d+\.\d+)", "anchored"),
        (r"Release v(\d+\.\d+\.\d+)$", "anchored"),
        (r"^Release v(\d+\.\d+\.\d+)\$", "anchored"),
        (r"^Release v\d+\.\d+\.\d+$", "exactly one capture group, has 0"),
        (r"^(Release) v(\d+\.\d+\.\d+)$", "exactly one capture group, has 2"),
        (r"^Release v(\d+)$", "capture group must be"),
        (r"^Release v(\d+\.\d+\.\d+$", "does not compile"),
    ],
)
def test_invalid_patterns_rejected(pattern, needle, tmp_path) -> None:
    assert needle in release_subject_error(pattern)
    with pytest.raises(ConfigError, match="release_subject"):
        ClientConfig("x", "a/b", "public", pattern)
    toml = (ROOT / "sentinel.toml").read_text(encoding="utf-8").replace(
        'repo = "slimissa/iso10383"', f"repo = \"slimissa/iso10383\"\nrelease_subject = '{pattern}'")
    cfg = tmp_path / "sentinel.toml"
    cfg.write_text(toml, encoding="utf-8")
    with pytest.raises(ConfigError, match="release_subject"):
        load(cfg)


def test_non_capturing_groups_are_allowed() -> None:
    assert release_subject_error(r"^(?:chore|release): v(\d+\.\d+\.\d+)$") is None


def test_real_config_release_subjects() -> None:
    subjects = {c.name: c.release_subject for c in load(ROOT / "sentinel.toml").clients}
    assert subjects["iso3166"] == CHORE
    for name in ("iso4217", "iso10383", "exchange-calendar", "corporate-actions", "asset-identifiers",
                 "asset-identifiers-data"):
        assert subjects[name] == DEFAULT_RELEASE_SUBJECT, name
