# Repository Agent Instructions

Before making project changes, read [README.md](README.md),
[docs/architecture.md](docs/architecture.md), and
[docs/engineering-recommendations.md](docs/engineering-recommendations.md).
Keep changes aligned with the documented component boundaries and the existing
single-process, standard-library architecture.

## Change checks

- Treat `steam_client.py` as the serialized native Steamworks boundary.
- Keep HTTP handlers independent of Steamworks calls and Steam IDs precise as
  decimal strings in browser-facing JSON.
- Keep hosted sessions and companion snapshots in memory.
- Run `python -m unittest discover -s tests -v`.
- Update relevant architecture, API, installation, or packaging documentation
  when behavior or boundaries change.


