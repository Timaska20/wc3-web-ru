# Experimental Windows native LAN build — developer staging only

NOT a user-ready package. This is an unrun candidate workflow; do not publish or
present it as tested. To try it, review and copy `.github/workflows/` and
`lan/windows/` to a repository, manually dispatch the workflow and examine its
logs and Windows artifact. The workflow downloads pinned public sources and
uses the user's existing modern-maps patch; it must never upload game assets.
The Git SHAs are fixed but runners, MSYS2 packages and actions use moving
versions, so this is source-reproducible in intent, not bit-for-bit verified.

The artifact contains an executable, game libraries, project-owned share files,
and dependency DLLs. It does **not** contain a WebSocket bridge, launcher or
third-party DLL license notices, and is not ready for redistribution. GitHub
Actions CI builds the executable on Windows, not in the isolated target LAN.
Manually verify DLL licenses and include notices before distribution.

The Linux casefold fallback is disabled under `_WIN32`, because ordinary NTFS
lookups are commonly case-insensitive. This does not establish compatibility
with the user's Windows resources, a case-sensitive Windows directory, or all
filesystem paths; validate with an actual copy of those local resources.
The loopback UDP patch applies cross-platform but has not been built or
verified on Windows. SDL2/libepoxy/OpenGL DLLs are packaged by the upstream
bundle helper; headless/dedicated startup on a real clean Windows system is
untested.

The Linux runner is POSIX-only (`/sys/class/net`, `stdbuf`, `SIGTERM`, Node.js,
and an explicit sandbox guard) and must not be shipped as a Windows launcher.
The engine Windows dedicated console polls `_kbhit()` in `Sys_ConsoleInput`;
redirected Python subprocess stdin pipes will not behave like a keyboard.
The Makefile links `-mwindows`, so normal console input/log visibility also
needs explicit verification. Implement a supported Windows pipe adapter or an
in-engine startup mechanism, verify lifecycle and slot timing, and only then
write Windows commands. The engine needs `lobby_start`, `lobby_config`, slots,
and later `startmatch`; `+map` alone does not start the network listener.

Neither a Python WebSocket-to-UDP bridge, secure browser origin/access handling,
WebSocket transport, local HTTP/HTTPS delivery for an offline LAN, nor a second
Windows client's real signon and game synchronization has been tested. Python
stdlib has no complete WebSocket server; do not imply `python -m http.server`
provides the bridge. Supply and license an offline bridge dependency or a
properly tested implementation. A LAN-hosted `http://<LAN-IP>` page is not a
secure context, so current browser resource import cannot simply be hosted with
`python -m http.server` for all clients. The intended offline origin strategy
must be selected and tested separately.
