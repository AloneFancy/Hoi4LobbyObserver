"""Minimal ctypes wrapper for Steamworks matchmaking on Windows and macOS."""

from __future__ import annotations

import asyncio
import ctypes
import base64
import ipaddress
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Final

from parser import LobbyInfo, parse_lobby


WORLDWIDE_DISTANCE_FILTER: Final[int] = 3
FRIEND_FLAG_IMMEDIATE: Final[int] = 0x04
PING_LOCATION_SIZE: Final[int] = 512
PING_LOCATION_STRING_SIZE: Final[int] = 1024
PING_LOCATION_CHUNK_SIZE: Final[int] = 240
PING_LOCATION_MAX_AGE_SECONDS: Final[int] = 180
PING_LOCATION_MAX_PARTS: Final[int] = 5
LOCAL_PING_LOCATION_WAIT_SECONDS: Final[float] = 3.0
RELAY_PRESENCE_PREFIX: Final[str] = "hlm_netdiag_"
LOBBY_MATCH_LIST_CALLBACK_ID: Final[int] = 510
LOBBY_ENTER_CALLBACK_ID: Final[int] = 504
LOBBY_DATA_KEY_BUFFER_SIZE: Final[int] = 256
LOBBY_DATA_VALUE_BUFFER_SIZE: Final[int] = 8192
FRIEND_PRESENCE_KEYS: Final[frozenset[str]] = frozenset({"country", "year"})
FRIEND_LOBBY_METADATA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "CSTEAMID",
        "checksum",
        "desc",
        "join_phase",
        "mod",
        "name",
        "password",
        "status",
        "tags",
        "version",
    }
)
LOBBY_ENTER_RESPONSES: Final[dict[int, str]] = {
    1: "Joined the lobby.",
    2: "The lobby no longer exists.",
    3: "You are not allowed to join this lobby.",
    4: "The lobby is full.",
    5: "Steam could not join the lobby.",
    6: "You are banned from this lobby.",
    7: "Your account is limited from joining this lobby.",
    8: "The lobby's group is disabled.",
    9: "Your account is community-banned.",
    10: "A lobby member has blocked you.",
    11: "You have blocked a lobby member.",
    12: "Steam is rate-limiting lobby joins.",
}


class SteamworksError(RuntimeError):
    """Raised when a Steamworks operation cannot be completed."""


class SteamRequestTimeout(SteamworksError):
    """Raised when Steam does not resolve an asynchronous request in time."""


def _parse_game_server_ip(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        address = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError:
        if len(value) > 10 or not value.isascii() or not value.isdecimal():
            return ""
        integer = int(value)
        if not 0 < integer <= 0xFFFFFFFF:
            return ""
        return _format_game_server_ip(integer)
    return "" if address.is_unspecified else str(address)


def _format_game_server_ip(value: int) -> str:
    """Format Steam's host-order IPv4 integer as dotted decimal."""
    if not 0 < value <= 0xFFFFFFFF:
        return ""
    address = ipaddress.IPv4Address(struct.pack("!I", value))
    return "" if address.is_unspecified else str(address)


def _ping_advertised_host(address: str) -> dict[str, object]:
    """Send one ICMP echo to an advertised IPv4 address and report its RTT."""
    result: dict[str, object] = {
        "direct_ping_ms": None,
        "direct_ping_status": "no_address",
    }
    if not address:
        return result
    try:
        target = str(ipaddress.IPv4Address(address))
    except ipaddress.AddressValueError:
        result["direct_ping_status"] = "invalid_address"
        return result

    if os.name == "nt":
        command = ["ping", "-n", "1", "-w", "1200", target]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    elif sys.platform == "darwin":
        # macOS ping measures -W in milliseconds; Linux measures it in seconds.
        command = ["ping", "-c", "1", "-W", "1200", target]
        creationflags = 0
    else:
        command = ["ping", "-c", "1", "-W", "1", target]
        creationflags = 0
    try:
        response = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=2.5,
            check=False,
            creationflags=creationflags,
        )
    except FileNotFoundError:
        result["direct_ping_status"] = "utility_unavailable"
        return result
    except subprocess.TimeoutExpired:
        result["direct_ping_status"] = "no_reply"
        return result
    except OSError:
        result["direct_ping_status"] = "error"
        return result

    if response.returncode != 0:
        result["direct_ping_status"] = "no_reply"
        return result

    output = f"{response.stdout}\n{response.stderr}"
    match = re.search(
        r"\btime\s*([=<])\s*(\d+(?:[.,]\d+)?)\s*ms\b",
        output,
        re.IGNORECASE,
    )
    if match is None:
        result["direct_ping_status"] = "reply_rtt_unavailable"
        return result

    milliseconds = float(match.group(2).replace(",", "."))
    if match.group(1) == "<":
        milliseconds = min(milliseconds, 0.5)
    result["direct_ping_ms"] = int(round(milliseconds))
    result["direct_ping_status"] = "reply"
    return result


class _LobbyMatchListResult(ctypes.Structure):
    _fields_ = [("lobbies_matching", ctypes.c_uint32)]


class _LobbyEnterResult(ctypes.Structure):
    _fields_ = [
        ("lobby_id", ctypes.c_uint64),
        ("chat_permissions", ctypes.c_uint32),
        ("locked", ctypes.c_bool),
        ("enter_response", ctypes.c_uint32),
    ]


class _FriendGameInfo(ctypes.Structure):
    _fields_ = [
        ("game_id", ctypes.c_uint64),
        ("game_ip", ctypes.c_uint32),
        ("game_port", ctypes.c_uint16),
        ("query_port", ctypes.c_uint16),
        ("lobby_id", ctypes.c_uint64),
    ]


class SteamClient:
    """Owns the Steam API lifetime and provides lobby list queries."""

    @staticmethod
    def _clear_inherited_steam_app_id() -> None:
        os.environ.pop("SteamAppId", None)

    def __init__(self, timeout_seconds: float = 30.0) -> None:
        if sys.platform == "win32":
            self._runtime_filename = "steam_api64.dll"
        elif sys.platform == "darwin":
            self._runtime_filename = "libsteam_api.dylib"
        else:
            raise SteamworksError(
                "The Steamworks ctypes wrapper supports Windows and macOS only."
            )

        search_dirs: list[Path] = [Path.cwd()]
        if getattr(sys, "frozen", False):
            search_dirs.append(Path(sys.executable).resolve().parent)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            search_dirs.append(Path(meipass))
        search_dirs.append(Path(__file__).resolve().parent)

        appid_path = next(
            (d / "steam_appid.txt" for d in search_dirs if (d / "steam_appid.txt").is_file()),
            None,
        )
        if appid_path is None:
            raise SteamworksError(
                f"Missing steam_appid.txt in {search_dirs[0]} or beside the application."
            )
        # Steamworks reads steam_appid.txt from the process working directory.
        if appid_path.parent != Path.cwd():
            os.chdir(appid_path.parent)
        try:
            app_id_text = appid_path.read_text(encoding="ascii").strip()
        except OSError as error:
            raise SteamworksError(f"Could not read {appid_path}: {error}") from error
        if not app_id_text.isascii() or not app_id_text.isdecimal():
            raise SteamworksError(
                f"{appid_path} must contain a numeric Steam AppID; found {app_id_text!r}."
            )
        app_id = int(app_id_text)
        if not 0 < app_id <= 0xFFFFFFFF:
            raise SteamworksError(
                f"{appid_path} must contain a positive 32-bit Steam AppID; "
                f"found {app_id_text!r}."
            )
        self.app_id = app_id
        # A relaunch must use this config, not a stale SteamAppId inherited from
        # the previous Steam game or monitor process.
        self._clear_inherited_steam_app_id()
        game_name_path = appid_path.with_name("game_name.txt")
        try:
            game_name = game_name_path.read_text(encoding="utf-8-sig").strip()
        except OSError as error:
            raise SteamworksError(
                f"Could not read game name from {game_name_path}: {error}"
            ) from error
        if not game_name:
            raise SteamworksError(f"{game_name_path} must contain the game name.")
        self.game_name = game_name

        runtime_dirs: list[Path] = []
        if getattr(sys, "frozen", False):
            runtime_dirs.append(Path(sys.executable).resolve().parent)
        runtime_dirs.append(Path(__file__).resolve().parent)
        runtime_dirs.append(Path.cwd())
        if meipass:
            runtime_dirs.append(Path(meipass))

        runtime_path = next(
            (
                d / self._runtime_filename
                for d in runtime_dirs
                if (d / self._runtime_filename).is_file()
            ),
            None,
        )
        if runtime_path is None:
            expected = runtime_dirs[0] / self._runtime_filename
            raise SteamworksError(
                f"Missing {expected}. Copy {self._runtime_filename} beside "
                "the application."
            )

        try:
            self._api = ctypes.CDLL(str(runtime_path))
        except OSError as error:
            raise SteamworksError(f"Could not load {runtime_path}: {error}") from error

        self._timeout_seconds = timeout_seconds
        self._initialized = False
        try:
            self._configure_functions()
        except AttributeError as error:
            raise SteamworksError(
                f"{runtime_path} does not export the expected Steamworks API symbols: {error}. "
                f"Use an unmodified Steamworks SDK {self._runtime_filename}."
            ) from error

    def _resolve_first_export(self, *names: str):
        for name in names:
            if hasattr(self._api, name):
                return getattr(self._api, name)
        raise SteamworksError(
            f"{self._runtime_filename} does not export any of: {', '.join(names)}."
        )

    def _configure_functions(self) -> None:
        api = self._api
        self._has_init_flat = hasattr(api, "SteamAPI_InitFlat")
        self._has_init = hasattr(api, "SteamAPI_Init")
        if self._has_init_flat:
            api.SteamAPI_InitFlat.argtypes = [ctypes.POINTER(ctypes.c_char)]
            api.SteamAPI_InitFlat.restype = ctypes.c_int
        if self._has_init:
            api.SteamAPI_Init.argtypes = []
            api.SteamAPI_Init.restype = ctypes.c_bool
        if not self._has_init_flat and not self._has_init:
            raise SteamworksError(
                f"{self._runtime_filename} exports neither SteamAPI_InitFlat "
                "nor SteamAPI_Init."
            )
        api.SteamAPI_Shutdown.argtypes = []
        api.SteamAPI_Shutdown.restype = None
        api.SteamAPI_RunCallbacks.argtypes = []
        api.SteamAPI_RunCallbacks.restype = None
        api.SteamAPI_IsSteamRunning.argtypes = []
        api.SteamAPI_IsSteamRunning.restype = ctypes.c_bool

        self._get_matchmaking = self._resolve_first_export(
            "SteamAPI_SteamMatchmaking_v009"
        )
        self._get_matchmaking.argtypes = []
        self._get_matchmaking.restype = ctypes.c_void_p

        self._get_utils = self._resolve_first_export(
            "SteamAPI_SteamUtils_v011",
            "SteamAPI_SteamUtils_v010",
        )
        self._get_utils.argtypes = []
        self._get_utils.restype = ctypes.c_void_p
        self._get_utils_app_id = self._resolve_first_export(
            "SteamAPI_ISteamUtils_GetAppID"
        )
        self._get_utils_app_id.argtypes = [ctypes.c_void_p]
        self._get_utils_app_id.restype = ctypes.c_uint32

        self._get_friends = self._resolve_first_export(
            "SteamAPI_SteamFriends_v018",
            "SteamAPI_SteamFriends_v017",
            "SteamAPI_SteamFriends_v016",
            "SteamAPI_SteamFriends_v015",
        )
        self._get_friends.argtypes = []
        self._get_friends.restype = ctypes.c_void_p

        self._get_networking_utils = getattr(
            api, "SteamAPI_SteamNetworkingUtils_v004", None
        )
        if self._get_networking_utils is not None:
            self._get_networking_utils.argtypes = []
            self._get_networking_utils.restype = ctypes.c_void_p

        self._get_user = self._resolve_first_export(
            "SteamAPI_SteamUser_v023",
            "SteamAPI_SteamUser_v022",
            "SteamAPI_SteamUser_v021",
            "SteamAPI_SteamUser_v020",
        )
        self._get_user.argtypes = []
        self._get_user.restype = ctypes.c_void_p

        api.SteamAPI_ISteamUser_GetSteamID.argtypes = [ctypes.c_void_p]
        api.SteamAPI_ISteamUser_GetSteamID.restype = ctypes.c_uint64
        api.SteamAPI_ISteamFriends_GetPersonaName.argtypes = [ctypes.c_void_p]
        api.SteamAPI_ISteamFriends_GetPersonaName.restype = ctypes.c_char_p
        api.SteamAPI_ISteamFriends_GetFriendPersonaName.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
        ]
        api.SteamAPI_ISteamFriends_GetFriendPersonaName.restype = ctypes.c_char_p
        api.SteamAPI_ISteamFriends_GetFriendCount.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
        ]
        api.SteamAPI_ISteamFriends_GetFriendCount.restype = ctypes.c_int
        api.SteamAPI_ISteamFriends_GetFriendByIndex.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
        ]
        api.SteamAPI_ISteamFriends_GetFriendByIndex.restype = ctypes.c_uint64
        api.SteamAPI_ISteamFriends_GetFriendGamePlayed.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.POINTER(_FriendGameInfo),
        ]
        api.SteamAPI_ISteamFriends_GetFriendGamePlayed.restype = ctypes.c_bool
        api.SteamAPI_ISteamFriends_GetFriendRichPresenceKeyCount.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
        ]
        api.SteamAPI_ISteamFriends_GetFriendRichPresenceKeyCount.restype = ctypes.c_int
        api.SteamAPI_ISteamFriends_GetFriendRichPresenceKeyByIndex.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_int,
        ]
        api.SteamAPI_ISteamFriends_GetFriendRichPresenceKeyByIndex.restype = (
            ctypes.c_char_p
        )
        api.SteamAPI_ISteamFriends_GetFriendRichPresence.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_char_p,
        ]
        api.SteamAPI_ISteamFriends_GetFriendRichPresence.restype = ctypes.c_char_p
        self._set_rich_presence = getattr(
            api, "SteamAPI_ISteamFriends_SetRichPresence", None
        )
        if self._set_rich_presence is not None:
            self._set_rich_presence.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_char_p,
            ]
            self._set_rich_presence.restype = ctypes.c_bool
        api.SteamAPI_ISteamFriends_GetMediumFriendAvatar.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
        ]
        api.SteamAPI_ISteamFriends_GetMediumFriendAvatar.restype = ctypes.c_int

        self._get_local_ping_location = getattr(
            api, "SteamAPI_ISteamNetworkingUtils_GetLocalPingLocation", None
        )
        self._convert_ping_location_to_string = getattr(
            api, "SteamAPI_ISteamNetworkingUtils_ConvertPingLocationToString", None
        )
        self._parse_ping_location_string = getattr(
            api, "SteamAPI_ISteamNetworkingUtils_ParsePingLocationString", None
        )
        self._estimate_ping_time_between_locations = getattr(
            api,
            "SteamAPI_ISteamNetworkingUtils_EstimatePingTimeBetweenTwoLocations",
            None,
        )
        self._init_relay_network_access = getattr(
            api, "SteamAPI_ISteamNetworkingUtils_InitRelayNetworkAccess", None
        )
        if self._get_local_ping_location is not None:
            self._get_local_ping_location.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            self._get_local_ping_location.restype = ctypes.c_float
        if self._convert_ping_location_to_string is not None:
            self._convert_ping_location_to_string.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_int,
            ]
            self._convert_ping_location_to_string.restype = None
        if self._parse_ping_location_string is not None:
            self._parse_ping_location_string.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_void_p,
            ]
            self._parse_ping_location_string.restype = ctypes.c_bool
        if self._estimate_ping_time_between_locations is not None:
            self._estimate_ping_time_between_locations.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            self._estimate_ping_time_between_locations.restype = ctypes.c_int
        if self._init_relay_network_access is not None:
            self._init_relay_network_access.argtypes = [ctypes.c_void_p]
            self._init_relay_network_access.restype = None
        api.SteamAPI_ISteamUtils_GetImageSize.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_uint32),
        ]
        api.SteamAPI_ISteamUtils_GetImageSize.restype = ctypes.c_bool
        api.SteamAPI_ISteamUtils_GetImageRGBA.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_int,
        ]
        api.SteamAPI_ISteamUtils_GetImageRGBA.restype = ctypes.c_bool

        self._get_lobby_member_count = self._resolve_first_export(
            "SteamAPI_ISteamMatchmaking_GetNumLobbyMembers",
            "SteamAPI_ISteamMatchmaking_GetLobbyMemberCount",
        )
        self._get_lobby_member_count.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
        self._get_lobby_member_count.restype = ctypes.c_int

        matchmaking_functions = {
            "SteamAPI_ISteamMatchmaking_AddRequestLobbyListDistanceFilter": (
                None,
                [ctypes.c_void_p, ctypes.c_int],
            ),
            "SteamAPI_ISteamMatchmaking_AddRequestLobbyListFilterSlotsAvailable": (
                None,
                [ctypes.c_void_p, ctypes.c_int],
            ),
            "SteamAPI_ISteamMatchmaking_JoinLobby": (
                ctypes.c_uint64,
                [ctypes.c_void_p, ctypes.c_uint64],
            ),
            "SteamAPI_ISteamMatchmaking_GetLobbyOwner": (
                ctypes.c_uint64,
                [ctypes.c_void_p, ctypes.c_uint64],
            ),
            "SteamAPI_ISteamMatchmaking_GetLobbyMemberByIndex": (
                ctypes.c_uint64,
                [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_int],
            ),
            "SteamAPI_ISteamMatchmaking_LeaveLobby": (
                None,
                [ctypes.c_void_p, ctypes.c_uint64],
            ),
            "SteamAPI_ISteamMatchmaking_RequestLobbyList": (
                ctypes.c_uint64,
                [ctypes.c_void_p],
            ),
            "SteamAPI_ISteamMatchmaking_GetLobbyByIndex": (
                ctypes.c_uint64,
                [ctypes.c_void_p, ctypes.c_int],
            ),
            "SteamAPI_ISteamMatchmaking_GetLobbyMemberLimit": (
                ctypes.c_int,
                [ctypes.c_void_p, ctypes.c_uint64],
            ),
            "SteamAPI_ISteamMatchmaking_GetLobbyDataCount": (
                ctypes.c_int,
                [ctypes.c_void_p, ctypes.c_uint64],
            ),
            "SteamAPI_ISteamMatchmaking_RequestLobbyData": (
                ctypes.c_bool,
                [ctypes.c_void_p, ctypes.c_uint64],
            ),
            "SteamAPI_ISteamMatchmaking_GetLobbyDataByIndex": (
                ctypes.c_bool,
                [
                    ctypes.c_void_p,
                    ctypes.c_uint64,
                    ctypes.c_int,
                    ctypes.POINTER(ctypes.c_char),
                    ctypes.c_int,
                    ctypes.POINTER(ctypes.c_char),
                    ctypes.c_int,
                ],
            ),
        }
        for name, (return_type, argument_types) in matchmaking_functions.items():
            function = getattr(api, name)
            function.argtypes = argument_types
            function.restype = return_type

        if hasattr(api, "SteamAPI_ISteamMatchmaking_GetLobbyGameServer"):
            api.SteamAPI_ISteamMatchmaking_GetLobbyGameServer.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint64,
                ctypes.POINTER(ctypes.c_uint32),
                ctypes.POINTER(ctypes.c_uint16),
                ctypes.POINTER(ctypes.c_uint64),
            ]
            api.SteamAPI_ISteamMatchmaking_GetLobbyGameServer.restype = ctypes.c_bool

        api.SteamAPI_ISteamUtils_IsAPICallCompleted.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.POINTER(ctypes.c_bool),
        ]
        api.SteamAPI_ISteamUtils_IsAPICallCompleted.restype = ctypes.c_bool
        api.SteamAPI_ISteamUtils_GetAPICallResult.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_bool),
        ]
        api.SteamAPI_ISteamUtils_GetAPICallResult.restype = ctypes.c_bool

    def initialize(self) -> None:
        if not self._api.SteamAPI_IsSteamRunning():
            raise SteamworksError("The Steam client is not running.")
        if self._has_init_flat:
            err_msg = ctypes.create_string_buffer(1024)
            init_result = self._api.SteamAPI_InitFlat(err_msg)
            if init_result != 0:
                detail = err_msg.value.decode("utf-8", errors="replace").strip()
                suffix = f" ({detail})" if detail else ""
                raise SteamworksError(
                    f"SteamAPI_InitFlat failed with code {init_result}{suffix}. "
                    f"Sign in to Steam and verify access to {self.game_name} "
                    f"(AppID {self.app_id}), then retry."
                )
        elif not self._api.SteamAPI_Init():
            raise SteamworksError(
                f"SteamAPI_Init failed. Sign in to Steam and verify access to "
                f"{self.game_name} (AppID {self.app_id}), then retry."
            )
        self._initialized = True
        self._matchmaking = self._get_matchmaking()
        self._utils = self._get_utils()
        self._friends = self._get_friends()
        self._user = self._get_user()
        self._networking_utils = (
            self._get_networking_utils()
            if self._get_networking_utils is not None
            else None
        )
        if not self._matchmaking or not self._utils or not self._friends or not self._user:
            self.close()
            raise SteamworksError(
                "Steamworks matchmaking, friends, user, or utilities interface is unavailable."
            )
        runtime_app_id = self._get_utils_app_id(self._utils)
        if runtime_app_id != self.app_id:
            self.close()
            raise SteamworksError(
                f"Steamworks initialized for AppID {runtime_app_id}, but "
                f"{self.game_name} (AppID {self.app_id}) is selected. "
                f"Close any running game for AppID {runtime_app_id} and retry."
            )
        self._relay_diagnostics_available = bool(
            self._networking_utils
            and self._set_rich_presence
            and self._get_local_ping_location
            and self._convert_ping_location_to_string
            and self._parse_ping_location_string
            and self._estimate_ping_time_between_locations
            and self._init_relay_network_access
        )

    def close(self) -> None:
        if self._initialized:
            self._api.SteamAPI_Shutdown()
            self._initialized = False

    def _ensure_connected(self) -> None:
        if not self._api.SteamAPI_IsSteamRunning():
            raise SteamworksError("The Steam client disconnected.")

    def _start_lobby_list_request(self) -> int:
        if not self._initialized:
            raise SteamworksError("Steamworks has not been initialized.")
        self._ensure_connected()

        self._api.SteamAPI_ISteamMatchmaking_AddRequestLobbyListDistanceFilter(
            self._matchmaking, WORLDWIDE_DISTANCE_FILTER
        )
        self._api.SteamAPI_ISteamMatchmaking_AddRequestLobbyListFilterSlotsAvailable(
            self._matchmaking, 0
        )
        call_handle = self._api.SteamAPI_ISteamMatchmaking_RequestLobbyList(
            self._matchmaking
        )
        if call_handle == 0:
            raise SteamworksError("Steam did not accept the lobby-list request.")
        return int(call_handle)

    def _poll_lobby_list_once(self, call_handle: int) -> list[LobbyInfo] | None:
        self._ensure_connected()
        self._api.SteamAPI_RunCallbacks()
        failed = ctypes.c_bool(False)
        complete = self._api.SteamAPI_ISteamUtils_IsAPICallCompleted(
            self._utils, call_handle, ctypes.byref(failed)
        )
        if not complete:
            return None
        if failed.value:
            raise SteamworksError("Steam failed to resolve the lobby-list request.")
        result = _LobbyMatchListResult()
        failed.value = False
        result_available = self._api.SteamAPI_ISteamUtils_GetAPICallResult(
            self._utils,
            call_handle,
            ctypes.byref(result),
            ctypes.sizeof(result),
            LOBBY_MATCH_LIST_CALLBACK_ID,
            ctypes.byref(failed),
        )
        if not result_available or failed.value:
            raise SteamworksError("Steam returned an invalid lobby-list result.")
        return [parse_lobby(self, i) for i in range(result.lobbies_matching)]

    def query_lobbies_sync(self) -> list[LobbyInfo]:
        call_handle = self._start_lobby_list_request()
        deadline = time.monotonic() + self._timeout_seconds
        while True:
            lobbies = self._poll_lobby_list_once(call_handle)
            if lobbies is not None:
                return lobbies
            if time.monotonic() >= deadline:
                raise SteamRequestTimeout(
                    f"Steam did not respond to the lobby-list request within "
                    f"{self._timeout_seconds:g} seconds."
                )
            time.sleep(0.1)

    def join_lobby(self, lobby_id: int) -> tuple[bool, str]:
        if not isinstance(lobby_id, int) or isinstance(lobby_id, bool):
            raise ValueError("Lobby ID must be an integer.")
        if not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Lobby ID must be a positive 64-bit integer.")
        if not self._initialized:
            raise SteamworksError("Steamworks has not been initialized.")
        self._ensure_connected()

        call_handle = self._api.SteamAPI_ISteamMatchmaking_JoinLobby(
            self._matchmaking, lobby_id
        )
        if call_handle == 0:
            raise SteamworksError("Steam did not accept the lobby-join request.")

        deadline = time.monotonic() + self._timeout_seconds
        while True:
            self._ensure_connected()
            self._api.SteamAPI_RunCallbacks()
            failed = ctypes.c_bool(False)
            complete = self._api.SteamAPI_ISteamUtils_IsAPICallCompleted(
                self._utils, call_handle, ctypes.byref(failed)
            )
            if complete:
                if failed.value:
                    raise SteamworksError("Steam failed to resolve the lobby-join request.")
                result = _LobbyEnterResult()
                failed.value = False
                result_available = self._api.SteamAPI_ISteamUtils_GetAPICallResult(
                    self._utils,
                    call_handle,
                    ctypes.byref(result),
                    ctypes.sizeof(result),
                    LOBBY_ENTER_CALLBACK_ID,
                    ctypes.byref(failed),
                )
                if not result_available or failed.value:
                    raise SteamworksError("Steam returned an invalid lobby-join result.")
                if result.lobby_id != lobby_id:
                    raise SteamworksError(
                        f"Steam returned lobby {result.lobby_id} for join request "
                        f"{lobby_id}."
                    )
                response = int(result.enter_response)
                return (
                    response == 1,
                    LOBBY_ENTER_RESPONSES.get(
                        response, f"Steam returned an unknown lobby-join response ({response})."
                    ),
                )
            if time.monotonic() >= deadline:
                raise SteamRequestTimeout(
                    f"Steam did not respond to the lobby-join request within "
                    f"{self._timeout_seconds:g} seconds."
                )
            time.sleep(0.1)

    async def query_lobbies(self) -> list[LobbyInfo]:
        call_handle = self._start_lobby_list_request()
        deadline = asyncio.get_running_loop().time() + self._timeout_seconds
        while True:
            lobbies = self._poll_lobby_list_once(call_handle)
            if lobbies is not None:
                return lobbies
            if asyncio.get_running_loop().time() >= deadline:
                raise SteamRequestTimeout(
                    f"Steam did not respond to the lobby-list request within "
                    f"{self._timeout_seconds:g} seconds."
                )
            await asyncio.sleep(0.1)

    def get_lobby_id(self, index: int) -> int:
        return int(
            self._api.SteamAPI_ISteamMatchmaking_GetLobbyByIndex(
                self._matchmaking, index
            )
        )

    def get_lobby_owner(self, lobby_id: int) -> int:
        # Steam only exposes an owner ID for lobbies this client has joined.
        return int(
            self._api.SteamAPI_ISteamMatchmaking_GetLobbyOwner(
                self._matchmaking, lobby_id
            )
        )

    def get_profile_info(self, steam_id: int) -> dict[str, object]:
        if not self._initialized:
            raise SteamworksError("Steamworks has not been initialized.")
        self._ensure_connected()

        name_bytes = self._api.SteamAPI_ISteamFriends_GetFriendPersonaName(
            self._friends, steam_id
        )
        name = (
            name_bytes.decode("utf-8", errors="replace").strip()
            if isinstance(name_bytes, bytes)
            else ""
        )

        image_handle = int(
            self._api.SteamAPI_ISteamFriends_GetMediumFriendAvatar(
                self._friends, steam_id
            )
        )
        width = ctypes.c_uint32()
        height = ctypes.c_uint32()
        rgba_base64 = ""
        if image_handle != 0:
            sized = self._api.SteamAPI_ISteamUtils_GetImageSize(
                self._utils,
                image_handle,
                ctypes.byref(width),
                ctypes.byref(height),
            )
            if sized and width.value > 0 and height.value > 0:
                rgba = (ctypes.c_uint8 * (width.value * height.value * 4))()
                copied = self._api.SteamAPI_ISteamUtils_GetImageRGBA(
                    self._utils,
                    image_handle,
                    rgba,
                    len(rgba),
                )
                if copied:
                    rgba_base64 = base64.b64encode(bytes(rgba)).decode("ascii")

        return {
            "name": name,
            "avatar_rgba": rgba_base64,
            "avatar_width": width.value,
            "avatar_height": height.value,
        }

    def get_friend_lobbies(self) -> dict[str, object]:
        if not self._initialized:
            raise SteamworksError("Steamworks has not been initialized.")
        self._ensure_connected()

        account_id = int(
            self._api.SteamAPI_ISteamUser_GetSteamID(self._user)
        )
        if account_id == 0:
            raise SteamworksError("Steam did not provide the signed-in account ID.")
        account_name_bytes = self._api.SteamAPI_ISteamFriends_GetPersonaName(
            self._friends
        )
        account_name = (
            account_name_bytes.decode("utf-8", errors="replace").strip()
            if isinstance(account_name_bytes, bytes)
            else ""
        )

        friend_count = int(
            self._api.SteamAPI_ISteamFriends_GetFriendCount(
                self._friends, FRIEND_FLAG_IMMEDIATE
            )
        )
        if friend_count < 0:
            raise SteamworksError("Steam could not read the signed-in user's friends.")

        friends: list[dict[str, object]] = []
        for index in range(friend_count):
            friend_id = int(
                self._api.SteamAPI_ISteamFriends_GetFriendByIndex(
                    self._friends, index, FRIEND_FLAG_IMMEDIATE
                )
            )
            if friend_id == 0:
                continue

            game_info = _FriendGameInfo()
            is_playing = self._api.SteamAPI_ISteamFriends_GetFriendGamePlayed(
                self._friends, friend_id, ctypes.byref(game_info)
            )
            if not is_playing or (game_info.game_id & 0xFFFFFF) != self.app_id:
                continue

            presence = self._get_friend_presence(friend_id)
            lobby_id = int(game_info.lobby_id)
            friend: dict[str, object] = {
                "steam_id": str(friend_id),
                **self.get_profile_info(friend_id),
                "presence": presence,
                "lobby_id": str(lobby_id) if lobby_id else "",
                "lobby_metadata": {},
                "lobby_metadata_error": "",
            }
            if lobby_id:
                try:
                    friend["lobby_metadata"] = self._request_lobby_metadata(lobby_id)
                except SteamworksError as error:
                    friend["lobby_metadata_error"] = str(error)
            friends.append(friend)

        return {
            "status": "ok",
            "account": {
                "steam_id": str(account_id),
                "name": account_name,
            },
            "friend_count": friend_count,
            "friends": friends,
        }

    def _get_friend_presence(self, steam_id: int) -> dict[str, str]:
        presence: dict[str, str] = {}
        key_count = int(
            self._api.SteamAPI_ISteamFriends_GetFriendRichPresenceKeyCount(
                self._friends, steam_id
            )
        )
        if key_count < 0:
            raise SteamworksError(
                f"Steam returned an invalid Rich Presence key count for friend {steam_id}."
            )
        for index in range(key_count):
            key_bytes = (
                self._api.SteamAPI_ISteamFriends_GetFriendRichPresenceKeyByIndex(
                    self._friends, steam_id, index
                )
            )
            if not isinstance(key_bytes, bytes):
                continue
            key = key_bytes.decode("utf-8", errors="replace")
            if key not in FRIEND_PRESENCE_KEYS:
                continue
            value_bytes = self._api.SteamAPI_ISteamFriends_GetFriendRichPresence(
                self._friends, steam_id, key_bytes
            )
            if isinstance(value_bytes, bytes):
                value = value_bytes.decode("utf-8", errors="replace").strip()
                if value:
                    presence[key] = value[:256]
        return presence

    def _ensure_relay_diagnostics(self) -> None:
        if not self._initialized:
            raise SteamworksError("Steamworks has not been initialized.")
        if not getattr(self, "_relay_diagnostics_available", False):
            raise SteamworksError(
                "This Steamworks SDK does not expose the relay diagnostic APIs."
            )
        self._ensure_connected()

    def get_local_ping_location_string(self) -> str:
        self._ensure_relay_diagnostics()
        self._api.SteamAPI_RunCallbacks()
        self._init_relay_network_access(self._networking_utils)

        location = ctypes.create_string_buffer(PING_LOCATION_SIZE)
        age_seconds = float(
            self._get_local_ping_location(
                self._networking_utils, ctypes.byref(location)
            )
        )
        if age_seconds < 0:
            return ""

        serialized = ctypes.create_string_buffer(PING_LOCATION_STRING_SIZE)
        self._convert_ping_location_to_string(
            self._networking_utils,
            ctypes.byref(location),
            serialized,
            len(serialized),
        )
        if not serialized.value:
            raise SteamworksError("Steam could not serialize its relay ping location.")
        try:
            marker = serialized.value.decode("ascii")
        except UnicodeDecodeError as error:
            raise SteamworksError(
                "Steam returned a non-ASCII relay ping location."
            ) from error
        if len(marker) >= PING_LOCATION_STRING_SIZE:
            raise SteamworksError("Steam returned an oversized relay ping location.")
        return marker

    def publish_relay_location(self, lobby_id: int) -> bool:
        self._ensure_relay_diagnostics()
        if not isinstance(lobby_id, int) or isinstance(lobby_id, bool):
            raise ValueError("Lobby ID must be an integer.")
        if not 0 < lobby_id <= 0xFFFFFFFFFFFFFFFF:
            raise ValueError("Lobby ID must be a positive 64-bit integer.")

        marker = self.get_local_ping_location_string()
        if not marker:
            return False
        encoded_marker = marker.encode("ascii")
        parts = [
            encoded_marker[index : index + PING_LOCATION_CHUNK_SIZE]
            for index in range(0, len(encoded_marker), PING_LOCATION_CHUNK_SIZE)
        ]
        if not 1 <= len(parts) <= PING_LOCATION_MAX_PARTS:
            raise SteamworksError("Steam returned an invalid relay ping location size.")

        self._set_network_diagnostic_presence("active", "0")
        self._set_network_diagnostic_presence("lobby", str(lobby_id))
        self._set_network_diagnostic_presence("updated", str(int(time.time())))
        self._set_network_diagnostic_presence("parts", str(len(parts)))
        for index, part in enumerate(parts):
            self._set_network_diagnostic_presence(
                f"location{index}", part.decode("ascii")
            )
        self._set_network_diagnostic_presence("active", "1")
        return True

    def stop_relay_location_sharing(self) -> None:
        self._ensure_relay_diagnostics()
        self._set_network_diagnostic_presence("active", "0")

    def _set_network_diagnostic_presence(self, name: str, value: str) -> None:
        if not self._set_rich_presence(
            self._friends,
            f"{RELAY_PRESENCE_PREFIX}{name}".encode("ascii"),
            value.encode("ascii"),
        ):
            raise SteamworksError(
                f"Steam rejected the network diagnostic Rich Presence field {name!r}."
            )

    def _get_network_diagnostic_presence(self, steam_id: int) -> dict[str, str]:
        presence: dict[str, str] = {}
        for name in ("active", "lobby", "updated", "parts"):
            presence[name] = self._get_friend_rich_presence_value(
                steam_id, f"{RELAY_PRESENCE_PREFIX}{name}"
            )
        try:
            part_count = int(presence["parts"])
        except ValueError:
            return presence
        if 1 <= part_count <= PING_LOCATION_MAX_PARTS:
            for index in range(part_count):
                presence[f"location{index}"] = self._get_friend_rich_presence_value(
                    steam_id, f"{RELAY_PRESENCE_PREFIX}location{index}"
                )
        return presence

    def _get_friend_rich_presence_value(self, steam_id: int, key: str) -> str:
        value_bytes = self._api.SteamAPI_ISteamFriends_GetFriendRichPresence(
            self._friends, steam_id, key.encode("ascii")
        )
        if not isinstance(value_bytes, bytes):
            return ""
        try:
            return value_bytes.decode("ascii").strip()[:PING_LOCATION_STRING_SIZE]
        except UnicodeDecodeError:
            return ""

    @staticmethod
    def _read_shared_ping_location(
        presence: dict[str, str],
        lobby_id: int,
        *,
        now: int | None = None,
    ) -> tuple[str, str]:
        if presence.get("active") != "1":
            return "", "host_not_sharing"
        if presence.get("lobby") != str(lobby_id):
            return "", "lobby_mismatch"
        updated_text = presence.get("updated", "")
        if (
            not updated_text
            or len(updated_text) > 12
            or not updated_text.isascii()
            or not updated_text.isdecimal()
        ):
            return "", "invalid_host_location"
        updated = int(updated_text)
        current_time = int(time.time()) if now is None else now
        age = current_time - updated
        if age < -60 or age > PING_LOCATION_MAX_AGE_SECONDS:
            return "", "host_location_expired"
        try:
            part_count = int(presence.get("parts", ""))
        except ValueError:
            return "", "invalid_host_location"
        if not 1 <= part_count <= PING_LOCATION_MAX_PARTS:
            return "", "invalid_host_location"
        parts = [presence.get(f"location{index}", "") for index in range(part_count)]
        if any(not part or len(part) > PING_LOCATION_CHUNK_SIZE for part in parts):
            return "", "invalid_host_location"
        marker = "".join(parts)
        if len(marker) >= PING_LOCATION_STRING_SIZE:
            return "", "invalid_host_location"
        return marker, "ready"

    def estimate_host_relay_ping(
        self, host_steam_id: int, lobby_id: int
    ) -> dict[str, object]:
        result: dict[str, object] = {
            "relay_estimate_ms": None,
            "relay_estimate_status": "host_not_sharing",
        }
        if not getattr(self, "_relay_diagnostics_available", False):
            result["relay_estimate_status"] = "unsupported"
            return result
        presence = self._get_network_diagnostic_presence(host_steam_id)
        marker, status = self._read_shared_ping_location(presence, lobby_id)
        if status != "ready":
            result["relay_estimate_status"] = status
            return result

        self._ensure_relay_diagnostics()
        self._api.SteamAPI_RunCallbacks()
        self._init_relay_network_access(self._networking_utils)
        host_location = ctypes.create_string_buffer(PING_LOCATION_SIZE)
        if not self._parse_ping_location_string(
            self._networking_utils,
            marker.encode("ascii"),
            ctypes.byref(host_location),
        ):
            result["relay_estimate_status"] = "invalid_host_location"
            return result
        deadline = time.monotonic() + LOCAL_PING_LOCATION_WAIT_SECONDS
        while True:
            local_location = ctypes.create_string_buffer(PING_LOCATION_SIZE)
            local_age = float(
                self._get_local_ping_location(
                    self._networking_utils, ctypes.byref(local_location)
                )
            )
            if local_age >= 0:
                break
            if time.monotonic() >= deadline:
                result["relay_estimate_status"] = "local_location_unavailable"
                return result
            self._api.SteamAPI_RunCallbacks()
            time.sleep(0.1)
        estimate = int(
            self._estimate_ping_time_between_locations(
                self._networking_utils,
                ctypes.byref(local_location),
                ctypes.byref(host_location),
            )
        )
        if estimate < 0:
            result["relay_estimate_status"] = "estimate_unavailable"
            return result
        result["relay_estimate_ms"] = estimate
        result["relay_estimate_status"] = "estimated"
        return result

    def _request_lobby_metadata(self, lobby_id: int) -> dict[str, str]:
        if not self._api.SteamAPI_ISteamMatchmaking_RequestLobbyData(
            self._matchmaking, lobby_id
        ):
            raise SteamworksError(
                f"Steam could not request metadata for lobby {lobby_id}."
            )

        deadline = time.monotonic() + min(self._timeout_seconds, 3.0)
        while True:
            self._ensure_connected()
            self._api.SteamAPI_RunCallbacks()
            data_count = self.get_lobby_data_count(lobby_id)
            if data_count < 0:
                raise SteamworksError(
                    f"Steam returned an invalid metadata count for lobby {lobby_id}."
                )
            if data_count > 0:
                metadata: dict[str, str] = {}
                for index in range(data_count):
                    key, value = self.get_lobby_data_by_index(lobby_id, index)
                    if key in FRIEND_LOBBY_METADATA_KEYS:
                        metadata[key] = value
                return metadata
            if time.monotonic() >= deadline:
                raise SteamRequestTimeout(
                    f"Steam did not provide metadata for lobby {lobby_id} "
                    f"within {min(self._timeout_seconds, 3.0):g} seconds."
                )
            time.sleep(0.1)

    def inspect_lobby(self, lobby_id: int) -> dict[str, object]:
        joined, message = self.join_lobby(lobby_id)
        if not joined:
            return {
                "status": "rejected",
                "lobby_id": str(lobby_id),
                "message": message,
            }

        try:
            local_steam_id = int(
                self._api.SteamAPI_ISteamUser_GetSteamID(self._user)
            )
            if local_steam_id == 0:
                raise SteamworksError(
                    "Steam did not provide the signed-in account ID."
                )
            member_count = self.get_lobby_member_count(lobby_id)
            members: list[dict[str, object]] = []
            host_steam_id = int(self.get_lobby_owner(lobby_id))
            for index in range(member_count):
                member_id = int(
                    self._api.SteamAPI_ISteamMatchmaking_GetLobbyMemberByIndex(
                        self._matchmaking, lobby_id, index
                    )
                )
                if member_id == 0:
                    continue
                members.append(
                    {
                        "steam_id": str(member_id),
                        "is_host": member_id == host_steam_id,
                        "is_observer": member_id == local_steam_id,
                        **self.get_profile_info(member_id),
                    }
                )

            data_count = self.get_lobby_data_count(lobby_id)
            if data_count < 0:
                raise SteamworksError(
                    f"Steam returned an invalid metadata count for lobby {lobby_id}."
                )
            metadata = {
                key: value
                for key, value in (
                    self.get_lobby_data_by_index(lobby_id, index)
                    for index in range(data_count)
                )
            }
            server_info = self.get_lobby_game_server(lobby_id)
            host_network = self._read_host_network(metadata, server_info)
            host_network.update(
                self.estimate_host_relay_ping(host_steam_id, lobby_id)
            )

            host = next(
                (member for member in members if member["is_host"]),
                None,
            )
            inspection = {
                "status": "ok",
                "lobby_id": str(lobby_id),
                "message": "Lobby inspected; you have left the lobby.",
                "host_steam_id": str(host_steam_id),
                "current_players": member_count,
                "max_players": self.get_lobby_member_limit(lobby_id),
                "metadata": metadata,
                "members": members,
                "host": host,
                "host_network": host_network,
            }
        finally:
            self._api.SteamAPI_ISteamMatchmaking_LeaveLobby(
                self._matchmaking, lobby_id
            )

        host_network.update(
            _ping_advertised_host(str(host_network.get("ip_address") or ""))
        )
        if host is not None:
            host.update(host_network)
        inspection["host"] = host
        inspection["host_network"] = host_network
        return inspection

    def get_lobby_game_server(self, lobby_id: int) -> dict[str, object]:
        function = getattr(
            self._api,
            "SteamAPI_ISteamMatchmaking_GetLobbyGameServer",
            None,
        )
        if function is None:
            return {"ip_address": "", "port": None, "server_steam_id": ""}

        ip_value = ctypes.c_uint32()
        port_value = ctypes.c_uint16()
        server_steam_id = ctypes.c_uint64()
        found = bool(
            function(
                self._matchmaking,
                lobby_id,
                ctypes.byref(ip_value),
                ctypes.byref(port_value),
                ctypes.byref(server_steam_id),
            )
        )
        if not found:
            return {"ip_address": "", "port": None, "server_steam_id": ""}

        ip_address = ""
        if ip_value.value:
            ip_address = _format_game_server_ip(ip_value.value)
        port = int(port_value.value) if port_value.value else None
        steam_id = int(server_steam_id.value)
        return {
            "ip_address": ip_address,
            "port": port,
            "server_steam_id": str(steam_id) if steam_id else "",
        }

    @staticmethod
    def _read_host_network(
        metadata: dict[str, str],
        server_info: dict[str, object],
    ) -> dict[str, object]:
        normalized_metadata = {
            "".join(character for character in key.lower() if character.isalnum()): value
            for key, value in metadata.items()
        }
        ping_ms = SteamClient._read_numeric_metadata(
            normalized_metadata,
            ("ping", "pingms", "latency", "hostping", "latencyms"),
        )
        loss_percent = SteamClient._read_numeric_metadata(
            normalized_metadata,
            ("loss", "packetloss", "packetlosspercent", "losspercent"),
        )
        ip_address = next(
            (
                address
                for key in (
                    "ip",
                    "ipaddress",
                    "serverip",
                    "hostip",
                    "address",
                    "gameserverip",
                )
                if (address := _parse_game_server_ip(normalized_metadata.get(key, "")))
            ),
            server_info["ip_address"],
        )
        metadata_port = SteamClient._read_numeric_metadata(
            normalized_metadata,
            ("port", "serverport", "hostport", "gameserverport"),
            allow_float=False,
        )
        if metadata_port is not None and 1 <= metadata_port <= 65535:
            port = int(metadata_port)
        else:
            port = server_info["port"]
        metadata_server_steam_id = normalized_metadata.get(
            "gameserversteamid", ""
        ).strip()
        if (
            len(metadata_server_steam_id) > 20
            or not metadata_server_steam_id.isascii()
            or not metadata_server_steam_id.isdecimal()
            or not 0 < int(metadata_server_steam_id) <= 0xFFFFFFFFFFFFFFFF
        ):
            metadata_server_steam_id = ""
        server_steam_id = (
            metadata_server_steam_id or server_info["server_steam_id"]
        )
        address_status = (
            "advertised"
            if ip_address or port is not None
            else "steam_identity_only"
            if server_steam_id
            else "not_advertised"
        )
        return {
            "ip_address": ip_address,
            "port": port,
            "ping_ms": ping_ms,
            "loss_percent": loss_percent,
            "server_steam_id": server_steam_id,
            "address_status": address_status,
            "ping_status": "published" if ping_ms is not None else "not_published",
            "loss_status": (
                "published" if loss_percent is not None else "not_published"
            ),
        }

    @staticmethod
    def _read_numeric_metadata(
        metadata: dict[str, str],
        keys: tuple[str, ...],
        *,
        allow_float: bool = True,
    ) -> float | int | None:
        for key in keys:
            raw = metadata.get(key, "").strip()
            if not raw or len(raw) > 32:
                continue
            if not allow_float:
                if not raw.isascii() or not raw.isdecimal():
                    continue
                return int(raw)
            try:
                value = float(raw)
            except ValueError:
                continue
            if value < 0:
                continue
            return int(value) if value.is_integer() else value
        return None

    def get_lobby_member_count(self, lobby_id: int) -> int:
        return int(self._get_lobby_member_count(self._matchmaking, lobby_id))

    def get_lobby_member_limit(self, lobby_id: int) -> int:
        return int(
            self._api.SteamAPI_ISteamMatchmaking_GetLobbyMemberLimit(
                self._matchmaking, lobby_id
            )
        )

    def get_lobby_data_count(self, lobby_id: int) -> int:
        return int(
            self._api.SteamAPI_ISteamMatchmaking_GetLobbyDataCount(
                self._matchmaking, lobby_id
            )
        )

    def get_lobby_data_by_index(self, lobby_id: int, index: int) -> tuple[str, str]:
        key = ctypes.create_string_buffer(LOBBY_DATA_KEY_BUFFER_SIZE)
        value = ctypes.create_string_buffer(LOBBY_DATA_VALUE_BUFFER_SIZE)
        success = self._api.SteamAPI_ISteamMatchmaking_GetLobbyDataByIndex(
            self._matchmaking,
            lobby_id,
            index,
            key,
            len(key),
            value,
            len(value),
        )
        if not success:
            raise SteamworksError(
                f"Could not read metadata item {index} from lobby {lobby_id}."
            )
        return (
            key.value.decode("utf-8", errors="replace"),
            value.value.decode("utf-8", errors="replace"),
        )
