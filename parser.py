"""Convert Steam matchmaking lobby data into typed Python objects."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class LobbyInfo:
    lobby_id: int
    current_players: int
    max_players: int
    metadata: dict[str, str]
    host_steam_id: int = 0

    def to_dict(self) -> dict[str, object]:
        # Serialize 64-bit Steam IDs as strings so JavaScript does not lose precision.
        return {
            "lobby_id": str(self.lobby_id),
            "current_players": self.current_players,
            "max_players": self.max_players,
            "metadata": dict(self.metadata),
            "host_steam_id": str(self.host_steam_id) if self.host_steam_id else "",
        }


class LobbyDataSource(Protocol):
    def get_lobby_id(self, index: int) -> int: ...

    def get_lobby_owner(self, lobby_id: int) -> int: ...

    def get_lobby_member_count(self, lobby_id: int) -> int: ...

    def get_lobby_member_limit(self, lobby_id: int) -> int: ...

    def get_lobby_data_count(self, lobby_id: int) -> int: ...

    def get_lobby_data_by_index(self, lobby_id: int, index: int) -> tuple[str, str]: ...


def parse_lobby(source: LobbyDataSource, index: int) -> LobbyInfo:
    """Read an entire lobby, including every indexed metadata key/value pair."""
    lobby_id = source.get_lobby_id(index)
    if lobby_id == 0:
        raise ValueError(f"Steam returned an invalid lobby ID at index {index}")

    data_count = source.get_lobby_data_count(lobby_id)
    if data_count < 0:
        raise ValueError(f"Steam returned an invalid metadata count for lobby {lobby_id}")

    metadata: dict[str, str] = {}
    for metadata_index in range(data_count):
        key, value = source.get_lobby_data_by_index(lobby_id, metadata_index)
        metadata[key] = value

    # GetLobbyOwner is populated only for lobbies the signed-in Steam client
    # has joined or connected to; zero means owner information is unavailable.
    host_steam_id = source.get_lobby_owner(lobby_id)
    return LobbyInfo(
        lobby_id=lobby_id,
        current_players=source.get_lobby_member_count(lobby_id),
        max_players=source.get_lobby_member_limit(lobby_id),
        metadata=metadata,
        host_steam_id=host_steam_id,
    )
