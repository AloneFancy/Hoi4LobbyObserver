---
name: deploy
description: Prepare the next tagged standalone release and ask before publishing it.
agent: agent
---

Prepare the next standalone release for `AloneFancy/Hoi4LobbyObserver`. Do not
publish anything until the user explicitly confirms at the end.

## Preflight

1. Inspect the repository, current branch, configured `origin`, and worktree.
   The branch must be `main`, `origin` must point to
   `https://github.com/AloneFancy/Hoi4LobbyObserver.git`, and the worktree must
   have no staged, unstaged, or untracked changes. If any check fails, stop and
   explain the blocker; do not stash, reset, clean, or switch branches.
2. Fetch tags and `origin/main` (`git fetch origin --tags`). Stop if fetching
   fails or if `origin/main` is not an ancestor of local `HEAD`; ask the user to
   update/synchronize rather than overwriting remote work.
3. Find the latest reachable release tag with
   `git describe --tags --abbrev=0 HEAD`. The tag must match `vN.N` or `vN.N.N`.
   Increment its final numeric component, preserving its digit width (for
   example, `v1.06` becomes `v1.07`, and `v1.0.0` becomes `v1.0.1`). If the
   format is unsupported or the resulting tag already exists, stop and explain.
4. Inspect the commits and file changes from the latest tag through `HEAD`.
   If there are no commits in that range, stop rather than creating an empty
   release. Derive concise, user-facing highlights from the actual changes;
   verify details in diffs rather than relying on commit subjects alone.

## Prepare the release locally

1. Edit only the `body` in `.github/workflows/release-standalone.yml`. Keep
   this release-description format:

   ```markdown
   Windows x64 and macOS universal2 standalone ZIPs.

   `steam_api64.dll` is not included in the Windows ZIP. Obtain it from the official Steamworks SDK and place it beside `hoi4lobby.exe`; see the README for setup details.

   `libsteam_api.dylib` is not included in the macOS ZIP. Obtain the universal x64/arm64 library from the official Steamworks SDK and place it beside the `hoi4lobby` executable; see the README for setup details.

   **Full Changelog**:
   [https://github.com/AloneFancy/Hoi4LobbyObserver/compare/<previous-tag>...<next-tag>](https://github.com/AloneFancy/Hoi4LobbyObserver/compare/<previous-tag>...<next-tag>)

   - <concise user-facing change>
   - <concise user-facing change>
   ```

   Replace `<previous-tag>` with the latest release tag and `<next-tag>` with
   the computed tag. Put the verified, concise user-facing change bullets
   immediately below the Full Changelog link; do not add a `Highlights:` heading
   or place bullets above the link. Preserve both ZIP names and the Windows
   and macOS Steamworks runtime/setup details exactly. Preserve the workflow's
   build, packaging, permissions, and release settings.
2. Review the resulting diff and ensure it changes only that release body.
   Do not include secrets, raw commit logs, or internal implementation detail
   in the public highlights.
3. Commit only `.github/workflows/release-standalone.yml` with a descriptive
   release-notes commit message, and NO co author at all, just a single author.


   If the edit, review, or commit fails, stop without creating a tag.
4. Verify the commit changed only `.github/workflows/release-standalone.yml`
   and the worktree is clean. If not, stop without creating a tag.
5. Create an annotated local tag for the computed next version, pointing at the
   release-notes commit. Do not push. Verify the tag points at `HEAD` and report
   the tag, commit, and drafted highlights.
6. Only after all local preparation succeeds, use `ask_user` to ask:
   “Push `main` and tag `<tag>` to `origin` to publish the release?”
   Offer clear choices: **Push release** or **Keep local only**.

## After confirmation

- If the user chooses **Push release**, run the non-forced command
  `git push origin main refs/tags/<tag>`. Report the result. If it fails, do not
  force-push or delete local commits/tags; explain the failure.
- Do not separately create or edit a GitHub Release; pushing the tag triggers
  the repository's existing release workflow.
- If the user chooses **Keep local only**, do not push. Leave the local commit
  and tag in place and report how to publish them later.
- If the user declines, cancels, or gives no explicit approval, do not push.
