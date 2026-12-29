const GAME_NAME = document.body.dataset.gameName || "";
    const LOBBIES_PER_PAGE = 50;
    const GAME_PRESETS = {
      hoi4: { app_id: "394360", game_name: "Hearts of Iron IV" },
      eu4: { app_id: "236850", game_name: "Europa Universalis IV" },
      eu5: { app_id: "3450310", game_name: "Europa Universalis V" },
      victoria3: { app_id: "529340", game_name: "Victoria 3" },
      northgard: { app_id: "466560", game_name: "Northgard" },
    };
    const PLAYER_BOOKMARKS_STORAGE_KEY = "hoi4lobby.playerBookmarks.v1";
    const PLAYER_BOOKMARK_CATEGORIES = [
      {
        id: "newcomer",
        label: "Newcomer",
        description: "Learning the core mechanics and building early experience.",
      },
      {
        id: "developing",
        label: "Developing",
        description: "Has experience, with room to build consistency and game knowledge.",
      },
      {
        id: "needs_guidance",
        label: "Repeat Mistakes",
        description: "Often repeats the same in-game mistakes; watch for whether they adapt.",
        highlight: "guidance",
      },
      {
        id: "average",
        label: "Average",
        description: "Comfortable with the core systems and around the typical level.",
      },
      {
        id: "skilled",
        label: "Skilled",
        description: "Consistently performs above the typical level.",
      },
      {
        id: "expert",
        label: "Expert",
        description: "Highly experienced and demonstrates advanced play.",
        highlight: "expert",
      },
    ];
    const PLAYER_BOOKMARK_CATEGORY_IDS = new Set(
      PLAYER_BOOKMARK_CATEGORIES.map((category) => category.id)
    );
    const PLAYER_BOOKMARK_HIGHLIGHT_STYLES = {
      guidance: {
        cardClass: "bookmark-highlight-guidance",
        badgeClass: "badge-err",
      },
      expert: {
        cardClass: "bookmark-highlight-expert",
        badgeClass: "badge-ok",
      },
    };

    function loadPlayerBookmarks() {
      let stored;
      try {
        stored = localStorage.getItem(PLAYER_BOOKMARKS_STORAGE_KEY);
      } catch {
        return {
          bookmarks: [],
          error: "Browser storage is unavailable; bookmarks could not be loaded.",
          message: "",
        };
      }
      if (stored === null) return { bookmarks: [], error: "", message: "" };

      let parsed;
      try {
        parsed = JSON.parse(stored);
      } catch {
        return {
          bookmarks: [],
          error: "Saved bookmarks are invalid. Data was left untouched.",
          message: "",
        };
      }
      if (!Array.isArray(parsed)) {
        return {
          bookmarks: [],
          error: "Saved bookmarks are invalid. Data was left untouched.",
          message: "",
        };
      }

      const seenIds = new Set();
      let migrated = false;
      const bookmarks = [];
      for (const bookmark of parsed) {
        if (
          !bookmark
          || typeof bookmark !== "object"
          || typeof bookmark.steam_id !== "string"
          || !/^\d{17}$/.test(bookmark.steam_id)
          || typeof bookmark.name !== "string"
          || bookmark.name.length > 80
          || typeof bookmark.category !== "string"
          || seenIds.has(bookmark.steam_id)
        ) {
          return {
            bookmarks: [],
            error: "Saved bookmarks are invalid. Data was left untouched.",
            message: "",
          };
        }
        const category = PLAYER_BOOKMARK_CATEGORY_IDS.has(bookmark.category)
          ? bookmark.category
          : "needs_guidance";
        if (category !== bookmark.category) migrated = true;
        seenIds.add(bookmark.steam_id);
        bookmarks.push({
          steam_id: bookmark.steam_id,
          name: bookmark.name,
          category,
        });
      }

      if (migrated) {
        try {
          localStorage.setItem(
            PLAYER_BOOKMARKS_STORAGE_KEY,
            JSON.stringify(bookmarks)
          );
        } catch {
          return {
            bookmarks,
            error: "Old bookmark categories could not be updated in browser storage.",
            message: "",
          };
        }
      }
      return {
        bookmarks,
        error: "",
        message: migrated ? "An older bookmark category was updated to Repeat Mistakes." : "",
      };
    }

    const initialPlayerBookmarks = loadPlayerBookmarks();
    const state = {
      lobbies: [],
      currentLobbyPage: 1,
      fetchedAt: null,
      durationMs: 0,
      status: "loading",
      error: null,
      stale: false,
      loading: false,
      expandedIds: new Set(),
      wideExpandedIds: new Set(),
      joiningIds: new Set(),
      joinedIds: new Set(),
      countdownSeconds: 20,
      timerId: null,
      friendAuthMode: "local",
      friendAuth: null,
      friendAuthTimerId: null,
      friendDataLoaded: false,
      friendDataLoading: false,
      playerBookmarks: initialPlayerBookmarks.bookmarks,
      bookmarkStorageError: initialPlayerBookmarks.error,
      bookmarkMessage: initialPlayerBookmarks.message,
    };

    const el = {
      workspace: document.getElementById("workspace"),
      bookmarkSidebar: document.getElementById("bookmarkSidebar"),
      bookmarkSidebarToggle: document.getElementById("bookmarkSidebarToggle"),
      bookmarkSidebarToggleLabel: document.getElementById("bookmarkSidebarToggleLabel"),
      bookmarkSidebarContent: document.getElementById("bookmarkSidebarContent"),
      bookmarkCount: document.getElementById("bookmarkCount"),
      playerBookmarkForm: document.getElementById("playerBookmarkForm"),
      gameConfigToggle: document.getElementById("gameConfigToggle"),
      gameConfigPanel: document.getElementById("gameConfigPanel"),
      gamePresetSelect: document.getElementById("gamePresetSelect"),
      customGameFields: document.getElementById("customGameFields"),
      customGameName: document.getElementById("customGameName"),
      customGameAppId: document.getElementById("customGameAppId"),
      gameConfigForm: document.getElementById("gameConfigForm"),
      gameConfigStatus: document.getElementById("gameConfigStatus"),
      saveGameConfigButton: document.getElementById("saveGameConfigButton"),
      bookmarkSteamId: document.getElementById("bookmarkSteamId"),
      bookmarkDisplayName: document.getElementById("bookmarkDisplayName"),
      bookmarkCategory: document.getElementById("bookmarkCategory"),
      bookmarkCategoryGuide: document.getElementById("bookmarkCategoryGuide"),
      bookmarkStatus: document.getElementById("bookmarkStatus"),
      bookmarkList: document.getElementById("bookmarkList"),
      refreshBtn: document.getElementById("refreshBtn"),
      refreshBtnLabel: document.getElementById("refreshBtnLabel"),
      autoRefreshSelect: document.getElementById("autoRefreshSelect"),
      countdownText: document.getElementById("countdownText"),
      errorBanner: document.getElementById("errorBanner"),
      joinStatus: document.getElementById("joinStatus"),
      statusBadge: document.getElementById("statusBadge"),
      statusFilter: document.getElementById("statusFilter"),
      accessFilter: document.getElementById("accessFilter"),
      lobbiesCount: document.getElementById("lobbiesCount"),
      playersCount: document.getElementById("playersCount"),
      lastUpdated: document.getElementById("lastUpdated"),
      searchInput: document.getElementById("searchInput"),
      hasSlotsCheckbox: document.getElementById("hasSlotsCheckbox"),
      hideEmptyMetaCheckbox: document.getElementById("hideEmptyMetaCheckbox"),
      sortSelect: document.getElementById("sortSelect"),
      lobbyTableBody: document.getElementById("lobbyTableBody"),
      lobbyPagination: document.getElementById("lobbyPagination"),
      lobbyPaginationSummary: document.getElementById("lobbyPaginationSummary"),
      lobbyPreviousPage: document.getElementById("lobbyPreviousPage"),
      lobbyNextPage: document.getElementById("lobbyNextPage"),
      roomInspectForm: document.getElementById("roomInspectForm"),
      roomIdInput: document.getElementById("roomIdInput"),
      roomInspectButton: document.getElementById("roomInspectButton"),
      roomConnectButton: document.getElementById("roomConnectButton"),
      roomInspectResult: document.getElementById("roomInspectResult"),
      friendLobbiesButton: document.getElementById("friendLobbiesButton"),
      friendLobbiesResult: document.getElementById("friendLobbiesResult"),
      profileJoinGameForm: document.getElementById("profileJoinGameForm"),
      profileJoinGameSteamId: document.getElementById("profileJoinGameSteamId"),
      profileJoinGameButton: document.getElementById("profileJoinGameButton"),
      profileJoinGameResult: document.getElementById("profileJoinGameResult"),
      profileJoinGameToggle: document.getElementById("profileJoinGameToggle"),
      profileJoinGameContent: document.getElementById("profileJoinGameContent"),
      roomInspectToggle: document.getElementById("roomInspectToggle"),
      roomInspectContent: document.getElementById("roomInspectContent"),
      friendAuthControls: document.getElementById("friendAuthControls"),
      friendAuthStatus: document.getElementById("friendAuthStatus"),
      steamLoginLink: document.getElementById("steamLoginLink"),
      companionPairButton: document.getElementById("companionPairButton"),
      companionDisconnectButton: document.getElementById("companionDisconnectButton"),
      steamLogoutButton: document.getElementById("steamLogoutButton"),
      friendPairingInstructions: document.getElementById("friendPairingInstructions"),
      friendPairingCommand: document.getElementById("friendPairingCommand"),
      friendPairingCopyButton: document.getElementById("friendPairingCopyButton"),
      friendPairingExpiry: document.getElementById("friendPairingExpiry"),
      friendPairingCopyStatus: document.getElementById("friendPairingCopyStatus"),
    };

    function configureBookmarkCategorySelect(
      select,
      currentCategory = "",
      canRemove = false,
      placeholder = currentCategory ? "Change category..." : "Choose category"
    ) {
      select.replaceChildren(
        new Option(placeholder, "")
      );
      for (const category of PLAYER_BOOKMARK_CATEGORIES) {
        select.add(new Option(category.label, category.id));
      }
      if (canRemove) select.add(new Option("Remove bookmark", "__remove__"));
      select.value = currentCategory;
    }

    function renderBookmarkCategoryGuide() {
      el.bookmarkCategoryGuide.replaceChildren();
      for (const category of PLAYER_BOOKMARK_CATEGORIES) {
        const item = document.createElement("li");
        const label = document.createElement("strong");
        label.textContent = `${category.label}: `;
        item.append(label, document.createTextNode(category.description));
        el.bookmarkCategoryGuide.appendChild(item);
      }
    }

    function persistPlayerBookmarks(bookmarks) {
      if (state.bookmarkStorageError) return false;
      try {
        localStorage.setItem(PLAYER_BOOKMARKS_STORAGE_KEY, JSON.stringify(bookmarks));
      } catch {
        state.bookmarkStorageError = "Browser storage is unavailable; bookmark changes were not saved.";
        state.bookmarkMessage = "";
        renderPlayerBookmarks();
        return false;
      }
      state.playerBookmarks = bookmarks;
      state.bookmarkMessage = "";
      renderPlayerBookmarks();
      return true;
    }

    function savePlayerBookmark(steamId, name, category) {
      if (!/^\d{17}$/.test(steamId)) {
        state.bookmarkMessage = "Enter a valid 17-digit SteamID64.";
        renderPlayerBookmarks();
        return false;
      }
      if (!PLAYER_BOOKMARK_CATEGORY_IDS.has(category)) {
        state.bookmarkMessage = "Choose a player category.";
        renderPlayerBookmarks();
        return false;
      }

      const existing = state.playerBookmarks.find(
        (bookmark) => bookmark.steam_id === steamId
      );
      const nextBookmark = {
        steam_id: steamId,
        name: (typeof name === "string" ? name.trim().slice(0, 80) : "")
          || existing?.name
          || "",
        category,
      };
      const bookmarks = existing
        ? state.playerBookmarks.map((bookmark) => (
          bookmark.steam_id === steamId ? nextBookmark : bookmark
        ))
        : [...state.playerBookmarks, nextBookmark];
      return persistPlayerBookmarks(bookmarks);
    }

    function removePlayerBookmark(steamId) {
      const bookmarks = state.playerBookmarks.filter(
        (bookmark) => bookmark.steam_id !== steamId
      );
      if (bookmarks.length === state.playerBookmarks.length) return false;
      return persistPlayerBookmarks(bookmarks);
    }

    function makeBookmarkProfileLink(bookmark) {
      const link = document.createElement("a");
      link.className = "bookmark-entry-name steam-profile-link";
      link.href = `https://steamcommunity.com/profiles/${bookmark.steam_id}`;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = bookmark.name || "Steam user";
      link.title = `Open Steam profile ${bookmark.steam_id}`;
      return link;
    }

    function renderPlayerBookmarks() {
      const blocked = Boolean(state.bookmarkStorageError);
      el.bookmarkCount.textContent = String(state.playerBookmarks.length);
      el.bookmarkStatus.textContent = state.bookmarkStorageError || state.bookmarkMessage;
      el.playerBookmarkForm.querySelectorAll("input, select, button").forEach((control) => {
        control.disabled = blocked;
      });
      el.bookmarkList.replaceChildren();

      if (state.playerBookmarks.length === 0) {
        const empty = document.createElement("div");
        empty.className = "bookmark-empty";
        empty.textContent = blocked
          ? "Resolve the browser storage issue before editing bookmarks."
          : "No players bookmarked yet.";
        el.bookmarkList.appendChild(empty);
        return;
      }

      for (const category of PLAYER_BOOKMARK_CATEGORIES) {
        const bookmarks = state.playerBookmarks
          .filter((bookmark) => bookmark.category === category.id)
          .sort((a, b) => (a.name || a.steam_id).localeCompare(b.name || b.steam_id));
        if (bookmarks.length === 0) continue;

        const group = document.createElement("section");
        group.className = "bookmark-category-group";
        const heading = document.createElement("div");
        heading.className = "bookmark-category-heading";
        const title = document.createElement("span");
        title.textContent = category.label;
        const count = makeBadge(String(bookmarks.length), "badge-muted");
        heading.append(title, count);
        group.appendChild(heading);

        const description = document.createElement("p");
        description.className = "bookmark-category-description";
        description.textContent = category.description;
        group.appendChild(description);

        for (const bookmark of bookmarks) {
          const entry = document.createElement("div");
          entry.className = "bookmark-entry";
          const identity = document.createElement("div");
          identity.className = "bookmark-entry-identity";
          const name = makeBookmarkProfileLink(bookmark);
          identity.appendChild(name);
          entry.appendChild(identity);

          const id = document.createElement("span");
          id.className = "bookmark-entry-id";
          id.textContent = bookmark.steam_id;
          entry.appendChild(id);

          const actions = document.createElement("div");
          actions.className = "bookmark-entry-actions";
          const categorySelect = document.createElement("select");
          categorySelect.className = "bookmark-category-select";
          categorySelect.setAttribute(
            "aria-label",
            `Category for ${bookmark.name || bookmark.steam_id}`
          );
          categorySelect.disabled = blocked;
          configureBookmarkCategorySelect(categorySelect, bookmark.category);
          categorySelect.addEventListener("change", () => {
            if (categorySelect.value) {
              savePlayerBookmark(
                bookmark.steam_id,
                bookmark.name,
                categorySelect.value
              );
            }
          });
          actions.appendChild(categorySelect);

          const removeButton = document.createElement("button");
          removeButton.type = "button";
          removeButton.className = "btn-ghost";
          removeButton.textContent = "Remove";
          removeButton.disabled = blocked;
          removeButton.setAttribute(
            "aria-label",
            `Remove ${bookmark.name || bookmark.steam_id} bookmark`
          );
          removeButton.addEventListener("click", () => {
            removePlayerBookmark(bookmark.steam_id);
          });
          actions.appendChild(removeButton);
          entry.appendChild(actions);
          group.appendChild(entry);
        }
        el.bookmarkList.appendChild(group);
      }
    }

    function createObservedPlayerCategorySelect(member) {
      const steamId = typeof member.steam_id === "string" ? member.steam_id : "";
      const existing = state.playerBookmarks.find(
        (bookmark) => bookmark.steam_id === steamId
      );
      const select = document.createElement("select");
      select.className = "bookmark-category-select";
      select.setAttribute(
        "aria-label",
        `Bookmark category for ${member.name || steamId || "player"}`
      );
      select.disabled = Boolean(state.bookmarkStorageError);
      configureBookmarkCategorySelect(
        select,
        existing?.category || "",
        Boolean(existing),
        existing ? "Change category..." : "Bookmark as..."
      );
      select.addEventListener("change", () => {
        if (select.value === "__remove__") {
          if (removePlayerBookmark(steamId)) {
            configureBookmarkCategorySelect(select, "", false, "Bookmark as...");
          } else {
            configureBookmarkCategorySelect(
              select,
              existing?.category || "",
              Boolean(existing),
              existing ? "Change category..." : "Bookmark as..."
            );
          }
          return;
        }
        if (select.value) {
          const category = select.value;
          const saved = savePlayerBookmark(
            steamId,
            existing?.name || member.name || "",
            category
          );
          configureBookmarkCategorySelect(
            select,
            saved ? category : existing?.category || "",
            saved || Boolean(existing),
            saved || existing ? "Change category..." : "Bookmark as..."
          );
        }
      });
      return select;
    }

    function setLoading(isLoading) {
      state.loading = isLoading;
      el.refreshBtn.disabled = isLoading;
      el.refreshBtn.classList.toggle("loading", isLoading);
      el.refreshBtnLabel.textContent = isLoading ? "Refreshing..." : "Refresh Now";
    }

    function drawSteamAvatar(canvas, profile) {
      if (
        typeof profile.avatar_rgba !== "string"
        || !Number.isInteger(profile.avatar_width)
        || !Number.isInteger(profile.avatar_height)
        || profile.avatar_width <= 0
        || profile.avatar_height <= 0
      ) return false;

      const bytes = Uint8ClampedArray.from(
        atob(profile.avatar_rgba),
        (character) => character.charCodeAt(0)
      );
      if (bytes.length !== profile.avatar_width * profile.avatar_height * 4) return false;

      const source = document.createElement("canvas");
      source.width = profile.avatar_width;
      source.height = profile.avatar_height;
      const sourceContext = source.getContext("2d");
      const context = canvas.getContext("2d");
      if (!sourceContext || !context) return false;
      sourceContext.putImageData(
        new ImageData(bytes, profile.avatar_width, profile.avatar_height),
        0,
        0
      );
      context.clearRect(0, 0, canvas.width, canvas.height);
      context.drawImage(source, 0, 0, canvas.width, canvas.height);
      return true;
    }

    function formatTime(isoString) {
      if (!isoString) return "-";
      const date = new Date(isoString);
      if (Number.isNaN(date.getTime())) return isoString;
      return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }

    function appendLobbyMetadataLine(parent, fieldLabel, value) {
      if (typeof value !== "string" || !value.trim()) return;
      const line = document.createElement("div");
      line.className = "lobby-sub row-compact";
      line.title = value;
      const label = document.createElement("span");
      label.className = "lobby-meta-label";
      label.textContent = `${fieldLabel}:`;
      const text = document.createElement("span");
      text.textContent = value;
      line.append(label, document.createTextNode(" "), text);
      parent.appendChild(line);
    }

    function getLobbyMetadataValue(meta, ...keys) {
      for (const key of keys) {
        if (typeof meta[key] === "string") return meta[key];
      }
      const aliases = new Set(keys.map((key) => key.toLowerCase()));
      for (const [key, value] of Object.entries(meta || {})) {
        if (typeof value === "string" && aliases.has(key.toLowerCase())) return value;
      }
      return "";
    }

    function getLobbyMetadataDisplay(meta) {
      const rawStatus = getLobbyMetadataValue(meta, "status");
      const statusParts = rawStatus
        ? rawStatus.split(";").map((part) => part.trim())
        : [];
      const joinPhase = getLobbyMetadataValue(meta, "join_phase").trim();
      const cleanValue = (value) => typeof value === "string" ? value.trim() : "";
      const version = cleanValue(
        getLobbyMetadataValue(meta, "version") || statusParts[1] || ""
      );
      const checksumMatch = version.match(/\(([0-9a-f]{4})\)\s*$/i);
      return {
        status: statusParts[0] || joinPhase,
        version,
        tag: cleanValue(getLobbyMetadataValue(meta, "tags", "tag")),
        checksum: checksumMatch ? checksumMatch[1] : "",
        mod: cleanValue(getLobbyMetadataValue(meta, "mod", "mods")),
        description: cleanValue(getLobbyMetadataValue(meta, "desc", "description"))
      };
    }

    function initializeColumnResizers() {
      const table = el.lobbyTableBody.closest("table");
      const columns = [...table.querySelectorAll("colgroup col")];
      const headers = [...table.tHead.rows[0].cells];
      const minimumWidth = 64;
      if (columns.length !== headers.length) {
        throw new Error("Lobby table columns and headers do not match.");
      }

      const getWidths = () => headers.map((header) => header.getBoundingClientRect().width);
      const setBoundaryWidths = (handle, index, widths, totalWidth, delta) => {
        const minimumDelta = minimumWidth - widths[index];
        const maximumDelta = widths[index + 1] - minimumWidth;
        const appliedDelta = Math.max(minimumDelta, Math.min(maximumDelta, delta));
        const resizedWidths = [...widths];
        resizedWidths[index] += appliedDelta;
        resizedWidths[index + 1] -= appliedDelta;
        columns.forEach((column, columnIndex) => {
          column.style.width = `${(resizedWidths[columnIndex] / totalWidth) * 100}%`;
        });
        handle.setAttribute("aria-valuenow", String(Math.round(resizedWidths[index])));
        handle.setAttribute("aria-valuemax", String(Math.floor(
          resizedWidths[index] + resizedWidths[index + 1] - minimumWidth
        )));
      };

      for (let index = 0; index < headers.length - 1; index += 1) {
        const header = headers[index];
        const handle = document.createElement("div");
        handle.className = "column-resizer";
        handle.setAttribute("role", "separator");
        handle.setAttribute("aria-orientation", "vertical");
        handle.setAttribute("aria-label", `Resize ${header.textContent.trim()} column`);
        handle.setAttribute("aria-valuemin", String(minimumWidth));
        handle.tabIndex = 0;
        handle.title = "Drag to resize; use the arrow keys to adjust";
        header.appendChild(handle);

        const syncAriaValue = () => {
          const widths = getWidths();
          handle.setAttribute("aria-valuenow", String(Math.round(widths[index])));
          handle.setAttribute("aria-valuemax", String(Math.floor(
            widths[index] + widths[index + 1] - minimumWidth
          )));
        };
        syncAriaValue();

        handle.addEventListener("pointerdown", (event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          const widths = getWidths();
          const totalWidth = widths.reduce((total, width) => total + width, 0);
          if (widths[index] < minimumWidth || widths[index + 1] < minimumWidth) return;

          handle.setPointerCapture(event.pointerId);
          handle.classList.add("is-resizing");
          table.classList.add("is-resizing");
          const startX = event.clientX;
          const onPointerMove = (moveEvent) => {
            setBoundaryWidths(
              handle,
              index,
              widths,
              totalWidth,
              moveEvent.clientX - startX
            );
          };
          const finishResize = () => {
            handle.classList.remove("is-resizing");
            table.classList.remove("is-resizing");
            handle.removeEventListener("pointermove", onPointerMove);
            handle.removeEventListener("pointerup", finishResize);
            handle.removeEventListener("pointercancel", finishResize);
          };
          handle.addEventListener("pointermove", onPointerMove);
          handle.addEventListener("pointerup", finishResize);
          handle.addEventListener("pointercancel", finishResize);
        });

        handle.addEventListener("keydown", (event) => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
          event.preventDefault();
          const widths = getWidths();
          const totalWidth = widths.reduce((total, width) => total + width, 0);
          const maximumWidth = widths[index] + widths[index + 1] - minimumWidth;
          const step = event.shiftKey ? 40 : 12;
          const delta = event.key === "Home"
            ? minimumWidth - widths[index]
            : event.key === "End"
              ? maximumWidth - widths[index]
              : event.key === "ArrowRight"
                ? step
                : -step;
          setBoundaryWidths(handle, index, widths, totalWidth, delta);
        });
      }

      window.addEventListener("resize", () => {
        for (const handle of table.querySelectorAll(".column-resizer")) {
          const index = headers.indexOf(handle.parentElement);
          if (index >= 0) {
            const widths = getWidths();
            handle.setAttribute("aria-valuenow", String(Math.round(widths[index])));
            handle.setAttribute("aria-valuemax", String(Math.floor(
              widths[index] + widths[index + 1] - minimumWidth
            )));
          }
        }
      });
    }

    function getFilteredLobbies() {
      const query = el.searchInput.value.trim().toLowerCase();
      const statusFilter = el.statusFilter.value;
      const accessFilter = el.accessFilter.value;
      const hasSlots = el.hasSlotsCheckbox.checked;
      const hideEmptyMeta = el.hideEmptyMetaCheckbox.checked;
      const sortMode = el.sortSelect.value;

      const filtered = state.lobbies.filter((lobby) => {
        const meta = lobby.metadata || {};
        const display = getLobbyMetadataDisplay(meta);
        const password = getLobbyMetadataValue(meta, "password");
        const name = getLobbyMetadataValue(meta, "name");
        const rawStatus = getLobbyMetadataValue(meta, "status");
        const checksum = getLobbyMetadataValue(meta, "checksum");
        const steamId = getLobbyMetadataValue(meta, "CSteamID", "CSTEAMID");
        if (statusFilter === "missing" && display.status) return false;
        if (statusFilter.startsWith("status:") && display.status !== statusFilter.slice(7)) return false;
        if (statusFilter.startsWith("not-status:") && display.status === statusFilter.slice("not-status:".length)) return false;
        const access = password === "0" || password.toLowerCase() === "false"
          ? "open"
          : password === "1" || password.toLowerCase() === "true"
            ? "password"
            : "unknown";
        if (accessFilter !== "all" && access !== accessFilter) return false;
        if (hasSlots && lobby.max_players > 0 && lobby.current_players >= lobby.max_players) return false;
        if (hideEmptyMeta && Object.keys(meta).length === 0) return false;
        if (query) {
          const haystack = [
            lobby.lobby_id,
            name,
            getLobbyMetadataValue(meta, "mod", "mods"),
            getLobbyMetadataValue(meta, "desc", "description"),
            display.version,
            display.tag,
            display.checksum,
            rawStatus,
            checksum,
            steamId,
            lobby.host_steam_id || "",
          ].join(" ").toLowerCase();
          if (!haystack.includes(query)) return false;
        }
        return true;
      });

      filtered.sort((a, b) => {
        const nameA = (a.metadata?.name || "").toLowerCase();
        const nameB = (b.metadata?.name || "").toLowerCase();
        if (sortMode === "players_asc") return a.current_players - b.current_players || b.max_players - a.max_players;
        if (sortMode === "name_asc") return nameA.localeCompare(nameB);
        if (sortMode === "capacity_desc") return b.max_players - a.max_players || b.current_players - a.current_players;
        return b.current_players - a.current_players || b.max_players - a.max_players;
      });

      return filtered;
    }

    function updateStatusFilterOptions() {
      const selectedValue = el.statusFilter.value || "all";
      const phases = [...new Set(
        state.lobbies
          .map((lobby) => getLobbyMetadataDisplay(lobby.metadata || {}).status)
          .filter((phase) => typeof phase === "string" && phase.trim())
      )].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: "base" }));

      el.statusFilter.replaceChildren(
        new Option("Any status", "all"),
        new Option("No status", "missing"),
        ...phases.flatMap((phase) => [
          new Option(phase, `status:${phase}`),
          new Option(`Not ${phase}`, `not-status:${phase}`)
        ])
      );
      if ([...el.statusFilter.options].some((option) => option.value === selectedValue)) {
        el.statusFilter.value = selectedValue;
      }
    }

    function makeBadge(text, className) {
      const span = document.createElement("span");
      span.className = `badge ${className}`;
      span.textContent = text;
      return span;
    }

    const steamProfilePreview = document.createElement("div");
    steamProfilePreview.className = "steam-profile-preview";
    steamProfilePreview.setAttribute("role", "tooltip");
    steamProfilePreview.innerHTML = `
      <div class="steam-profile-preview-main">
        <canvas width="64" height="64" aria-hidden="true"></canvas>
        <div class="steam-profile-preview-name">Loading Steam profile...</div>
      </div>
      <div class="steam-profile-preview-url"></div>
    `;
    document.body.appendChild(steamProfilePreview);
    const steamProfilePreviewCanvas = steamProfilePreview.querySelector("canvas");
    const steamProfilePreviewName = steamProfilePreview.querySelector(".steam-profile-preview-name");
    const steamProfilePreviewUrl = steamProfilePreview.querySelector(".steam-profile-preview-url");
    let profilePreviewRequest = 0;

    function showSteamProfilePreview(link, steamId, profileUrl) {
      const requestId = ++profilePreviewRequest;
      steamProfilePreviewUrl.textContent = profileUrl;
      steamProfilePreviewName.textContent = "Loading Steam profile...";
      const previewContext = steamProfilePreviewCanvas.getContext("2d");
      if (previewContext) {
        previewContext.clearRect(
          0,
          0,
          steamProfilePreviewCanvas.width,
          steamProfilePreviewCanvas.height
        );
      }
      steamProfilePreview.classList.add("visible");

      const rect = link.getBoundingClientRect();
      const previewRect = steamProfilePreview.getBoundingClientRect();
      let left = rect.left;
      let top = rect.bottom + 8;

      if (left + previewRect.width > window.innerWidth - 10) {
        left = window.innerWidth - previewRect.width - 10;
      }
      if (top + previewRect.height > window.innerHeight - 10) {
        top = rect.top - previewRect.height - 8;
      }

      steamProfilePreview.style.left = `${Math.max(10, left)}px`;
      steamProfilePreview.style.top = `${Math.max(10, top)}px`;

      fetch(`/api/steam/profile/${steamId}`)
        .then((response) => response.ok ? response.json() : Promise.reject(new Error("Profile unavailable")))
        .then((profile) => {
          if (requestId !== profilePreviewRequest) return;
          steamProfilePreviewName.textContent = profile.name || steamId;
          drawSteamAvatar(steamProfilePreviewCanvas, profile);
        })
        .catch(() => {
          if (requestId !== profilePreviewRequest) return;
          steamProfilePreviewName.textContent = steamId;
        });
    }

    function hideSteamProfilePreview() {
      profilePreviewRequest++;
      steamProfilePreview.classList.remove("visible");
    }

    window.addEventListener("resize", hideSteamProfilePreview);
    window.addEventListener("scroll", hideSteamProfilePreview, true);

    function makeSteamProfileLink(steamId) {
      const id = typeof steamId === "string" ? steamId.trim() : "";
      if (!/^\d{17}$/.test(id)) return null;

      const link = document.createElement("a");
      link.className = "steam-profile-link";
      const profileUrl = `https://steamcommunity.com/profiles/${id}`;
      link.href = profileUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = id;
      link.title = `Open Steam profile: ${profileUrl}`;
      link.setAttribute("aria-label", `Open Steam profile ${id}`);
      link.addEventListener("mouseenter", () => showSteamProfilePreview(link, id, profileUrl));
      link.addEventListener("mouseleave", hideSteamProfilePreview);
      link.addEventListener("focus", () => showSteamProfilePreview(link, id, profileUrl));
      link.addEventListener("blur", hideSteamProfilePreview);
      return link;
    }

    function makeJoinLobbyLink(lobbyId, ownerSteamId) {
      const id = typeof lobbyId === "string" ? lobbyId.trim() : String(lobbyId || "").trim();
      if (!/^\d+$/.test(id)) return null;

      const owner = typeof ownerSteamId === "string" ? ownerSteamId.trim() : "";
      const link = document.createElement("a");
      link.className = "lobby-id-link";
      link.href = /^\d{17}$/.test(owner)
        ? `steam://joinlobby/${document.body.dataset.appId}/${id}/${owner}`
        : `steam://joinlobby/${document.body.dataset.appId}/${id}`;
      link.title = `Open ${document.body.dataset.gameName} through Steam and attempt to join`;
      link.textContent = id;
      return link;
    }

    function isValidLobbyId(value) {
      const id = typeof value === "string" ? value.trim() : String(value || "").trim();
      if (!/^\d+$/.test(id) || id.length > 20) return false;
      try {
        const parsed = BigInt(id);
        return parsed > 0n && parsed <= 0xFFFFFFFFFFFFFFFFn;
      } catch (_error) {
        return false;
      }
    }

    function showJoinStatus(message, kind) {
      el.joinStatus.textContent = message;
      el.joinStatus.className = `banner visible ${kind}`;
    }

    async function joinLobby(lobbyId) {
      const id = String(lobbyId);
      if (state.joiningIds.has(id) || state.joinedIds.has(id)) return;
      state.joiningIds.add(id);
      showJoinStatus(`Joining lobby ${id} through Steamworks...`, "warn");
      renderTable();
      try {
        const response = await fetch("/api/join", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lobby_id: id }),
          cache: "no-store",
        });
        const data = await response.json();
        if (!response.ok || !data.joined) {
          throw new Error(data.message || `Could not join lobby ${id}.`);
        }
        state.joinedIds.add(id);
        showJoinStatus(`Lobby ${id} joined. ${GAME_NAME} was not launched.`, "success");
      } catch (error) {
        showJoinStatus(error.message || `Could not join lobby ${id}.`, "warn");
      } finally {
        state.joiningIds.delete(id);
        renderTable();
      }
    }

    function renderProfileJoinGameResult(data) {
      el.profileJoinGameResult.replaceChildren();

      const summary = document.createElement("div");
      summary.className = "room-inspect-summary";
      summary.textContent = `Public JOIN GAME link found for SteamID64 ${data.steam_id}.`;

      const lobbyId = document.createElement("div");
      lobbyId.className = "friend-presence-details";
      lobbyId.textContent = `Lobby ID: ${data.lobby_id}`;

      const actions = document.createElement("div");
      actions.className = "friend-auth-controls";

      const copyButton = document.createElement("button");
      copyButton.className = "btn-ghost";
      copyButton.type = "button";
      copyButton.textContent = "Copy lobby ID";
      copyButton.addEventListener("click", async () => {
        try {
          if (!navigator.clipboard || !navigator.clipboard.writeText) {
            throw new Error("Clipboard access is unavailable in this browser.");
          }
          await navigator.clipboard.writeText(data.lobby_id);
          copyButton.textContent = "Copied";
        } catch (error) {
          copyButton.textContent = "Copy failed";
          copyButton.title = error.message || "Could not copy the lobby ID.";
        }
      });

      const joinButton = document.createElement("button");
      joinButton.className = "btn-ghost";
      joinButton.type = "button";
      joinButton.textContent = "Join through Steamworks";
      joinButton.title = "Join without launching the game; lobby members may see your account.";
      joinButton.addEventListener("click", () => joinLobby(data.lobby_id));

      const openGameLink = makeJoinLobbyLink(
        data.lobby_id,
        data.owner_steam_id
      );
      if (openGameLink) {
        openGameLink.className = "btn-primary";
        openGameLink.textContent = "Open game and join";
        actions.append(copyButton, joinButton, openGameLink);
      } else {
        actions.append(copyButton, joinButton);
      }

      el.profileJoinGameResult.append(summary, lobbyId, actions);
    }

    async function lookupProfileJoinGame(event) {
      event.preventDefault();
      const steamId = el.profileJoinGameSteamId.value.trim();
      if (!/^\d{17}$/.test(steamId)) {
        el.profileJoinGameResult.textContent = "Enter a valid 17-digit SteamID64.";
        return;
      }

      el.profileJoinGameResult.textContent = "Checking the public Steam profile...";
      el.profileJoinGameButton.disabled = true;
      try {
        const response = await fetch("/api/steam/profile/join-game", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ steam_id: steamId }),
          cache: "no-store",
        });
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.error || `Steam profile lookup failed (${response.status}).`);
        }
        renderProfileJoinGameResult(data);
      } catch (error) {
        el.profileJoinGameResult.textContent = error.message
          || "Could not check the public Steam profile.";
      } finally {
        el.profileJoinGameButton.disabled = false;
      }
    }

    function renderSummary(filtered) {
      el.statusBadge.className = "badge";
      if (state.status === "ok") {
        el.statusBadge.classList.add("badge-ok");
        el.statusBadge.textContent = `Connected (${state.durationMs} ms)`;
      } else if (state.status === "timeout") {
        el.statusBadge.classList.add("badge-warn");
        el.statusBadge.textContent = "Query Timeout";
      } else if (state.status === "error") {
        el.statusBadge.classList.add("badge-err");
        el.statusBadge.textContent = "Steam Error";
      } else {
        el.statusBadge.classList.add("badge-muted");
        el.statusBadge.textContent = "Connecting...";
      }

      if (state.error) {
        el.errorBanner.textContent = state.stale
          ? `${state.error} Showing last cached snapshot.`
          : state.error;
        el.errorBanner.className = `banner visible ${state.status === "timeout" ? "warn" : ""}`;
      } else {
        el.errorBanner.textContent = "";
        el.errorBanner.className = "banner";
      }

      el.lobbiesCount.textContent = filtered.length === state.lobbies.length
        ? `${state.lobbies.length}`
        : `${filtered.length} / ${state.lobbies.length}`;

      const totalPlayers = filtered.reduce((sum, item) => sum + (item.current_players || 0), 0);
      el.playersCount.textContent = `${totalPlayers}`;
      el.lastUpdated.textContent = formatTime(state.fetchedAt);
    }

    function renderTable() {
      const filtered = getFilteredLobbies();
      renderSummary(filtered);
      el.lobbyTableBody.replaceChildren();

      const pageCount = Math.max(1, Math.ceil(filtered.length / LOBBIES_PER_PAGE));
      state.currentLobbyPage = Math.min(state.currentLobbyPage, pageCount);
      const firstIndex = (state.currentLobbyPage - 1) * LOBBIES_PER_PAGE;
      const visibleLobbies = filtered.slice(firstIndex, firstIndex + LOBBIES_PER_PAGE);
      el.lobbyPagination.hidden = pageCount <= 1;
      el.lobbyPaginationSummary.textContent = filtered.length === 0
        ? "No matching lobbies"
        : `Showing ${firstIndex + 1}–${firstIndex + visibleLobbies.length} of ${filtered.length} · Page ${state.currentLobbyPage} of ${pageCount}`;
      el.lobbyPreviousPage.disabled = state.currentLobbyPage <= 1;
      el.lobbyNextPage.disabled = state.currentLobbyPage >= pageCount;

      if (filtered.length === 0) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = 9;
        cell.className = "empty-state";
        cell.textContent = state.lobbies.length === 0
          ? "No active lobbies returned."
          : "No lobbies match the current filters.";
        row.appendChild(cell);
        el.lobbyTableBody.appendChild(row);
        return;
      }

      for (const lobby of visibleLobbies) {
        const meta = lobby.metadata || {};
        const display = getLobbyMetadataDisplay(meta);
        const password = getLobbyMetadataValue(meta, "password");
        const lobbyName = getLobbyMetadataValue(meta, "name");
        const lobbySteamId = getLobbyMetadataValue(meta, "CSteamID", "CSTEAMID");
        const row = document.createElement("tr");
        row.className = "lobby-row";

        // 1. Lobby name + mod/desc
        const nameTd = document.createElement("td");
        const titleDiv = document.createElement("div");
        titleDiv.className = "lobby-name row-compact";
        titleDiv.textContent = lobbyName || "(no name metadata)";
        nameTd.appendChild(titleDiv);

        if (display.mod && display.mod === display.description) {
          appendLobbyMetadataLine(nameTd, "Mod / description", display.mod);
        } else {
          if (display.mod) appendLobbyMetadataLine(nameTd, "Mods", display.mod);
          if (display.description) {
            appendLobbyMetadataLine(nameTd, "Description", display.description);
          }
        }
        row.appendChild(nameTd);

        // 2. Players
        const playersTd = document.createElement("td");
        playersTd.className = "player-cell";
        const countDiv = document.createElement("div");
        countDiv.className = "player-count";
        countDiv.textContent = `${lobby.current_players} / ${lobby.max_players}`;
        playersTd.appendChild(countDiv);

        const bar = document.createElement("div");
        bar.className = "bar";
        const fill = document.createElement("div");
        fill.className = "bar-fill";
        const pct = lobby.max_players > 0
          ? Math.min(100, Math.round((lobby.current_players / lobby.max_players) * 100))
          : 0;
        fill.style.width = `${pct}%`;
        bar.appendChild(fill);
        playersTd.appendChild(bar);
        row.appendChild(playersTd);

        // 3. Status & Access
        const statusTd = document.createElement("td");
        const tags = document.createElement("div");
        tags.className = "tags";

        if (password === "1" || password.toLowerCase() === "true") {
          tags.appendChild(makeBadge("Password", "badge-warn"));
        } else if (password === "0" || password.toLowerCase() === "false") {
          tags.appendChild(makeBadge("Open", "badge-ok"));
        }

        if (display.status) {
          tags.appendChild(
            makeBadge(
              display.status,
              display.status.toLowerCase() === "running" ? "badge-blue" : "badge-muted"
            )
          );
        }

        if (tags.childElementCount === 0) {
          tags.appendChild(makeBadge("No metadata", "badge-muted"));
        }
        statusTd.appendChild(tags);
        row.appendChild(statusTd);

        // 4. Tag
        const tagTd = document.createElement("td");
        tagTd.className = "mono";
        tagTd.textContent = display.tag || "-";
        row.appendChild(tagTd);

        // 5. Version
        const versionTd = document.createElement("td");
        versionTd.className = "mono";
        const versionText = document.createElement("div");
        versionText.className = "row-compact";
        versionText.textContent = display.version || "-";
        versionText.title = display.version;
        versionTd.appendChild(versionText);
        row.appendChild(versionTd);

        // 6. Checksum
        const checksumTd = document.createElement("td");
        checksumTd.className = "checksum-cell";
        if (!display.checksum) {
          checksumTd.classList.add("mono");
          checksumTd.textContent = "-";
        } else {
          const checksumBadge = makeBadge(display.checksum, "badge-blue");
          checksumBadge.classList.add("mono", "checksum-short");
          checksumTd.appendChild(checksumBadge);
        }
        row.appendChild(checksumTd);

        // 7. Lobby ID
        const idTd = document.createElement("td");
        idTd.className = "mono";
        const joinLink = makeJoinLobbyLink(
          lobby.lobby_id,
          lobby.host_steam_id || lobbySteamId
        );
        if (joinLink) {
          joinLink.classList.add("row-compact");
          idTd.appendChild(joinLink);
        } else {
          const idText = document.createElement("div");
          idText.className = "row-compact";
          idText.textContent = lobby.lobby_id;
          idTd.appendChild(idText);
        }
        row.appendChild(idTd);

        // 8. Host Steam profile
        const hostTd = document.createElement("td");
        hostTd.className = "mono";
        const hostSteamId = lobby.host_steam_id || lobbySteamId;
        const hostLink = makeSteamProfileLink(hostSteamId);
        if (hostLink) {
          hostLink.classList.add("row-compact");
          hostTd.appendChild(hostLink);
        } else {
          hostTd.textContent = "-";
        }
        row.appendChild(hostTd);

        // 9. Actions
        const actionsTd = document.createElement("td");
        const actions = document.createElement("div");
        actions.className = "actions";

        const joinBtn = document.createElement("button");
        joinBtn.type = "button";
        joinBtn.className = "btn-ghost action-button action-button-primary";
        joinBtn.disabled = state.joiningIds.has(lobby.lobby_id)
          || state.joinedIds.has(lobby.lobby_id);
        joinBtn.textContent = state.joiningIds.has(lobby.lobby_id)
          ? "Fake Joining..."
          : state.joinedIds.has(lobby.lobby_id)
            ? "Fake Joined"
            : "Fake Join";
        joinBtn.title = "Join through Steamworks without launching the game";
        joinBtn.addEventListener("click", () => joinLobby(lobby.lobby_id));
        actions.appendChild(joinBtn);

        const isExpanded = state.expandedIds.has(lobby.lobby_id);
        const isWideExpanded = state.wideExpandedIds.has(lobby.lobby_id);
        if (isWideExpanded) row.classList.add("lobby-row-expanded");
        const inspectBtn = document.createElement("button");
        inspectBtn.type = "button";
        inspectBtn.className = "btn-ghost action-button";
        inspectBtn.textContent = isExpanded ? "Hide Meta" : "Raw Meta";
        inspectBtn.title = "Show raw Steam lobby metadata";
        inspectBtn.addEventListener("click", () => {
          if (state.expandedIds.has(lobby.lobby_id)) {
            state.expandedIds.delete(lobby.lobby_id);
          } else {
            state.expandedIds.add(lobby.lobby_id);
          }
          renderTable();
        });
        actions.appendChild(inspectBtn);

        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn-ghost action-button";
        copyBtn.textContent = "Copy ID";
        copyBtn.title = "Copy lobby ID";
        copyBtn.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(lobby.lobby_id);
            copyBtn.textContent = "Copied";
            setTimeout(() => { copyBtn.textContent = "Copy ID"; }, 1200);
          } catch {
            copyBtn.textContent = "Failed";
          }
        });
        actions.appendChild(copyBtn);

        actionsTd.appendChild(actions);
        row.appendChild(actionsTd);
        el.lobbyTableBody.appendChild(row);

        const wasWideExpanded = row.classList.contains("lobby-row-expanded");
        row.classList.remove("lobby-row-expanded");
        const isWide = [...row.querySelectorAll(".row-compact")]
          .some((value) => value.scrollHeight > value.clientHeight);
        if (wasWideExpanded) row.classList.add("lobby-row-expanded");
        if (isWide) {
          const moreBtn = document.createElement("button");
          moreBtn.type = "button";
          moreBtn.className = "btn-ghost action-button";
          moreBtn.textContent = isWideExpanded ? "See less" : "See more";
          moreBtn.setAttribute("aria-expanded", String(isWideExpanded));
          moreBtn.addEventListener("click", () => {
            if (state.wideExpandedIds.has(lobby.lobby_id)) {
              state.wideExpandedIds.delete(lobby.lobby_id);
            } else {
              state.wideExpandedIds.add(lobby.lobby_id);
            }
            renderTable();
          });
          actions.appendChild(moreBtn);
        }

        if (isExpanded) {
          const rawRow = document.createElement("tr");
          rawRow.className = "raw-row";
          const rawCell = document.createElement("td");
          rawCell.colSpan = 9;

          const entries = Object.entries(meta);
          if (entries.length === 0) {
            rawCell.textContent = "(no metadata)";
          } else {
            const grid = document.createElement("div");
            grid.className = "meta-grid";
            for (const [k, v] of entries) {
              const keyEl = document.createElement("div");
              keyEl.className = "meta-key";
              keyEl.textContent = k;
              const valEl = document.createElement("div");
              valEl.className = "meta-val";
              valEl.textContent = v;
              grid.appendChild(keyEl);
              grid.appendChild(valEl);
            }
            rawCell.appendChild(grid);
          }
          rawRow.appendChild(rawCell);
          el.lobbyTableBody.appendChild(rawRow);
        }
      }
    }

    async function fetchLobbies(forceRefresh) {
      if (state.loading) return;
      setLoading(true);
      try {
        const response = await fetch(
          forceRefresh ? "/api/lobbies?refresh=1" : "/api/lobbies",
          { cache: "no-store" }
        );
        const data = await response.json();
        state.lobbies = Array.isArray(data.lobbies) ? data.lobbies : [];
        updateStatusFilterOptions();
        state.fetchedAt = data.fetched_at || null;
        state.durationMs = data.duration_ms || 0;
        state.status = data.status || (response.ok ? "ok" : "error");
        state.error = data.error || null;
        state.stale = Boolean(data.stale);
      } catch (err) {
        state.status = "error";
        state.error = `Could not reach local server: ${err.message}`;
        state.stale = state.lobbies.length > 0;
      } finally {
        setLoading(false);
        resetCountdown();
        renderTable();
      }
    }

    function renderInspectionResult(data) {
      el.roomInspectResult.replaceChildren();
      if (data.status !== "ok") {
        el.roomInspectResult.textContent = data.message || data.error || "Could not inspect this lobby.";
        return;
      }

      const summary = document.createElement("div");
      summary.className = "room-inspect-summary";
      summary.textContent = `Room ${data.lobby_id}: ${data.current_players}/${data.max_players} players. ${data.message || "Inspection complete; left the lobby."}`;
      el.roomInspectResult.appendChild(summary);

      const members = document.createElement("div");
      members.className = "room-inspect-members";
      const inspectedMembers = [...(data.members || [])].sort((left, right) => {
        if (left.steam_id === data.host_steam_id) return -1;
        if (right.steam_id === data.host_steam_id) return 1;
        return 0;
      });
      let observerCard = null;
      for (const member of inspectedMembers) {
        const card = document.createElement("div");
        card.className = "room-inspect-member";
        const isHost = member.steam_id === data.host_steam_id || member.is_host === true;
        const isObserver = member.is_observer === true;
        if (isHost) card.classList.add("is-host");
        if (isObserver) {
          card.hidden = true;
          observerCard = card;
        }
        const avatar = document.createElement("canvas");
        avatar.width = 64;
        avatar.height = 64;
        drawSteamAvatar(avatar, member);
        const memberMain = document.createElement("div");
        memberMain.className = "room-inspect-member-main";
        if (isHost) {
          const hostBadge = document.createElement("span");
          hostBadge.className = "room-inspect-host-badge";
          hostBadge.textContent = "Host";
          memberMain.appendChild(hostBadge);
        }
        const profileLink = makeSteamProfileLink(member.steam_id);
        if (profileLink) {
          profileLink.classList.add("room-inspect-member-profile");
          profileLink.textContent = member.name || member.steam_id;
          memberMain.appendChild(profileLink);
        } else {
          const name = document.createElement("div");
          name.className = "room-inspect-member-name";
          name.textContent = member.name || member.steam_id || "Unknown member";
          memberMain.appendChild(name);
        }
        if (isHost) {
          const network = data.host_network || {};
          const addressUnavailable = network.address_status === "steam_identity_only"
            ? "Address not exposed (Steam identity only)"
            : "No server address advertised";
          const relayStatusMessages = {
            host_not_sharing: "Host has not opted in",
            lobby_mismatch: "Host is sharing for another lobby",
            host_location_expired: "Host's shared relay location expired",
            invalid_host_location: "Host relay location is invalid",
            local_location_unavailable: "Local Steam relay location unavailable",
            estimate_unavailable: "No route estimate available",
            unsupported: "Not supported by this Steamworks SDK",
          };
          const relayEstimate = network.relay_estimate_ms != null
            ? `${network.relay_estimate_ms} ms (estimated)`
            : relayStatusMessages[network.relay_estimate_status] || "Unavailable";
          const directPingStatusMessages = {
            no_address: "No host IP advertised",
            invalid_address: "Invalid host IP",
            no_reply: "No ICMP reply",
            utility_unavailable: "Ping utility unavailable",
            error: "ICMP ping failed",
            reply_rtt_unavailable: "ICMP reply; RTT unavailable",
          };
          const directPing = network.direct_ping_ms != null
            ? (network.direct_ping_ms === 0 ? "<1 ms" : `${network.direct_ping_ms} ms`)
            : directPingStatusMessages[network.direct_ping_status] || "Unavailable";
          const hostInfo = document.createElement("div");
          hostInfo.className = "room-inspect-host-info";
          const hostStats = [
            ["Steam ID", member.steam_id || "Unavailable"],
            ["IP address", network.ip_address || member.ip_address || addressUnavailable],
            ["Port", network.port ?? member.port ?? addressUnavailable],
            ["Lobby ping (published)", network.ping_ms != null ? `${network.ping_ms} ms` : "Not published by lobby"],
            ["Direct ICMP ping", directPing],
            ["Steam relay RTT estimate", relayEstimate],
            ["Packet loss", network.loss_percent != null ? `${network.loss_percent}%` : "Not measured by relay estimate"],
            ["Server", network.server_steam_id || member.server_steam_id || "No Steam server identity"],
          ];
          for (const [label, value] of hostStats) {
            const stat = document.createElement("div");
            stat.className = "room-inspect-host-stat";
            const statLabel = document.createElement("span");
            statLabel.textContent = label;
            const statValue = document.createElement("strong");
            statValue.textContent = String(value);
            stat.append(statLabel, statValue);
            hostInfo.appendChild(stat);
          }
          memberMain.appendChild(hostInfo);
        }
        const highlightBadge = document.createElement("span");
        highlightBadge.className = "badge";
        highlightBadge.hidden = true;
        memberMain.appendChild(highlightBadge);
        const categorySelect = createObservedPlayerCategorySelect(member);
        memberMain.appendChild(categorySelect);

        const updateBookmarkHighlight = () => {
          card.classList.remove(
            "bookmark-highlight-guidance",
            "bookmark-highlight-expert"
          );
          highlightBadge.hidden = true;
          const bookmark = state.playerBookmarks.find(
            (item) => item.steam_id === member.steam_id
          );
          const category = PLAYER_BOOKMARK_CATEGORIES.find(
            (item) => item.id === bookmark?.category
          );
          const highlight = PLAYER_BOOKMARK_HIGHLIGHT_STYLES[category?.highlight];
          if (!category || !highlight) return;
          card.classList.add(highlight.cardClass);
          highlightBadge.className = `badge ${highlight.badgeClass}`;
          highlightBadge.textContent = category.label;
          highlightBadge.hidden = false;
        };
        categorySelect.addEventListener("change", updateBookmarkHighlight);
        updateBookmarkHighlight();
        card.append(avatar, memberMain);
        members.appendChild(card);
      }
      if (observerCard) {
        const observerToggle = document.createElement("button");
        observerToggle.className = "btn-ghost";
        observerToggle.type = "button";
        observerToggle.textContent = "Show my Steam profile";
        observerToggle.setAttribute("aria-expanded", "false");
        observerToggle.setAttribute("aria-controls", "inspectedLobbyObserverCard");
        observerCard.id = "inspectedLobbyObserverCard";
        observerToggle.addEventListener("click", () => {
          observerCard.hidden = !observerCard.hidden;
          observerToggle.textContent = observerCard.hidden
            ? "Show my Steam profile"
            : "Hide my Steam profile";
          observerToggle.setAttribute("aria-expanded", String(!observerCard.hidden));
        });
        el.roomInspectResult.appendChild(observerToggle);
      }
      if (inspectedMembers.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "No other lobby members to show.";
        members.appendChild(empty);
      }
      el.roomInspectResult.appendChild(members);

      const metadata = data.metadata || {};
      const display = getLobbyMetadataDisplay(metadata);
      const sameModDescription = display.mod && display.mod === display.description;
      const displayEntries = [
        ["Mod / description", sameModDescription ? display.mod : ""],
        ["Mods", sameModDescription ? "" : display.mod],
        ["Description", sameModDescription ? "" : display.description],
        ["Status", display.status],
        ["Tag", display.tag],
        ["Version", display.version],
        ["Checksum", display.checksum]
      ].filter(([, value]) => typeof value === "string" && value.trim());
      if (displayEntries.length > 0) {
        const grid = document.createElement("div");
        grid.className = "meta-grid";
        for (const [key, value] of displayEntries) {
          const keyEl = document.createElement("div");
          keyEl.className = "meta-key";
          keyEl.textContent = key;
          const valueEl = document.createElement("div");
          valueEl.className = "meta-val";
          valueEl.textContent = value;
          grid.append(keyEl, valueEl);
        }
        el.roomInspectResult.appendChild(grid);
      }

      const rawEntries = Object.entries(metadata);
      if (rawEntries.length > 0) {
        const details = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Raw metadata";
        details.appendChild(summary);
        const grid = document.createElement("div");
        grid.className = "meta-grid";
        for (const [key, value] of rawEntries) {
          const keyEl = document.createElement("div");
          keyEl.className = "meta-key";
          keyEl.textContent = key;
          const valueEl = document.createElement("div");
          valueEl.className = "meta-val";
          valueEl.textContent = value;
          grid.append(keyEl, valueEl);
        }
        details.appendChild(grid);
        el.roomInspectResult.appendChild(details);
      }
    }

    function renderFriendLobbies(data) {
      el.friendLobbiesResult.replaceChildren();
      if (data.status !== "ok") {
        el.friendLobbiesResult.textContent = data.error || "Could not read Steam friend presence.";
        return;
      }

      const accountName = data.account?.name || "signed-in account";
      const friends = Array.isArray(data.friends) ? data.friends : [];
      const summary = document.createElement("div");
      summary.className = "room-inspect-summary";
      summary.textContent = `${friends.length} friend${friends.length === 1 ? "" : "s"} playing ${GAME_NAME} · Steam: ${accountName}`;
      el.friendLobbiesResult.appendChild(summary);

      if (friends.length === 0) {
        const empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "No friends currently share that they are playing this game.";
        el.friendLobbiesResult.appendChild(empty);
        return;
      }

      const cards = document.createElement("div");
      cards.className = "friend-presence-list";
      for (const [index, friend] of friends.entries()) {
        const card = document.createElement("article");
        card.className = "friend-presence-card";

        const row = document.createElement("div");
        row.className = "friend-presence-row";

        const avatar = document.createElement("canvas");
        avatar.width = 64;
        avatar.height = 64;
        avatar.className = "friend-presence-avatar";
        drawSteamAvatar(avatar, friend);

        const identity = document.createElement("div");
        identity.className = "friend-presence-identity";
        const profileLink = makeSteamProfileLink(friend.steam_id);
        if (profileLink) {
          profileLink.classList.add("friend-presence-name");
          profileLink.textContent = friend.name || friend.steam_id;
          identity.appendChild(profileLink);
        } else {
          const name = document.createElement("span");
          name.className = "friend-presence-name";
          name.textContent = friend.name || "Unknown Steam friend";
          identity.appendChild(name);
        }

        const status = document.createElement("span");
        status.className = "friend-presence-status";
        status.textContent = friend.lobby_id ? "Lobby shared" : "Lobby not shared";
        identity.appendChild(status);

        const detailsPanel = document.createElement("div");
        detailsPanel.className = "friend-presence-expanded";
        detailsPanel.id = `friend-presence-details-${index}`;
        detailsPanel.hidden = true;

        const toggle = document.createElement("button");
        toggle.className = "btn-ghost friend-presence-toggle";
        toggle.type = "button";
        toggle.textContent = "See more";
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-controls", detailsPanel.id);
        toggle.addEventListener("click", () => {
          const expanded = detailsPanel.hidden;
          detailsPanel.hidden = !expanded;
          toggle.textContent = expanded ? "See less" : "See more";
          toggle.setAttribute("aria-expanded", String(expanded));
        });

        row.append(avatar, identity, toggle);

        const presence = friend.presence || {};
        const metadata = Object.entries(friend.lobby_metadata || {});
        const detailLines = [];
        if (presence.country) detailLines.push(`Country: ${presence.country}`);
        if (presence.year) detailLines.push(`Year: ${presence.year}`);
        if (friend.lobby_id) {
          detailLines.push(`Lobby ID: ${friend.lobby_id}`);
          if (metadata.length === 0 && !friend.lobby_metadata_error) {
            detailLines.push("No displayable lobby metadata was shared.");
          }
        } else {
          detailLines.push("Steam did not share a lobby ID; lobby metadata is unavailable.");
        }
        if (friend.lobby_metadata_error) detailLines.push(friend.lobby_metadata_error);
        const detailText = document.createElement("div");
        detailText.className = "friend-presence-details";
        detailText.textContent = detailLines.join(" · ") || "No additional details available.";
        detailsPanel.appendChild(detailText);

        if (metadata.length > 0) {
          const grid = document.createElement("div");
          grid.className = "meta-grid";
          for (const [key, value] of metadata) {
            const keyEl = document.createElement("div");
            keyEl.className = "meta-key";
            keyEl.textContent = key;
            const valueEl = document.createElement("div");
            valueEl.className = "meta-val";
            valueEl.textContent = value;
            grid.append(keyEl, valueEl);
          }
          detailsPanel.appendChild(grid);
        }

        card.append(row, detailsPanel);
        cards.appendChild(card);
      }
      el.friendLobbiesResult.appendChild(cards);
    }

    async function checkFriendLobbies() {
      if (state.friendDataLoading) return;
      state.friendDataLoading = true;
      el.friendLobbiesButton.disabled = true;
      el.friendLobbiesButton.textContent = "Checking...";
      el.friendLobbiesResult.textContent = state.friendAuthMode === "hosted"
        ? "Loading your companion's latest Steam friend presence..."
        : "Checking friends' visible Steam presence...";
      try {
        const endpoint = state.friendAuthMode === "hosted"
          ? "/api/companion/data"
          : "/api/steam/friends/lobbies";
        const response = await fetch(endpoint, { cache: "no-store" });
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.error || `Steam request failed (${response.status}).`);
        }
        if (data.status === "companion_disconnected") {
          state.friendDataLoaded = false;
          el.friendLobbiesResult.textContent = "Your companion is not connected. Pair the PC running Steam first.";
          return;
        }
        renderFriendLobbies(data);
        state.friendDataLoaded = true;
      } catch (error) {
        el.friendLobbiesResult.textContent = `Could not check Steam friends: ${error.message}`;
      } finally {
        state.friendDataLoading = false;
        el.friendLobbiesButton.disabled = (
          state.friendAuthMode === "hosted"
          && state.friendAuth?.companion_connected !== true
        );
        el.friendLobbiesButton.textContent = "Check friends";
      }
    }

    el.friendLobbiesButton.addEventListener("click", checkFriendLobbies);

    function updateFriendAuthControls(auth) {
      const wasConnected = state.friendAuth?.companion_connected === true;
      state.friendAuth = auth;
      const authenticated = auth.authenticated === true;
      const connected = auth.companion_connected === true;
      if (!authenticated || (wasConnected && !connected)) {
        state.friendDataLoaded = false;
        el.friendLobbiesResult.replaceChildren();
      }
      el.friendAuthControls.hidden = false;
      el.steamLoginLink.hidden = authenticated;
      el.companionPairButton.hidden = !authenticated || connected;
      el.companionDisconnectButton.hidden = !authenticated || !connected;
      el.steamLogoutButton.hidden = !authenticated;
      el.friendLobbiesButton.hidden = !authenticated;
      el.friendLobbiesButton.disabled = !connected;
      el.companionPairButton.textContent = el.friendPairingInstructions.hidden
        ? "Pair this PC"
        : "Generate new pairing code";
      if (!authenticated) {
        el.friendAuthStatus.textContent = "Sign in with the Steam account you want to view.";
        el.friendPairingInstructions.hidden = true;
        return;
      }
      if (connected) {
        el.friendAuthStatus.textContent = `Steam account ${auth.steam_id} · companion connected`;
      } else if (!el.friendPairingInstructions.hidden) {
        el.friendAuthStatus.textContent = "Waiting for the matching Steam companion to connect…";
      } else {
        el.friendAuthStatus.textContent = `Steam account ${auth.steam_id} · companion not connected`;
      }
    }

    async function refreshFriendAuthStatus() {
      const response = await fetch("/api/auth/status", { cache: "no-store" });
      if (!response.ok) {
        throw new Error(`Authentication status request failed (${response.status}).`);
      }
      const auth = await response.json();
      state.friendAuthMode = auth.mode === "hosted" ? "hosted" : "local";
      if (state.friendAuthMode === "local") {
        el.friendAuthControls.hidden = true;
        el.friendLobbiesButton.hidden = false;
        return;
      }
      updateFriendAuthControls(auth);
      if (
        auth.authenticated
        && auth.companion_connected
        && !state.friendDataLoaded
        && !state.friendDataLoading
      ) {
        checkFriendLobbies();
      }
    }

    async function postHostedAction(endpoint) {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "X-CSRF-Token": state.friendAuth?.csrf_token || "" },
        cache: "no-store",
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || `Request failed (${response.status}).`);
      }
      return data;
    }

    el.companionPairButton.addEventListener("click", async () => {
      el.companionPairButton.disabled = true;
      try {
        const pairing = await postHostedAction("/api/companion/pair");
        el.friendPairingInstructions.hidden = false;
        el.friendPairingCommand.textContent =
          `python companion.py --server "${pairing.server_url}" --pair-code "${pairing.pair_code}"`;
        el.friendPairingExpiry.textContent =
          `This one-time code expires in ${pairing.expires_in} seconds.`;
        el.friendPairingCopyButton.textContent = "Copy command";
        el.friendPairingCopyStatus.textContent = "";
        el.friendAuthStatus.textContent = "Waiting for the matching Steam companion to connect…";
      } catch (error) {
        el.friendAuthStatus.textContent = `Could not create pairing code: ${error.message}`;
      } finally {
        el.companionPairButton.disabled = false;
      }
    });

    el.friendPairingCopyButton.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(el.friendPairingCommand.textContent || "");
        el.friendPairingCopyButton.textContent = "Copied";
        el.friendPairingCopyStatus.textContent = "Command copied to clipboard.";
      } catch {
        el.friendPairingCopyButton.textContent = "Copy failed";
        el.friendPairingCopyStatus.textContent =
          "Clipboard access failed. Select and copy the command above.";
      }
    });

    el.companionDisconnectButton.addEventListener("click", async () => {
      try {
        await postHostedAction("/api/companion/disconnect");
        el.friendPairingInstructions.hidden = true;
        state.friendDataLoaded = false;
        await refreshFriendAuthStatus();
        el.friendLobbiesResult.replaceChildren();
      } catch (error) {
        el.friendAuthStatus.textContent = `Could not disconnect companion: ${error.message}`;
      }
    });

    el.steamLogoutButton.addEventListener("click", async () => {
      try {
        await postHostedAction("/api/auth/logout");
        state.friendAuth = null;
        state.friendDataLoaded = false;
        el.friendPairingInstructions.hidden = true;
        el.friendLobbiesResult.replaceChildren();
        await refreshFriendAuthStatus();
      } catch (error) {
        el.friendAuthStatus.textContent = `Could not sign out: ${error.message}`;
      }
    });

    async function startFriendAuthStatusPolling() {
      try {
        await refreshFriendAuthStatus();
      } catch (error) {
        state.friendAuthMode = "hosted";
        el.friendAuthControls.hidden = false;
        el.friendAuthStatus.textContent = `Could not verify sign-in status: ${error.message}`;
        el.friendLobbiesButton.hidden = true;
      }
      if (state.friendAuthMode === "local") return;
      if (state.friendAuthTimerId !== null) clearInterval(state.friendAuthTimerId);
      state.friendAuthTimerId = setInterval(async () => {
        if (state.friendAuthMode !== "hosted") return;
        try {
          await refreshFriendAuthStatus();
        } catch (error) {
          el.friendAuthStatus.textContent = `Could not verify companion status: ${error.message}`;
        }
      }, 10000);
    }

    configureBookmarkCategorySelect(el.bookmarkCategory);
    renderBookmarkCategoryGuide();
    renderPlayerBookmarks();
    el.bookmarkSidebarToggle.addEventListener("click", () => {
      const expanded = el.bookmarkSidebarToggle.getAttribute("aria-expanded") !== "true";
      el.workspace.classList.toggle("bookmarks-collapsed", !expanded);
      el.bookmarkSidebar.classList.toggle("is-collapsed", !expanded);
      el.bookmarkSidebarContent.hidden = !expanded;
      el.bookmarkSidebarToggleLabel.textContent = expanded ? "Collapse" : "Expand";
      el.bookmarkSidebarToggle.setAttribute("aria-expanded", String(expanded));
      el.bookmarkSidebarToggle.setAttribute(
        "aria-label",
        `${expanded ? "Collapse" : "Expand"} player bookmarks`
      );
    });

    el.playerBookmarkForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const steamId = el.bookmarkSteamId.value.trim();
      const category = el.bookmarkCategory.value;
      const existing = state.playerBookmarks.some(
        (bookmark) => bookmark.steam_id === steamId
      );
      if (savePlayerBookmark(steamId, el.bookmarkDisplayName.value, category)) {
        el.playerBookmarkForm.reset();
        state.bookmarkMessage = existing ? "Player bookmark updated." : "Player bookmarked.";
        renderPlayerBookmarks();
      }
    });

    el.gameConfigToggle.addEventListener("click", () => {
      const opening = el.gameConfigPanel.hidden;
      el.gameConfigPanel.hidden = !opening;
      el.gameConfigToggle.setAttribute("aria-expanded", String(opening));
      if (opening) el.gamePresetSelect.focus();
    });

    document.addEventListener("click", (event) => {
      if (
        el.gameConfigPanel.hidden
        || el.gameConfigPanel.contains(event.target)
        || el.gameConfigToggle.contains(event.target)
      ) {
        return;
      }
      el.gameConfigPanel.hidden = true;
      el.gameConfigToggle.setAttribute("aria-expanded", "false");
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !el.gameConfigPanel.hidden) {
        el.gameConfigPanel.hidden = true;
        el.gameConfigToggle.setAttribute("aria-expanded", "false");
        el.gameConfigToggle.focus();
      }
    });

    el.gamePresetSelect.addEventListener("change", () => {
      const custom = el.gamePresetSelect.value === "custom";
      el.customGameFields.hidden = !custom;
      el.customGameName.required = custom;
      el.customGameAppId.required = custom;
      el.gameConfigStatus.textContent = "";
      el.gameConfigStatus.className = "game-config-status";
    });

    async function waitForMonitorRestart(game) {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      const deadline = Date.now() + 120000;
      let lastError = "The restarted monitor has not responded yet.";
      while (Date.now() < deadline) {
        try {
          const response = await fetch("/api/health", { cache: "no-store" });
          const health = await response.json();
          const selectedGameIsActive = (
            health.app_id === Number(game.app_id)
            && health.game_name === game.game_name
          );
          const defaultGameIsActive = (
            health.app_id === Number(GAME_PRESETS.hoi4.app_id)
            && health.game_name === GAME_PRESETS.hoi4.game_name
          );
          const previousGameIsActive = (
            health.app_id === Number(document.body.dataset.appId)
            && health.game_name === GAME_NAME
          );
          if (
            response.ok
            && previousGameIsActive
            && !selectedGameIsActive
          ) {
            el.gameConfigStatus.textContent =
              `Could not switch to ${game.game_name}; the previous game configuration was restored.`;
            el.gameConfigStatus.className = "game-config-status error";
            return;
          }
          if (response.ok && (selectedGameIsActive || defaultGameIsActive)) {
            let launchResult = "";
            if (health.game_launch_status === "not_installed") {
              launchResult = "not_installed";
            } else if (health.game_launch_status === "failed") {
              launchResult = "launch_failed";
            } else if (defaultGameIsActive && !selectedGameIsActive) {
              launchResult = "fallback";
            }
            if (launchResult) {
              const nextUrl = new URL(window.location.href);
              nextUrl.searchParams.set("game_switch_result", launchResult);
              window.location.assign(nextUrl);
              return;
            }
            window.location.reload();
            return;
          }
          lastError = response.ok
            ? "The monitor is still starting with the selected game."
            : `The monitor returned HTTP ${response.status}.`;
        } catch (error) {
          lastError = error.message || "The monitor is still restarting.";
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      el.gameConfigStatus.textContent =
        `Settings were saved, but the monitor did not restart. ${lastError}`;
      el.gameConfigStatus.className = "game-config-status error";
    }

    const gameSwitchResult = new URLSearchParams(window.location.search)
      .get("game_switch_result");
    const switchResultMessages = {
      fallback: "The selected game could not start. The monitor has returned to Hearts of Iron IV.",
      not_installed: "The lobby monitor is active, but this game is not installed, so Steam could not launch it.",
      launch_failed: "The lobby monitor is active, but Steam could not launch the selected game.",
    };
    if (switchResultMessages[gameSwitchResult]) {
      el.gameConfigPanel.hidden = false;
      el.gameConfigToggle.setAttribute("aria-expanded", "true");
      el.gameConfigStatus.textContent = switchResultMessages[gameSwitchResult];
      el.gameConfigStatus.className = "game-config-status error";
      const cleanUrl = new URL(window.location.href);
      cleanUrl.searchParams.delete("game_switch_result");
      window.history.replaceState(null, "", cleanUrl);
    }

    el.gameConfigForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const preset = GAME_PRESETS[el.gamePresetSelect.value];
      const game = preset || {
        game_name: el.customGameName.value.trim(),
        app_id: el.customGameAppId.value.trim(),
      };
      if (!game.game_name || !game.app_id) return;
      if (!window.confirm(
        `Save ${game.game_name} (AppID ${game.app_id})? The monitor will restart automatically.`
      )) {
        return;
      }

      el.saveGameConfigButton.disabled = true;
      el.gameConfigStatus.textContent = "Saving game settings...";
      el.gameConfigStatus.className = "game-config-status";
      try {
        const response = await fetch("/api/game", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(game),
          cache: "no-store",
        });
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.error || `Could not save game settings (${response.status}).`);
        }
        if (data.restart_required) {
          el.gameConfigStatus.textContent =
            `Saved ${data.game_name} (AppID ${data.app_id}). Restarting the monitor...`;
          el.gameConfigStatus.className = "game-config-status success";
          await waitForMonitorRestart(game);
        } else {
          el.gameConfigStatus.textContent =
            `${data.game_name} (AppID ${data.app_id}) is already active.`;
          el.gameConfigStatus.className = "game-config-status success";
        }
      } catch (error) {
        el.gameConfigStatus.textContent = error.message || "Could not save game settings.";
        el.gameConfigStatus.className = "game-config-status error";
      } finally {
        el.saveGameConfigButton.disabled = false;
      }
    });

    el.roomInspectForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const lobbyId = el.roomIdInput.value.trim();
      if (
        !/^\d+$/.test(lobbyId)
        || lobbyId.length > 20
        || BigInt(lobbyId) <= 0n
        || BigInt(lobbyId) > 0xFFFFFFFFFFFFFFFFn
      ) {
        el.roomInspectResult.textContent = "Enter a valid positive 64-bit lobby ID.";
        return;
      }

      el.roomInspectButton.disabled = true;
      el.roomInspectButton.textContent = "Inspecting...";
      el.roomInspectResult.textContent = "Joining the lobby to inspect it...";
      try {
        const response = await fetch("/api/inspect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lobby_id: lobbyId }),
        });
        const data = await response.json();
        renderInspectionResult(data);
      } catch (error) {
        el.roomInspectResult.textContent = `Could not inspect the lobby: ${error.message}`;
      } finally {
        el.roomInspectButton.disabled = false;
        el.roomInspectButton.textContent = "Join to inspect";
      }
    });

    el.roomIdInput.addEventListener("input", () => {
      el.roomConnectButton.disabled = !isValidLobbyId(el.roomIdInput.value);
    });

    el.roomConnectButton.addEventListener("click", () => {
      const lobbyId = el.roomIdInput.value.trim();
      if (!isValidLobbyId(lobbyId)) return;
      const appId = document.body.dataset.appId;
      const numericAppId = Number(appId);
      if (
        !/^\d+$/.test(appId || "")
        || !Number.isSafeInteger(numericAppId)
        || numericAppId <= 0
        || numericAppId > 0xFFFFFFFF
      ) {
        el.roomInspectResult.textContent = "The configured Steam AppID is unavailable.";
        return;
      }
      window.location.href = `steam://joinlobby/${appId}/${lobbyId}`;
      el.roomInspectResult.textContent =
        `Sent lobby ${lobbyId} to Steam. HOI4 should open or receive the join request; `
        + "the in-game connection can take a moment and may be rejected by Steam.";
    });

    function resetCountdown() {
      const interval = Number(el.autoRefreshSelect.value);
      state.countdownSeconds = interval;
      updateCountdownLabel();
    }

    function updateCountdownLabel() {
      const interval = Number(el.autoRefreshSelect.value);
      if (interval <= 0) {
        el.countdownText.textContent = "";
      } else {
        el.countdownText.textContent = `(${state.countdownSeconds}s)`;
      }
    }

    function startCountdownTimer() {
      if (state.timerId !== null) clearInterval(state.timerId);
      state.timerId = setInterval(() => {
        const interval = Number(el.autoRefreshSelect.value);
        if (interval <= 0 || state.loading) return;
        state.countdownSeconds -= 1;
        if (state.countdownSeconds <= 0) {
          fetchLobbies(true);
        } else {
          updateCountdownLabel();
        }
      }, 1000);
    }

    el.refreshBtn.addEventListener("click", () => fetchLobbies(true));
    el.autoRefreshSelect.addEventListener("change", resetCountdown);
    el.profileJoinGameForm.addEventListener("submit", lookupProfileJoinGame);
    const connectCollapseToggle = (button, content) => {
      button.addEventListener("click", () => {
        const expanded = button.getAttribute("aria-expanded") !== "true";
        content.hidden = !expanded;
        button.textContent = expanded ? "Collapse" : "Expand";
        button.setAttribute("aria-expanded", String(expanded));
      });
    };
    connectCollapseToggle(el.profileJoinGameToggle, el.profileJoinGameContent);
    connectCollapseToggle(el.roomInspectToggle, el.roomInspectContent);
    initializeColumnResizers();
    const resetPaginationAndRender = () => {
      state.currentLobbyPage = 1;
      renderTable();
    };
    el.lobbyPreviousPage.addEventListener("click", () => {
      state.currentLobbyPage -= 1;
      renderTable();
    });
    el.lobbyNextPage.addEventListener("click", () => {
      state.currentLobbyPage += 1;
      renderTable();
    });
    el.searchInput.addEventListener("input", resetPaginationAndRender);
    el.statusFilter.addEventListener("change", resetPaginationAndRender);
    el.accessFilter.addEventListener("change", resetPaginationAndRender);
    el.hasSlotsCheckbox.addEventListener("change", resetPaginationAndRender);
    el.hideEmptyMetaCheckbox.addEventListener("change", resetPaginationAndRender);
    el.sortSelect.addEventListener("change", resetPaginationAndRender);

    resetCountdown();
    startCountdownTimer();
    fetchLobbies(false);
    startFriendAuthStatusPolling();
