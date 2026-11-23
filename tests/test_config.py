"""sentinel.toml loading, schema validation and secret guard."""

from __future__ import annotations

from pathlib import Path

import pytest

from qlf_sentinel.config import ConfigError, load
from qlf_sentinel.findings.lifecycle import Policy

ROOT = Path(__file__).resolve().parents[1]
REAL = (ROOT / "sentinel.toml").read_text(encoding="utf-8")
PUBLIC = ["iso4217", "iso3166", "iso10383", "exchange-calendar", "asset-identifiers", "corporate-actions"]


def _write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "sentinel.toml"
    p.write_text(text, encoding="utf-8")
    return p


def test_real_config_loads() -> None:
    cfg = load(ROOT / "sentinel.toml")
    vis = dict(cfg.visibility_map)
    assert vis == {**{n: "public" for n in PUBLIC}, "asset-identifiers-data": "private"}
    assert all(c.repo == f"slimissa/{c.name}" for c in cfg.clients)
    assert (cfg.channels.github, cfg.channels.telegram, cfg.channels.email) == (True, False, False)
    assert cfg.policy == Policy()


def test_unknown_key_fails(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="Additional properties"):
        load(_write(tmp_path, REAL + "\n[extra]\nx = 1\n"))
    with pytest.raises(ConfigError, match="clients.iso4217"):
        load(_write(tmp_path, REAL.replace('repo = "slimissa/iso4217"', 'repo = "slimissa/iso4217"\nbranch = "main"')))


def test_bad_visibility_fails(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="visibility"):
        load(_write(tmp_path, REAL.replace('visibility = "private"', 'visibility = "internal"')))


@pytest.mark.parametrize(
    "value,label",
    [
        ("ghp_" + "a" * 10, "ghp_"),
        ("xoxb-123-456", "xoxb-"),
        ("QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVphYmNkZWZn", "base64"),
    ],
)
def test_token_like_value_fails_clearly(tmp_path: Path, value: str, label: str) -> None:
    text = REAL.replace('repo = "slimissa/iso3166"', f'repo = "{value}"')
    with pytest.raises(ConfigError, match=f"possible secret.*clients.iso3166.repo.*{label}") as exc:
        load(_write(tmp_path, text))
    assert value not in str(exc.value)


def test_secret_in_unknown_key_reports_secret_first(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="possible secret.*token"):
        load(_write(tmp_path, REAL + '\n[channels_extra]\ntoken = "ghp_abc"\n'))
    with pytest.raises(ConfigError, match=r"possible secret.*clients.x.notes\[1\]"):
        load(_write(tmp_path, REAL + '\n[clients.x]\nrepo = "a/b"\nvisibility = "public"\nnotes = ["ok", "xoxb-1"]\n'))


def test_policy_overrides_and_invalid_toml(tmp_path: Path) -> None:
    cfg = load(_write(tmp_path, REAL.replace("[policy.streak_needed]", "[policy.streak_needed]\nG1 = 2")))
    assert cfg.policy.streak_needed_for("G1") == 2
    with pytest.raises(ConfigError, match="not valid TOML"):
        load(_write(tmp_path, "[clients\n"))
