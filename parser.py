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
    if (
        not isinstance(lobby_id, int)
        or isinstance(lobby_id, bool)
        or not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF
    ):
        raise ValueError(f"Steam returned an invalid lobby ID at index {index}")

    data_count = source.get_lobby_data_count(lobby_id)
    if (
        not isinstance(data_count, int)
        or isinstance(data_count, bool)
        or data_count < 0
    ):
        raise ValueError(f"Steam returned an invalid metadata count for lobby {lobby_id}")

    metadata: dict[str, str] = {}
    for metadata_index in range(data_count):
        key, value = source.get_lobby_data_by_index(lobby_id, metadata_index)
        if (
            not isinstance(key, str)
            or not isinstance(value, str)
            or not key
            or "\x00" in key
            or "\x00" in value
        ):
            raise ValueError(
                f"Steam returned an invalid metadata item {metadata_index} "
                f"for lobby {lobby_id}"
            )
        metadata[key] = value

    # GetLobbyOwner is populated only for lobbies the signed-in Steam client
    # has joined or connected to; zero means owner information is unavailable.
    host_steam_id = source.get_lobby_owner(lobby_id)
    if (
        not isinstance(host_steam_id, int)
        or isinstance(host_steam_id, bool)
        or not 0 <= host_steam_id <= 0xFFFFFFFFFFFFFFFF
    ):
        raise ValueError(f"Steam returned an invalid owner ID for lobby {lobby_id}")

    current_players = source.get_lobby_member_count(lobby_id)
    max_players = source.get_lobby_member_limit(lobby_id)
    if (
        not isinstance(current_players, int)
        or isinstance(current_players, bool)
        or current_players < 0
    ):
        raise ValueError(f"Steam returned an invalid player count for lobby {lobby_id}")
    if (
        not isinstance(max_players, int)
        or isinstance(max_players, bool)
        or max_players < 0
    ):
        raise ValueError(f"Steam returned an invalid player limit for lobby {lobby_id}")
    if max_players > 0 and current_players > max_players:
        raise ValueError(
            f"Steam returned {current_players} players for lobby {lobby_id}, "
            f"which exceeds its limit of {max_players}"
        )

    return LobbyInfo(
        lobby_id=lobby_id,
        current_players=current_players,
        max_players=max_players,
        metadata=metadata,
        host_steam_id=host_steam_id,
    )
