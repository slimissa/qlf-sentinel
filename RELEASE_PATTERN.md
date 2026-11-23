# Release pattern

- The version in `VERSION` (mirrored in `pyproject.toml`) changes **only** through `release.sh`,
  which arrives in a later session together with release claims and checksums.
- CI, tooling, documentation or test changes never bump the version by themselves.
- No tag is created by hand; tags are produced by the release script only.
- Until the release script exists, the version stays at its bootstrap value.
