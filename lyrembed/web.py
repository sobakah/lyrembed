"""The browser front end: a small HTTP server on 127.0.0.1 and its JSON API.

The page (static/) is plain HTML and JavaScript with Preact and htm copied
into the package, so there is no build step and nothing is loaded from the
internet. Only this machine can connect, and only with the token from the
address lyrembed opens, which the first visit turns into a cookie. Every
change to a file goes through core, like the terminal's.

With --listen (server mode, servermode.py) the same server answers the home
network instead: behind a login, inside one folder, without the desktop's
actions (Quit, updates, Picard, Import a CD).
"""

from __future__ import annotations

import hashlib
import hmac
import html
import itertools
import json
import logging
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import config, container, core, i18n, providers, selfupdate, servermode, tagging, text, ui
from .i18n import mark, tr, trn
from .providers import Candidate, CachedSearch, SearchReport
from .tagging import MetadataCache, TaggingError, TrackMeta

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).with_name("static")
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    # lyrembed's own icon only: covers never come from here.
    ".svg": "image/svg+xml",
}
# Cookies belong to a host, not a port: two pages on 127.0.0.1 (a second
# lyrembed, lyrembed and cdport handing a tab to each other) would overwrite
# each other's token under one name. The port goes into the name.
COOKIE = "lyrembed_token"


def cookie_name(port: int) -> str:
    return f"{COOKIE}_{port}"
# A page pings every 15 s; Chrome runs a hidden tab's timers only once a
# minute, so silence shorter than that does not mean the page is gone.
HEARTBEAT_TIMEOUT = 90.0
# Reloading sends "closing" just like closing the tab; the reloaded page pings
# again within this time.
CLOSE_GRACE = 10.0
# Everything the page needs comes from lyrembed itself; lyrics are text and
# never become markup, but a policy keeps it that way should a bug try.
_CSP = ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'none'")
MAX_BODY = 4 * 1024 * 1024
_AUDIO_TYPES = {".flac": "audio/flac", ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
                ".opus": "audio/ogg", ".m4a": "audio/mp4"}
_RANGE = re.compile(r"bytes=(\d*)-(\d*)")
# A cover file larger than this is no cover.
MAX_COVER_FILE = 20 * 1024 * 1024
_CHUNK = 256 * 1024
MAX_FOLDER_ENTRIES = 500


class ApiError(Exception):
    """A request the page should show as a message, with its HTTP status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# --- what the page gets ------------------------------------------------------
_PROVIDER_NAMES = {"LRCLIB": "LRCLIB", "NETEASE": "NetEase", "QQMUSIC": "QQ Music",
                   "MEGALOBIZ": "Megalobiz", "SYNCEDLYRICS": "syncedlyrics"}


def _status(meta: TrackMeta) -> str:
    if meta.error:
        return "unreadable"
    if meta.lyrics:
        return "sync" if text.has_timestamps(meta.lyrics) else "plain"
    if not meta.is_taggable:
        return "incomplete"
    return "none"


def candidate_json(cand: Candidate, number: int) -> dict:
    return {
        "number": number,
        "provider": cand.provider,
        "providerName": _PROVIDER_NAMES.get(cand.provider, cand.provider),
        "artist": cand.artist,
        "title": cand.title,
        "album": cand.album,
        "text": cand.text,
        "synced": cand.synced,
        "script": "latin" if cand.latin else "mixed" if cand.mixed else "original",
        "duration": cand.duration if cand.has_duration else None,
        # The difference only means something with both lengths known.
        "diff": cand.diff if cand.duration_checked else None,
        "exact": cand.exact,
        "unverified": cand.unverified,
        "mismatch": [label for label, ok in ((tr("artist"), cand.match_artist), (tr("title"), cand.match_title))
                     if not ok],
        "url": cand.url,
        "description": core.describe_candidate(number, cand),
    }


def report_json(entry: CachedSearch, artist: str, cached: bool) -> dict:
    report: SearchReport = entry.report
    aliases = text.get_artist_aliases(text.clean_tag(artist) or artist) if not report.aliases_searched else []
    count = len(report.candidates)
    return {
        "cached": cached,
        "candidates": [candidate_json(c, i) for i, c in enumerate(report.candidates, 1)],
        "unrelated": [candidate_json(c, i) for i, c in enumerate(report.unrelated, count + 1)],
        "highlight": entry.highlight,
        "errors": report.errors,
        "instrumental": report.instrumental_summary() if report.instrumental else "",
        "fallback": core.fallback_sources(report, artist),
        "rateLimited": report.rate_limited,
        "unsearchedAliases": aliases,
    }


def _is_alac(path: Path) -> bool:
    """Apple Lossless in an M4A file: Chrome and Firefox refuse to play it
    (tested 2026-10-21), AAC in the same container plays."""
    if path.suffix.lower() != ".m4a":
        return False
    try:
        from mutagen.mp4 import MP4

        return MP4(path).info.codec == "alac"
    except Exception:  # unreadable: let the browser try and report it
        return False


# --- importing a CD with cdport -----------------------------------------------
# cdport's lines this reads (cdport/web.py, RUNNING_LINE and FINISHED_LINE):
# its page's address, and the album folder when the run is done.
_CDPORT_PAGE = re.compile(r"cdport is running at "
                          r"(http://(?:127\.0\.0\.1|localhost):\d+/\?token=[A-Za-z0-9_-]+)")
_CDPORT_DONE = re.compile(r"^cdport finished: (.+)$")
# After cdport sends the tab back, lyrembed's page needs a moment to load:
# until then, its "closing" from leaving does not count.
IMPORT_GRACE = 30.0


def find_cdport() -> str | None:
    """The cdport command, if it is installed: on PATH, else in ~/.local/bin,
    where pipx puts it even when PATH lacks that folder."""
    found = shutil.which("cdport")
    if found is None:
        local = Path.home() / ".local" / "bin" / "cdport"
        found = str(local) if local.is_file() else None
    return found


PICARD_FLATPAK = "org.musicbrainz.Picard"


def find_picard(flatpak_apps: list[Path] | None = None) -> list[str] | None:
    """The command that opens files in MusicBrainz Picard: its program on
    PATH, else its Flatpak (run on the host from a container). Picard 3
    hands the files to a Picard that is already open."""
    found = shutil.which("picard")
    if found:
        return [found]
    if flatpak_apps is None:
        flatpak_apps = [Path.home() / ".local/share/flatpak/app", Path("/var/lib/flatpak/app"),
                        container.HOST_ROOT / "var/lib/flatpak/app"]
    if any((folder / PICARD_FLATPAK).is_dir() for folder in flatpak_apps):
        return container.flatpak_on_host(["flatpak", "run", PICARD_FLATPAK])
    return None


class Import:
    """cdport running for lyrembed's page: started with this page as its
    way back, and read to its end for the album it imported."""

    def __init__(self, command: list[str]) -> None:
        self.command = command
        self.url = ""
        self.album: Path | None = None
        self.ended_at: float | None = None
        self.lines: list[str] = []
        self._found = threading.Event()
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, errors="replace")
        threading.Thread(target=self._read, name="lyrembed-import", daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            line = line.rstrip("\n")
            self.lines = (self.lines + [line])[-20:]
            if not self.url and (page := _CDPORT_PAGE.search(line)):
                self.url = page.group(1)
                self._found.set()
            elif done := _CDPORT_DONE.match(line):
                self.album = Path(done.group(1))
        self.process.wait()
        self.ended_at = time.monotonic()
        self._found.set()

    def wait_for_page(self, timeout: float) -> str:
        self._found.wait(timeout)
        return self.url

    @property
    def running(self) -> bool:
        # Not the process: it can be gone while its last line, the album,
        # still waits to be read, and the page stops asking once this is False.
        return self.ended_at is None


# --- bulk runs -----------------------------------------------------------------
JOB_LABELS = mark({
    "fetch": "Fetch lyrics automatically",
    "romanize": "Romanize embedded lyrics",
    "sidecars": "Extract embedded lyrics to .lrc files",
    "delete": "Delete embedded lyrics",
    "isrc": "Add missing ISRCs from MusicBrainz",
})
# The runs that can be dry runs.
DRY_RUN_JOBS = ("fetch", "isrc")


class Job:
    """A batch or bulk run in a thread of its own; the page reads its rows as
    they come. Stopping takes effect between tracks: a search that has started
    finishes, a rate-limit pause ends at once."""

    def __init__(self, action: str, total: int, indices: dict[Path, int], backup_root: Path | None,
                 dry_run: bool) -> None:
        self.action = action
        self.label = JOB_LABELS[action]
        self.total = total
        self.dry_run = dry_run
        self.backup_root = backup_root
        self.rows: list[dict] = []
        # For the summary at the end (an ISRC run's albums to check).
        self.outcomes: list[core.Outcome] = []
        self.current = ""
        self.running = True
        self.error = ""
        self.tally = core.Tally()
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        # The folder it was started on: in server mode, no two runs work on
        # overlapping folders (Pages.busy).
        self.folder: Path | None = None
        self._indices = indices
        self._lock = threading.Lock()

    def _add(self, row: dict) -> None:
        with self._lock:
            self.rows.append(row)

    def run(self, steps) -> None:
        try:
            for step in steps:
                # Every step that arrives is recorded, then the run may stop:
                # an outcome arrives after its file was written.
                if isinstance(step, core.Searching):
                    self.current = f"{step.prefix}: {step.activity}…"
                elif isinstance(step, core.Pause):
                    if step.limited:
                        self.current = f"{step.prefix}: " + tr(
                            "{providers} is limiting requests; waiting {seconds} s",
                            providers=", ".join(step.limited), seconds=f"{step.seconds:g}")
                        self._add({"kind": "pause", "prefix": step.prefix, "message": self.current})
                    if self.stop.wait(step.seconds):
                        break
                elif isinstance(step, core.Notice):
                    self._add({"kind": "notice", "prefix": step.prefix, "message": step.message})
                elif isinstance(step, core.Outcome):
                    self.tally.add(step)
                    self.outcomes.append(step)
                    self._add({"kind": "outcome", "prefix": step.prefix, "result": step.result,
                               "message": step.message, "notable": step.notable, "warnings": step.warnings,
                               "index": self._indices.get(step.path)})
                    self.current = ""
                if self.stop.is_set():
                    break
        except Exception as exc:  # reported on the page, not lost in a thread
            log.exception("bulk run failed")
            self.error = tr("The run stopped on an error: {error}", error=exc)
        finally:
            steps.close()
            self.current = ""
            self.running = False

    def view(self, since: int = 0) -> dict:
        with self._lock:
            rows = self.rows[since:]
            count = len(self.rows)
        tally = self.tally
        return {
            "action": self.action, "label": tr(self.label), "dryRun": self.dry_run,
            "running": self.running, "stopping": self.stop.is_set() and self.running,
            "stopped": self.stop.is_set() and not self.running, "error": self.error,
            "current": self.current, "total": self.total, "rows": rows, "count": count,
            "tally": {"done": tally.done, "skipped": tally.skipped, "failed": tally.failed,
                      "backedUp": tally.backed_up},
            "processed": tally.done + tally.skipped + tally.failed,
            "backupRoot": str(self.backup_root) if self.backup_root and tally.backed_up else "",
        }


# The settings page's groups, in order; keys not listed land in "More".
SETTING_GROUPS = [
    (mark("Language"), [("settings", "language")]),
    (mark("Lyrics sources"), [
        ("api", "enable_lrclib"), ("api", "enable_netease"), ("api", "enable_qqmusic"),
        ("api", "enable_megalobiz"), ("api", "megalobiz_api_key"), ("api", "enable_syncedlyrics"),
        ("api", "syncedlyrics_as_fallback"), ("api", "syncedlyrics_providers"), ("api", "enable_musicbrainz"),
    ]),
    (mark("Lyrics and files"), [
        ("settings", "prefer_synced"), ("settings", "prefer_latin"), ("settings", "write_sidecar_lrc"),
        ("settings", "auto_romanize"), ("settings", "romanization_layout"), ("settings", "prefer_album_artist"),
        ("settings", "search_all_aliases"), ("settings", "sort_by_tags"), ("settings", "supported_extensions"),
        ("settings", "max_file_count"), ("settings", "max_search_depth"), ("settings", "id3_v2_version"),
        ("settings", "uslt_language"),
    ]),
    (mark("Searching"), [
        ("api", "timeout_seconds"), ("api", "duration_tolerance_seconds"), ("api", "batch_delay_seconds"),
        ("api", "netease_search_limit"), ("api", "max_workers"), ("api", "retry_total"), ("api", "retry_backoff"),
        ("api", "syncedlyrics_timeout_seconds"), ("settings", "search_cache_entries"),
        ("settings", "non_latin_ratio_threshold"),
    ]),
    (mark("Cleaning titles and artists"), [("cleaning", key) for key in config.DEFAULT_CONFIG["cleaning"]]),
    (mark("Terminal output"), [("settings", "color")]),
    (mark("Updates"), [("settings", "check_for_updates")]),
]
# Derived from the version; a saved copy would freeze it.
_HIDDEN_SETTINGS = {("api", "user_agent")}
# What a choice means, for settings whose values are words for the config file.
_CHOICE_LABELS = {
    ("settings", "romanization_layout"): mark({
        "replace": "Replace the original", "below": "Keep the original, romanized line below"}),
    ("settings", "color"): mark({"auto": "Automatic", "always": "Always", "never": "Never"}),
}


def _choice_label(section: str, key: str, value) -> str:
    if (section, key) == ("settings", "language"):
        # Each in its own language, so it is found by whoever looks for it.
        return tr("System language") if value == i18n.SYSTEM else i18n.languages()[value]
    return tr(_CHOICE_LABELS.get((section, key), {}).get(value, "")) or str(value)


def _setting_json(section: str, key: str) -> dict:
    default = config.DEFAULT_CONFIG[section][key]
    kind = ("bool" if isinstance(default, bool) else "int" if isinstance(default, int)
            else "float" if isinstance(default, float) else "list" if isinstance(default, list) else "str")
    choices = config._CHOICES.get((section, key))
    if (section, key) == ("settings", "color"):
        choices = ("auto", "always", "never")
    help_text = config.SETTING_HELP.get(section, {}).get(key, "")
    return {"section": section, "key": key, "kind": kind, "value": config.get(section, key),
            "default": default, "choices": list(choices) if choices else None,
            "choiceLabels": [_choice_label(section, key, c) for c in choices] if choices else None,
            "minimum": config._MINIMUMS.get((section, key)),
            "name": tr(config.SETTING_NAMES.get(section, {}).get(key, key)), "help": tr(help_text)}


# --- the state a page works on -----------------------------------------------
class WebSession:
    """One folder, its tracks and the caches, shared by the page's requests.

    Requests arrive on several threads. The lock covers the caches and the
    writes; provider searches run outside it, so a slow search does not hold
    up the rest of the page.
    """

    def __init__(self, base_dir: Path | None, files: list[Path], cache: MetadataCache,
                 problem: str = "") -> None:
        self.lock = threading.RLock()
        self.cache = cache
        self.searches = providers.SearchCache(int(config.get("settings", "search_cache_entries", 64)))
        self.base_dir = base_dir
        self.files = files
        # Why the folder lyrembed was started with could not be opened; the
        # page shows it above the folder picker.
        self.problem = problem
        # FLAC copies of ALAC tracks, made for listening only: (path, mtime) -> copy.
        self._converted: dict[tuple[Path, float], Path] = {}
        self._converting: dict[tuple[Path, float], threading.Lock] = {}
        self._copy_numbers = itertools.count()
        self._temp: Path | None = None
        self.job: Job | None = None
        # Set when another program's page opened lyrembed (--return-url): its
        # Done button ends lyrembed and sends the tab back there.
        self.return_url = ""
        self.return_name = ""
        # Importing a CD: this page's own address (cdport leads back to it),
        # the cdport found (checked once), the run, the album it brought.
        self.page_url = ""
        self._cdport: tuple[bool, str | None] = (False, None)
        self.importing: Import | None = None
        self.imported = ""
        # Embedded cover per (path, mtime) and cover file per (path, mtime_ns):
        # its id (a digest, so equal covers are recognised) and type; None
        # when there is none. Apart, as a cover file changes without its tracks.
        self._covers: dict[tuple[Path, float], dict | None] = {}
        self._file_covers: dict[tuple[Path, int], dict | None] = {}
        # A newer lyrembed; once it is installed, the page may ask for a
        # restart, and serve() then says where the new process should listen.
        self.updates = Updates()
        self.restart_requested = False
        self.restart_to: tuple[int, str] | None = None
        # Server mode: the folder the page may not leave, and no desktop
        # actions (none of them would reach the person at the browser).
        self.mode: servermode.ServerMode | None = None
        # Server mode: the pages this one is among (Pages), its address
        # (/p/<id>/) and when it last heard from its browser.
        self.hub: Pages | None = None
        self.page_id = ""
        self.last_contact = time.monotonic()

    def close(self) -> None:
        """Let a bulk run finish its track, then remove the listening copies."""
        job = self.job
        if job is not None and job.running:
            job.stop.set()
            if job.thread is not None:
                job.thread.join(timeout=120)
        if self._temp is not None:
            shutil.rmtree(self._temp, ignore_errors=True)
            self._temp = None

    # tracks
    def _meta(self, index: int) -> TrackMeta:
        if not 0 <= index < len(self.files):
            raise ApiError(404, tr("There is no such track in this folder (anymore)."))
        return self.cache.get(self.files[index])

    @staticmethod
    def _embedded_cover(path: Path) -> bytes | None:
        try:
            data = tagging.embedded_cover(path)
        except TaggingError:
            return None
        return data if data and tagging.image_type(data) else None

    @staticmethod
    def _file_cover(found: Path) -> bytes | None:
        try:
            if found.stat().st_size <= MAX_COVER_FILE:
                data = found.read_bytes()
                if tagging.image_type(data):
                    return data
        except OSError:
            pass
        return None

    def _cover_data(self, path: Path) -> bytes | None:
        """The cover's bytes: embedded in the file, else an image file next to it."""
        data = self._embedded_cover(path)
        if data is None and (found := tagging.cover_file(path.parent)) is not None:
            data = self._file_cover(found)
        return data

    @staticmethod
    def _cover_entry(data: bytes | None) -> dict | None:
        if data is None:
            return None
        return {"id": hashlib.sha1(data).hexdigest()[:16], "type": tagging.image_type(data)}

    def _cover(self, path: Path) -> dict | None:
        try:
            key = (path, path.stat().st_mtime)
        except OSError:
            return None
        if key not in self._covers:
            self._covers[key] = self._cover_entry(self._embedded_cover(path))
        if self._covers[key] is not None:
            return self._covers[key]
        found = tagging.cover_file(path.parent)
        if found is None:
            return None
        try:
            file_key = (found, found.stat().st_mtime_ns)
        except OSError:
            return None
        if file_key not in self._file_covers:
            self._file_covers[file_key] = self._cover_entry(self._file_cover(found))
        return self._file_covers[file_key]

    def cover(self, index: int) -> tuple[bytes, str]:
        with self.lock:
            path = self._meta(index).path
        data = self._cover_data(path)
        if data is None:
            raise ApiError(404, tr("This track has no cover."))
        return data, tagging.image_type(data)

    def _summary(self, index: int, meta: TrackMeta) -> dict:
        path = meta.path
        group = ""
        if self.base_dir is not None:
            try:
                relative = path.parent.relative_to(self.base_dir)
                group = "" if str(relative) == "." else relative.as_posix()
            except ValueError:
                group = path.parent.name
        status = _status(meta)
        return {
            "index": index,
            "file": path.name,
            "group": group,
            "title": meta.title,
            "artist": meta.artist,
            "album": meta.album,
            "label": meta.label,
            "duration": meta.duration,
            "format": path.suffix.lstrip(".").upper(),
            "status": status,
            "script": text.script_label(meta.lyrics) if meta.lyrics else "",
            # Only what costs nothing to find out; the track view adds MusicBrainz.
            "instrumental": bool(text.instrumental_marker(meta.title) or meta.language.lower() == "zxx"),
            "error": meta.error,
            "hasSidecar": tagging.stale_sidecar(path) is not None,
            "hasIsrc": bool(meta.isrc),
            "cover": (self._cover(path) or {}).get("id", ""),
        }

    def library(self) -> dict:
        with self.lock:
            # First, so the answer already shows an album cdport just brought.
            imported = self._take_imported()
            tracks = [self._summary(i, self.cache.get(p)) for i, p in enumerate(self.files)]
            covers = {t["cover"] for t in tracks}
            # One cover for every track is the album's: shown with the folder.
            shared = covers.pop() if len(covers) == 1 else ""
            return {
                "folder": str(self.base_dir) if self.base_dir else "",
                "name": self.base_dir.name if self.base_dir else "",
                "problem": self.problem,
                "tracks": tracks,
                "cover": shared,
                # The quick romanization's starting point: off unless the
                # setting batch mode follows is on.
                "cdport": self.mode is None and bool(self.cdport()) and not self.return_url,
                "picard": self.mode is None and find_picard() is not None,
                # Server mode: no Quit, and Log Out with the program's own login.
                "server": {"logout": self.mode.login == "password"} if self.mode else None,
                "version": config.__version__,
                "importing": bool(self.importing and self.importing.running),
                "imported": imported,
                "returnUrl": self.return_url,
                "returnName": self.return_name,
                "autoRomanize": bool(config.get("settings", "auto_romanize", False)),
                "romanizeBelow": str(config.get("settings", "romanization_layout", "replace")).lower() == "below",
            }

    def open_folder(self, raw: str) -> dict:
        self._enter_folder(raw)
        return self.library()

    def _inside(self, path: Path) -> Path:
        """*path* resolved; in server mode only inside the root (OutsideRoot
        becomes the page's 403)."""
        if self.mode is None:
            return path.resolve()
        try:
            return self.mode.inside(path)
        except servermode.OutsideRoot as exc:
            raise ApiError(403, tr("'{folder}' is outside {root}, the only folder this server shows.",
                                   folder=path, root=self.mode.root)) from exc

    def _enter_folder(self, raw: str) -> None:
        path = Path(raw.strip().strip("'\"")).expanduser()
        if not raw.strip():
            raise ApiError(400, tr("Enter a folder."))
        resolved = self._inside(path)
        files, problem = core.check_music_directory(resolved)
        if problem is not None:
            raise ApiError(400, problem.message)
        if self.mode is not None:
            # A track that is a symlink out of the root is not the server's to show.
            files = [f for f in files if self.mode.is_inside(f)]
        with self.lock:
            # The run's rows point at tracks by their number in this folder.
            if self.job is not None and self.job.running:
                raise ApiError(409, tr("A bulk run is still going; stop it or wait for it to finish "
                                       "before opening another folder."))
            self.base_dir, self.files, self.problem = resolved, core.sort_files(files, self.cache), ""

    def folders(self, raw: str) -> dict:
        """Subfolders of *raw* for the folder picker: the browser can't hand out
        paths, so the server lists them."""
        if raw:
            path = Path(raw).expanduser()
        elif self.base_dir is not None:
            path = self.base_dir.parent
        else:
            path = self.mode.root if self.mode else core.music_folder()
        if self.mode is not None and not raw and not self.mode.is_inside(path):
            path = self.mode.root
        try:
            path = self._inside(path)
            entries = sorted(path.iterdir(), key=lambda p: p.name.lower())
        except OSError as exc:
            raise ApiError(400, tr("Cannot open '{folder}': {error}", folder=path, error=exc.strerror or exc)) from exc
        extensions = core.scan_extensions()
        dirs, music = [], 0
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if entry.is_dir():
                    # Full paths, so the page never joins them (Windows uses "\").
                    dirs.append({"name": entry.name, "path": str(entry)})
                elif entry.suffix.lower() in extensions:
                    music += 1
            except OSError:
                continue
        top = path.parent == path or (self.mode is not None and path == self.mode.root)
        return {
            "path": str(path),
            "parent": "" if top else str(path.parent),
            "dirs": dirs[:MAX_FOLDER_ENTRIES],
            "truncated": len(dirs) > MAX_FOLDER_ENTRIES,
            "musicFiles": music,
            # In server mode Home is the root: the server's home folder means nothing to the browser.
            "home": str(self.mode.root if self.mode else Path.home()),
        }

    def track(self, index: int) -> dict:
        with self.lock:
            meta = self._meta(index)
            data = self._summary(index, meta)
        hint, problem = core.instrumental_hint(meta)
        stale = tagging.stale_sidecar(meta.path)
        data.update({
            "lyrics": meta.lyrics,
            "albumArtist": meta.album_artist,
            "searchArtist": meta.search_artist,
            "instrumentalHint": hint or "",
            "notice": problem or "",
            "staleSidecar": stale.name if stale is not None else "",
            "writesSidecar": bool(config.get("settings", "write_sidecar_lrc", False)),
            "playback": self._playback(meta.path) if not meta.error else {"mode": "none", "note": ""},
        })
        return data

    # listening
    @staticmethod
    def _playback(path: Path) -> dict:
        if not _is_alac(path):
            return {"mode": "direct", "note": ""}
        if shutil.which("ffmpeg") is None:
            return {"mode": "none", "note": tr(
                "Apple Lossless (ALAC) doesn't play in browsers, and ffmpeg, which lyrembed needs to make a "
                "copy for listening, isn't installed.")}
        return {"mode": "converted", "note": tr(
            "Apple Lossless (ALAC) doesn't play in browsers: you hear a temporary FLAC copy. "
            "The file itself isn't changed.")}

    def audio(self, index: int) -> tuple[Path, str]:
        """The file to play for track *index* and its type: the track itself,
        or for ALAC a FLAC copy, made once per version of the file."""
        with self.lock:
            path = self._meta(index).path
        if not path.is_file():
            raise ApiError(404, tr("'{file}' is no longer there; it was moved or deleted.", file=path.name))
        if not _is_alac(path):
            return path, _AUDIO_TYPES.get(path.suffix.lower(), "application/octet-stream")
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise ApiError(415, self._playback(path)["note"])
        key = (path, path.stat().st_mtime)
        with self.lock:
            copy = self._converted.get(key)
            if copy is not None and copy.is_file():
                return copy, "audio/flac"
            converting = self._converting.setdefault(key, threading.Lock())
        # Outside self.lock, or the whole page waits for ffmpeg; a second
        # request for this track waits here and takes the copy.
        with converting:
            with self.lock:
                copy = self._converted.get(key)
                if copy is not None and copy.is_file():
                    return copy, "audio/flac"
                if self._temp is None:
                    self._temp = Path(tempfile.mkdtemp(prefix="lyrembed-listen-"))
                copy = self._temp / f"{next(self._copy_numbers)}.flac"
            try:
                subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(path),
                                "-map", "0:a:0", "-c:a", "flac", str(copy)],
                               check=True, capture_output=True, timeout=300)
            except (OSError, subprocess.SubprocessError) as exc:
                detail = getattr(exc, "stderr", b"") or b""
                raise ApiError(500, tr("Could not convert '{file}' for listening: {error}", file=path.name,
                                       error=detail.decode(errors="replace").strip() or exc)) from exc
            with self.lock:
                self._converted[key] = copy
        return copy, "audio/flac"

    @staticmethod
    def romanizers(lyrics: str) -> dict:
        """The choices of the terminal's romanization prompt, for the editor."""
        options = []
        for key, (label, available, package) in text.ROMANIZERS.items():
            options.append({"key": key, "label": tr(label), "available": bool(available()),
                            "package": "" if key == "mixed" else package})
        return {
            "detected": text.detect_script(lyrics) if lyrics.strip() else "",
            # Mixed mode's reading of Han characters, preselected.
            "han": "yue" if text.HAS_JYUTPING and text.is_cantonese(lyrics) else "zh",
            "options": options,
            "below": str(config.get("settings", "romanization_layout", "replace")).lower() == "below",
        }

    @staticmethod
    def auto_romanize(lyrics: str) -> dict:
        """The quick romanization when saving a search result: what batch mode
        does with settings.auto_romanize (detected script, configured layout).
        *blocked* says why it cannot be done; lyrics with nothing to romanize
        come back unchanged, without lyrics."""
        result, reason = core.auto_romanize(lyrics)
        key = text.detect_script(lyrics) if lyrics.strip() else ""
        label = tr(text.ROMANIZERS[key][0]) if key in text.ROMANIZERS else ""
        return {
            "lyrics": result,
            "reason": reason,
            "blocked": reason if getattr(reason, "missing", False) else "",
            "language": label,
            "below": str(config.get("settings", "romanization_layout", "replace")).lower() == "below",
        }

    @staticmethod
    def romanize(lyrics: str, key: str, han_default: str, keep_original: bool) -> dict:
        if key not in text.ROMANIZERS:
            raise ApiError(400, tr("Unknown romanization: {key}", key=key))
        _, available, package = text.ROMANIZERS[key]
        missing = text.missing_packages(lyrics) if key == "mixed" else [] if available() else [package]
        if missing:
            raise ApiError(400, trn("Romanizing these lyrics needs {packages}, which is not installed.",
                                    "Romanizing these lyrics needs {packages}, which are not installed.",
                                    len(missing), packages=", ".join(missing)))
        if han_default not in text.HAN_HINTS:
            han_default = "zh"
        return {"lyrics": text.romanize_lyrics(lyrics, key, han_default=han_default, keep_original=keep_original)}

    # searching
    def search(self, index: int, title: str | None = None, artist: str | None = None,
               refresh: bool = False, aliases: bool = False) -> dict:
        """Search like the terminal's track menu: cached per query, *refresh*
        asks the providers again, *aliases* also searches the artist's other
        names. A query typed by the user drops the album, as 'm' does."""
        with self.lock:
            meta = self._meta(index)
        if not meta.is_taggable and not (title or "").strip():
            raise ApiError(400, tr("This track has no title or artist to search for; enter them above."))
        custom = title is not None or artist is not None
        query_title = (title if title is not None else meta.title).strip()
        query_artist = (artist if artist is not None else meta.search_artist).strip()
        album = "" if custom else meta.album
        if not query_title:
            raise ApiError(400, tr("Enter a title to search for."))
        key = providers.SearchCache.key(query_title, query_artist, album, meta.duration)
        with self.lock:
            if refresh:
                self.searches.discard(key)
            entry = self.searches.get(key)
        cached = entry is not None and not (aliases and not entry.report.aliases_searched)
        if not cached:
            report = providers.collect_candidates(query_title, query_artist, album, meta.duration, aliases=aliases)
            entry = CachedSearch(report, core.default_highlight(report, meta.duration))
            with self.lock:
                self.searches.set(key, entry)
        result = report_json(entry, query_artist, cached)
        result["query"] = {"title": query_title, "artist": query_artist, "album": album}
        return result

    # writing
    def save(self, index: int, lyrics: str) -> dict:
        if not lyrics.strip():
            raise ApiError(400, tr("The lyrics are empty - nothing to save."))
        with self.lock:
            meta = self._meta(index)
            try:
                warnings = core.write_lyrics(meta.path, lyrics)
            except TaggingError as exc:
                raise ApiError(500, str(exc)) from exc
            self.cache.invalidate(meta.path)
        return {"warnings": warnings, "track": self.track(index)}

    def delete(self, index: int, sidecar: bool) -> dict:
        """Delete the embedded lyrics; *sidecar* also deletes a stale .lrc file
        (one kept in sync by settings.write_sidecar_lrc always goes)."""
        with self.lock:
            meta = self._meta(index)
            delete_sidecar = bool(config.get("settings", "write_sidecar_lrc", False)) or (
                sidecar and tagging.stale_sidecar(meta.path) is not None)
            try:
                core.delete_lyrics(meta, self.cache, delete_sidecar)
            except TaggingError as exc:
                raise ApiError(500, str(exc)) from exc
        return {"track": self.track(index)}

    def extract(self, index: int) -> dict:
        """Write a track's embedded lyrics to its .lrc file. This is the bulk
        action for one track, so a differing file is backed up the same way."""
        with self.lock:
            meta = self._meta(index)
            if not meta.lyrics:
                raise ApiError(400, tr("This track has no embedded lyrics to extract."))
            steps = core.bulk("sidecars", [meta.path], self.base_dir, self.cache, core.backup_directory())
            step = next(s for s in steps if isinstance(s, core.Outcome))
            if step.result == "failed":
                raise ApiError(500, step.message)
        name = tagging.sidecar_path(meta.path).name
        if step.result == "skipped":
            message = tr("{file} is already up to date.", file=name)
        elif step.backed_up:
            message = tr("Wrote {file}; the previous one was backed up.", file=name)
        else:
            message = tr("Wrote {file}.", file=name)
        return {"message": message, "track": self.track(index)}

    # importing a CD
    def cdport(self) -> str | None:
        checked, found = self._cdport
        if not checked:
            found = find_cdport()
            self._cdport = (True, found)
        return found

    def start_import(self) -> dict:
        """Start cdport on its own page, which leads back here; returns its
        address. A run still going is joined instead of starting another."""
        with self.lock:
            if self.importing is not None and self.importing.running and self.importing.url:
                return {"url": self.importing.url}
            found = self.cdport()
            if found is None:
                raise ApiError(404, tr("cdport is not installed."))
            if not self.page_url:
                raise ApiError(409, tr("This page's address is not known."))
            run = Import([found, "--web", "--no-browser", "--return-url", self.page_url, "--return-name", "lyrembed"])
            self.importing = run
        url = run.wait_for_page(20.0)
        if not url:
            last = "; ".join(run.lines[-3:]) or tr("no output")
            raise ApiError(500, tr("cdport did not open its page: {output}", output=last))
        return {"url": url}

    def import_away(self) -> bool:
        """The tab is on cdport's page, or only just came back."""
        run = self.importing
        if run is None:
            return False
        return run.running or (run.ended_at is not None and time.monotonic() - run.ended_at < IMPORT_GRACE)

    def _take_imported(self) -> str:
        """Once cdport is done: open the album it brought, and say so once."""
        run = self.importing
        busy = self.job is not None and self.job.running
        if run is not None and not run.running and run.album is not None and not busy:
            album, run.album = run.album, None
            if album.is_dir():
                try:
                    self._enter_folder(str(album))
                    self.imported = album.name
                except ApiError as exc:
                    log.warning("cannot open the imported album: %s", exc.message)
        imported, self.imported = self.imported, ""
        return imported

    # bulk runs
    def start_job(self, action: str, indices: list, overwrite: bool = False, dry_run: bool = False,
                  romanize: bool | None = None, delete_sidecars: bool = False) -> dict:
        if action not in JOB_LABELS:
            raise ApiError(400, tr("Unknown bulk action: {action}", action=action))
        if self.hub is not None:
            # Server mode: checked and started under the pages' lock, so two
            # pages can't start on one folder at the same moment.
            with self.hub.lock:
                if self.base_dir is not None and (busy := self.hub.busy(self.base_dir, self)):
                    raise ApiError(409, busy)
                return self._start_job(action, indices, overwrite, dry_run, romanize, delete_sidecars)
        return self._start_job(action, indices, overwrite, dry_run, romanize, delete_sidecars)

    def _start_job(self, action: str, indices: list, overwrite: bool, dry_run: bool,
                   romanize: bool | None, delete_sidecars: bool) -> dict:
        with self.lock:
            if self.job is not None and self.job.running:
                raise ApiError(409, tr("A bulk run is still going; stop it or wait for it to finish."))
            try:
                chosen = sorted({int(i) for i in indices})
            except (TypeError, ValueError) as exc:
                raise ApiError(400, tr("Tracks must be given by number.")) from exc
            if not chosen:
                raise ApiError(400, tr("Choose at least one track."))
            for i in chosen:
                self._meta(i)
            files = [self.files[i] for i in chosen]
            positions = {self.files[i]: i for i in chosen}
            if action == "fetch":
                backup_root = core.backup_directory() if overwrite and not dry_run else None
                steps = core.batch(files, self.base_dir, self.cache, overwrite, dry_run, backup_root, romanize)
            elif action == "isrc":
                # Adds tags, never replaces one: nothing to back up.
                backup_root = None
                steps = core.isrcs(files, self.cache, dry_run)
            else:
                backup_root = core.backup_directory()
                sidecars = bool(config.get("settings", "write_sidecar_lrc", False)) or delete_sidecars
                steps = core.bulk(action, files, self.base_dir, self.cache, backup_root, delete_sidecars=sidecars)
            job = Job(action, len(files), positions, backup_root, dry_run and action in DRY_RUN_JOBS)
            job.folder = self.base_dir
            job.thread = threading.Thread(target=i18n.bound(job.run), args=(steps,), name="lyrembed-bulk", daemon=True)
            self.job = job
            job.thread.start()
            return job.view()

    def job_view(self, since: int) -> dict | None:
        if self.job is None:
            return None
        view = self.job.view(since)
        if self.job.action == "isrc" and not self.job.running:
            check, without = core.isrc_review(list(self.job.outcomes), self.cache)
            view["review"] = {"check": [self._review_album(a) for a in check],
                              "without": [self._review_album(a) for a in without]}
        return view

    def _review_album(self, album: core.ReviewAlbum) -> dict:
        folder = album.folder
        if self.base_dir is not None:
            try:
                folder = album.folder.relative_to(self.base_dir)
            except ValueError:
                pass
        return {
            "folder": "" if str(folder) == "." else folder.as_posix(),
            "album": album.album, "artist": album.artist, "reason": album.reason,
            "tracks": [{"index": self.job._indices.get(meta.path), "label": meta.label,
                        "reason": outcome.reason} for meta, outcome in album.items],
        }

    def open_in_picard(self, indices: list) -> dict:
        """Hand these tracks to MusicBrainz Picard, to tag by hand what an
        ISRC run could not place. By track number, so the page can't name
        other files."""
        command = find_picard()
        if command is None:
            raise ApiError(404, tr(
                "MusicBrainz Picard isn't installed (neither the picard program nor its Flatpak)."))
        with self.lock:
            try:
                chosen = sorted({int(i) for i in indices})
            except (TypeError, ValueError) as exc:
                raise ApiError(400, tr("Tracks must be given by number.")) from exc
            if not chosen:
                raise ApiError(400, tr("Choose at least one track."))
            files = [str(self._meta(i).path) for i in chosen]
        try:
            subprocess.Popen([*command, *files], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as exc:
            raise ApiError(500, tr("MusicBrainz Picard could not be started: {error}", error=exc)) from exc
        return {"ok": True, "count": len(files)}

    def stop_job(self) -> dict | None:
        if self.job is not None and self.job.running:
            self.job.stop.set()
        return self.job_view(0)

    # a newer lyrembed
    def request_restart(self) -> dict:
        """Start the newly installed lyrembed in this one's place. Not while a
        bulk run goes on: closing would stop it after its current track."""
        if self.updates.view()["state"] != "installed":
            raise ApiError(409, tr("No new lyrembed is installed yet."))
        if self.job is not None and self.job.running:
            raise ApiError(409, tr("A bulk run is still going; restart lyrembed when it is done."))
        self.restart_requested = True
        return {"ok": True}

    # settings
    @staticmethod
    def settings() -> dict:
        listed = {item for _, items in SETTING_GROUPS for item in items}
        groups = [{"name": tr(name), "settings": [_setting_json(s, k) for s, k in items]} for name, items in SETTING_GROUPS]
        more = [(s, k) for s in ("settings", "api", "cleaning") for k in config.DEFAULT_CONFIG[s]
                if (s, k) not in listed and (s, k) not in _HIDDEN_SETTINGS]
        if more:
            groups.append({"name": tr("More"), "settings": [_setting_json(s, k) for s, k in more]})
        return {"path": str(config.user_config_path()), "groups": groups}

    def save_settings(self, changes: list) -> dict:
        grouped: dict[str, dict] = {}
        for change in changes:
            if not isinstance(change, dict):
                raise ApiError(400, tr("Each change needs a section, a key and a value."))
            section, key = str(change.get("section", "")), str(change.get("key", ""))
            if (section, key) in _HIDDEN_SETTINGS:
                raise ApiError(400, tr("'{setting}' is not changed here.", setting=f"{section}.{key}"))
            grouped.setdefault(section, {})[key] = change.get("value")
        try:
            path = config.save_settings(grouped)
        except config.ConfigError as exc:
            raise ApiError(400, str(exc)) from exc
        self._settings_changed(rebuild_session="api" in grouped)
        if "language" in grouped.get("settings", {}):
            i18n.set_default(i18n.choose(grouped["settings"]["language"], i18n.environment()))
        return {"path": str(path), **WebSession.settings()}

    def _settings_changed(self, rebuild_session: bool = False) -> None:
        """Cached searches were ranked and matched with the old settings and
        aliases; the HTTP session keeps the retries it was built with."""
        with self.lock:
            self.searches.clear()
        if rebuild_session:
            providers.close_session()

    @staticmethod
    def aliases() -> dict:
        user = config.CONFIG.get("aliases") or []
        return {
            "builtin": [list(group) for group in config.builtin_aliases()],
            "user": [list(group) for group in user if isinstance(group, list)],
            "path": str(config.user_config_path()),
        }

    def save_aliases(self, groups: list) -> dict:
        cleaned = []
        for group in groups if isinstance(groups, list) else []:
            names = [str(n).strip() for n in group if str(n).strip()] if isinstance(group, list) else []
            if len(names) == 1:
                raise ApiError(400, tr("'{name}' needs at least one other name to be an alias group.",
                                       name=names[0]))
            if names:
                cleaned.append(names)
        try:
            config.save_settings({}, aliases=cleaned)
        except config.ConfigError as exc:
            raise ApiError(400, str(exc)) from exc
        self._settings_changed()
        return WebSession.aliases()

    @staticmethod
    def inspect(lyrics: str) -> dict:
        """What the editor shows while typing: synced or plain, and the script."""
        return {"synced": text.has_timestamps(lyrics), "script": text.script_label(lyrics) if lyrics.strip() else ""}


# --- a newer lyrembed --------------------------------------------------------
def wants_update_check(session) -> bool:
    """Whether the page looks for a newer lyrembed: at every start (in a thread,
    so the start doesn't wait), unless switched off or opened by cdport. Never
    in server mode: an image is updated by building a new one."""
    return (bool(config.get("settings", "check_for_updates", True)) and not session.return_url
            and getattr(session, "mode", None) is None)


class Updates:
    """The check for a newer lyrembed and the update, for the page (as picktag
    does it). git and pipx take seconds to minutes, so both run in a thread
    and the page asks for the state (/api/update) meanwhile.

    States: idle, checking, current, failed (the check), available,
    installing, installed, install-failed. quiet marks the check at the
    start: the page then mentions only a newer version.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self._view: dict = {"state": "idle", "current": config.__version__}
        self._how: selfupdate.Install | None = None

    def view(self) -> dict:
        with self.lock:
            return dict(self._view)

    def _set(self, **view) -> None:
        with self.lock:
            self._view = {"current": config.__version__, **view}

    def check(self, quiet: bool = False) -> dict:
        with self.lock:
            if self._view["state"] in ("checking", "installing", "installed"):
                return dict(self._view)
            self._view = {"state": "checking", "current": config.__version__, "quiet": quiet}
        threading.Thread(target=i18n.bound(self._check), args=(quiet,), name="lyrembed-update-check", daemon=True).start()
        return self.view()

    def _check(self, quiet: bool) -> None:
        try:
            found = selfupdate.latest()
        except selfupdate.UpdateError as exc:
            self._set(state="failed", quiet=quiet, message=str(exc))
            return
        if not selfupdate.newer(found):
            self._set(state="current", quiet=quiet)
            return
        how = selfupdate.how_installed(found)
        self._how = how
        self._set(state="available", quiet=quiet, version=found, command=how.command,
                  canInstall=how.argv is not None, notes=f"{selfupdate.RELEASES}/tag/{found}")

    def install(self) -> dict:
        with self.lock:
            view, how = self._view, self._how
            if view["state"] not in ("available", "install-failed") or how is None or not how.argv:
                raise ApiError(409, tr("There is no update lyrembed can install."))
            # A second try forgets the first one's failure.
            view = {k: v for k, v in view.items() if k not in ("message", "code", "log")}
            self._view = {**view, "state": "installing"}
        log_file = selfupdate.state_dir() / "update.log"

        def run() -> None:
            code, tail = selfupdate.install(how.argv, log_file)
            if code == 0:
                self._set(**{**view, "state": "installed"})
            else:
                self._set(**{**view, "state": "install-failed", "message": tail or tr("pipx ended with code {code}", code=code),
                             "code": code, "log": str(log_file)})
        threading.Thread(target=i18n.bound(run), name="lyrembed-update", daemon=True).start()
        return self.view()


# --- server mode: a page per address, runs, the network API -------------------
# A page that heard nothing from its browser for this long goes (its folder,
# caches and listening copies), unless a bulk run goes on there.
PAGE_IDLE = 12 * 3600.0
MAX_PAGES = 50
# A finished run stays readable this long, so its caller can ask how it ended.
RUN_KEEP = 24 * 3600.0
MAX_RUNS = 100
API_VERSION = 1
# As D-Bus Romanize; the romanizers' caches are not built for several threads.
MAX_ROMANIZE = 200_000
_ROMANIZE_LOCK = threading.Lock()


def _overlap(a: Path, b: Path) -> bool:
    return a == b or a in b.parents or b in a.parents


def _relative(path: Path | None, root: Path) -> str:
    """A folder as the API names it: relative to the root, "" for the root."""
    if path is None:
        return ""
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError:
        return str(path)
    return "" if relative == "." else relative


class ApiRun:
    """--auto on a folder, started by a program over the network API: a Job
    without a page, kept a while after it ends so its caller learns how."""

    def __init__(self, run_id: str, kind: str, folder: Path, job: Job, program: str) -> None:
        self.id, self.kind, self.folder, self.job, self.program = run_id, kind, folder, job, program
        self.ended_at: float | None = None

    @property
    def exit_code(self) -> int | None:
        """lyrembed's exit codes, as the run would have ended in a terminal."""
        if self.job.running:
            return None
        if self.job.stop.is_set():
            return 130
        return 1 if self.job.error or self.job.tally.failed else 0

    def view(self, root: Path, since: int | None = None) -> dict:
        job = self.job.view(since or 0)
        view = {"run": self.id, "kind": self.kind, "folder": _relative(self.folder, root), "program": self.program,
                "running": job["running"], "exitCode": self.exit_code, "dryRun": job["dryRun"],
                "total": job["total"], "processed": job["processed"], "tally": job["tally"],
                "current": job["current"], "error": job["error"]}
        if since is not None:
            view.update(rows=job["rows"], count=job["count"])
        return view


class Pages:
    """Server mode's pages and runs. Each page is a WebSession of its own at
    /p/<id>/, so two devices don't share one folder; a page comes from "/"
    or from the API and goes after PAGE_IDLE without contact. No two bulk
    runs (a page's or the API's) work on overlapping folders."""

    def __init__(self, mode: servermode.ServerMode) -> None:
        self.mode = mode
        self.lock = threading.RLock()
        self.pages: dict[str, WebSession] = {}
        self.runs: dict[str, ApiRun] = {}
        # The folder new pages open on (the command line's path), else the picker.
        self.start: Path | None = None

    @staticmethod
    def _new_id(taken: dict) -> str:
        while (new := secrets.token_urlsafe(9)) in taken:
            pass
        return new

    def new_page(self, folder: Path | None = None, return_url: str = "", return_name: str = "",
                 strict: bool = False) -> WebSession:
        """A new page; *strict*: an unusable folder is the caller's error
        (the API's), not a note above the picker."""
        session = WebSession(None, [], tagging.MetadataCache())
        session.mode, session.hub = self.mode, self
        session.return_url, session.return_name = return_url, return_name
        folder = folder if folder is not None else self.start
        if folder is not None:
            try:
                session._enter_folder(str(folder))
            except ApiError as exc:
                if strict:
                    raise
                session.problem = exc.message
        with self.lock:
            session.page_id = self._new_id(self.pages)
            self.pages[session.page_id] = session
            self._trim()
        return session

    def page(self, page_id: str) -> WebSession | None:
        with self.lock:
            session = self.pages.get(page_id)
        if session is not None:
            session.last_contact = time.monotonic()
        return session

    def page_on(self, folder: Path) -> WebSession | None:
        """A page already open on *folder* (the API shows it again)."""
        with self.lock:
            return next((s for s in self.pages.values() if s.base_dir == folder), None)

    def end_page(self, session: WebSession) -> None:
        """Done on a page another program opened: it goes, after its run's track."""
        with self.lock:
            self.pages.pop(session.page_id, None)
        session.close()

    def busy(self, folder: Path, owner: WebSession | None) -> str:
        """Why no run may start on *folder* now, or ""."""
        with self.lock:
            for session in self.pages.values():
                job = session.job
                if session is not owner and job is not None and job.running and job.folder is not None \
                        and _overlap(job.folder, folder):
                    return tr("A bulk run on another page is working on {folder}; wait for it to finish.",
                              folder=job.folder)
            for run in self.runs.values():
                if run.job.running and _overlap(run.folder, folder):
                    return tr("Run {run} ({program}) is working on {folder}; wait for it to finish.",
                              run=run.id, program=run.program, folder=run.folder)
        return ""

    def start_run(self, kind: str, folder: Path, program: str, romanize: bool | None, overwrite: bool,
                  dry_run: bool) -> ApiRun:
        """--auto (or --auto --isrc) on *folder*, inside the root."""
        files, problem = core.check_music_directory(folder)
        if problem is not None:
            raise ApiError(400, problem.message)
        cache = tagging.MetadataCache()
        files = core.sort_files([f for f in files if self.mode.is_inside(f)], cache)
        with self.lock:
            if busy := self.busy(folder, None):
                raise ApiError(409, busy)
            if kind == "isrc":
                backup_root = None
                steps = core.isrcs(files, cache, dry_run)
            else:
                backup_root = core.backup_directory() if overwrite and not dry_run else None
                steps = core.batch(files, folder, cache, overwrite, dry_run, backup_root, romanize)
            job = Job(kind, len(files), {}, backup_root, dry_run)
            job.folder = folder
            run = ApiRun(self._new_id(self.runs), kind, folder, job, program)
            self.runs[run.id] = run
            job.thread = threading.Thread(target=i18n.bound(job.run), args=(steps,), name="lyrembed-api-run", daemon=True)
            job.thread.start()
        return run

    def _trim(self) -> None:
        # Under self.lock: too many pages, the one idle longest goes first.
        while len(self.pages) > MAX_PAGES:
            idle = [s for s in self.pages.values() if not (s.job is not None and s.job.running)]
            if not idle:
                return
            oldest = min(idle, key=lambda s: s.last_contact)
            self.pages.pop(oldest.page_id)
            threading.Thread(target=oldest.close, name="lyrembed-page-close", daemon=True).start()

    def sweep(self, now: float | None = None) -> None:
        """Drop pages nobody uses and runs that ended long ago."""
        now = time.monotonic() if now is None else now
        gone = []
        with self.lock:
            for page_id, session in list(self.pages.items()):
                running = session.job is not None and session.job.running
                if not running and now - session.last_contact > PAGE_IDLE:
                    gone.append(self.pages.pop(page_id))
            for run in self.runs.values():
                if not run.job.running and run.ended_at is None:
                    run.ended_at = now
            for run in sorted((r for r in self.runs.values() if r.ended_at is not None), key=lambda r: r.ended_at):
                if now - run.ended_at > RUN_KEEP or len(self.runs) > MAX_RUNS:
                    del self.runs[run.id]
        for session in gone:
            session.close()

    def close(self) -> None:
        """lyrembed ends: every run finishes its current track."""
        with self.lock:
            runs, pages = list(self.runs.values()), list(self.pages.values())
        for run in runs:
            run.job.stop.set()
        for run in runs:
            if run.job.thread is not None:
                run.job.thread.join(timeout=120)
        for session in pages:
            session.close()


def api_info(mode: servermode.ServerMode) -> dict:
    """GET /api/v1/info: D-Bus GetInfo's answer, the root as the music folder."""
    return {
        "version": config.__version__,
        "apiVersion": API_VERSION,
        "musicFolder": str(mode.root),
        "romanizationLayout": str(config.get("settings", "romanization_layout", "") or ""),
        "maxFileCount": core.max_file_count(),
        "romanizes": [key for key in ("ko", "ja", "zh", "yue", "any") if text.ROMANIZERS[key][1]()],
    }


def api_romanize(body: dict) -> dict:
    """POST /api/v1/romanize: romanize --stdio's answer for one request."""
    lyrics, hint = body.get("lyrics"), body.get("han_hint")
    if not isinstance(lyrics, str):
        raise ApiError(400, 'Expected {"lyrics": "...", "han_hint": "ja" | "zh" | "yue" | null}.')
    if hint not in (None, "", *text.HAN_HINTS):
        raise ApiError(400, f'han_hint is "ja", "zh", "yue" or null, not {hint!r}.')
    if len(lyrics) > MAX_ROMANIZE:
        raise ApiError(413, f"Lyrics of {len(lyrics)} characters; at most {MAX_ROMANIZE} are romanized.")
    with _ROMANIZE_LOCK:
        result, language, reason = core.romanize_for_display(lyrics, hint or None)
    return {"lyrics": result, "language": language, "reason": reason}


# --- HTTP --------------------------------------------------------------------
_TRACK_ROUTE = re.compile(r"^/api/tracks/(\d+)(?:/(search|save|delete|extract))?$")
# What only a lyrembed on this computer can do: nothing in server mode.
_DESKTOP_ONLY = {"/api/quit", "/api/update", "/api/update/check", "/api/update/install",
                 "/api/update/restart", "/api/picard", "/api/import"}
# What the login page needs before anyone has logged in (server mode, own password).
# icon.svg: the program's full icon, as on the status pages (and the app menu).
_LOGIN_FILES = {"login.html", "login.js", "i18n.js", "base.css", "style.css", "logo.svg", "icon.svg"}
_AUDIO_ROUTE = re.compile(r"^/api/tracks/(\d+)/audio$")
_COVER_ROUTE = re.compile(r"^/api/tracks/(\d+)/cover$")
_PAGE_ROUTE = re.compile(r"^/p/([A-Za-z0-9_-]{6,32})(/.*)$")
_API_PATH = re.compile(r"^(?:/p/[A-Za-z0-9_-]+)?/api/")
_V1_PAGE = re.compile(r"^/api/v1/pages/([A-Za-z0-9_-]+)(/stop)?$")
_V1_RUN = re.compile(r"^/api/v1/runs/([A-Za-z0-9_-]+)(/stop)?$")


_IN_HTML = re.compile(r"\{\{(.+?)\}\}")


def _translated(page: str) -> str:
    """An HTML file of static/ in the request's language: {{texts}} in it
    are translated, @catalogue@ is what the page's own code translates with."""
    page = _IN_HTML.sub(lambda match: html.escape(tr(match.group(1))), page)
    return page.replace("@language@", i18n.language().replace("_", "-")).replace(
        "@catalogue@", i18n.page_catalogue(i18n.language()))


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, session: WebSession, token: str, port: int = 0,
                 mode: servermode.ServerMode | None = None) -> None:
        self.mode = mode
        self.logins = servermode.Logins(mode.password) if mode is not None and mode.password else None
        if mode is not None and ":" in mode.host:
            self.address_family = socket.AF_INET6
        super().__init__((mode.host, mode.port) if mode is not None else ("127.0.0.1", port), _Handler)
        self.session = session
        self.pages = Pages(mode) if mode is not None else None
        self.token = token
        self.stop = threading.Event()
        self.last_contact: float | None = None
        self.closing_at: float | None = None

    @property
    def port(self) -> int:
        return self.server_address[1]

    def contact(self) -> None:
        self.last_contact = time.monotonic()
        self.closing_at = None

    def page_gone(self) -> bool:
        """True once the page was closed: it said so and did not come back, or
        it stopped pinging. Before the first visit nothing counts as gone; the
        browser may not have opened, and the address is printed to open it."""
        now = time.monotonic()
        if self.closing_at is not None and now - self.closing_at > CLOSE_GRACE:
            return True
        return self.last_contact is not None and now - self.last_contact > HEARTBEAT_TIMEOUT


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = "lyrembed"

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - the base class's name
        log.debug("web: " + format, *args)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    # checks
    def _host_ok(self) -> bool:
        # Another site's page could reach 127.0.0.1 through a name it controls
        # (DNS rebinding); the Host header then carries that name.
        host = self.headers.get("Host", "")
        if self.server.mode is not None:
            return self.server.mode.host_ok(host)
        return host in (f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}")

    def _cookie_token(self) -> str:
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == cookie_name(self.server.port):
                return value
        return ""

    def _authorized(self) -> bool:
        mode = self.server.mode
        if mode is None:
            return hmac.compare_digest(self._cookie_token().encode(), self.server.token.encode())
        if mode.proxy_key:
            return True  # the proxy logged in; _dispatch checked its key on every request
        return self.server.logins is not None and self.server.logins.valid(self._cookie_token())

    def _refusal(self) -> ApiError:
        if self.server.mode is None:
            return ApiError(403, tr("Open lyrembed through the address it printed in the terminal."))
        return ApiError(403, tr("Log in first."))

    def _check_origin(self) -> None:
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin", "")
        mode = self.server.mode
        if not (mode.origin_ok(origin, host) if mode is not None else origin == f"http://{host}"):
            raise ApiError(403, "Requests must come from lyrembed's own page.")

    def _body(self, json_required: bool) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ApiError(413, "Request too large.")
        raw = self.rfile.read(length) if length else b""
        if not json_required:
            return {}
        # A form on another site cannot send this type without asking first.
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            raise ApiError(415, "Expected JSON.")
        try:
            data = json.loads(raw or b"{}")
        except ValueError as exc:
            raise ApiError(400, f"Invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ApiError(400, "Expected a JSON object.")
        return data

    # responses
    def _send(self, status: int, body: bytes, content_type: str, headers: dict | None = None,
              cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, data) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _send_text(self, status: int, message: str) -> None:
        self._send(status, message.encode("utf-8"), "text/plain; charset=utf-8")

    # routing
    def _language(self) -> str:
        """The language this request is answered in. On this computer the
        system's, and the browser's where that says nothing (Windows); in
        server mode the browser's, as the system there is the server's. A
        program's API answers are English unless it asks for another."""
        browser = i18n.accepted(self.headers.get("Accept-Language", ""))
        if self.server.mode is None:
            return i18n.choose(config.get("settings", "language"), i18n.environment(), browser)
        if self.path.startswith("/api/v1/"):
            return i18n.choose(i18n.SYSTEM, browser)
        return i18n.choose(config.get("settings", "language"), browser, i18n.environment())

    def _dispatch(self, method: str) -> None:
        i18n.use(self._language())
        try:
            if not self._host_ok():
                if self.server.mode is not None:
                    raise ApiError(400, tr(
                        "lyrembed doesn't answer to this address: open it at one it printed "
                        "at the start (the names given with --allow-host, or localhost)."))
                raise ApiError(400, "Unexpected host.")
            mode = self.server.mode
            if mode is not None and mode.proxy_key and not mode.proxied(self.headers.get(servermode.PROXY_HEADER)):
                # Every request, the static files too: nothing is served around the proxy.
                raise ApiError(403, tr("Open lyrembed through the home network's login."))
            url = urlsplit(self.path)
            if mode is not None and url.path.startswith("/api/v1/"):
                # Programs: their key, no cookie, no Origin (they send none).
                self._api_v1(method, url.path, parse_qs(url.query))
                return
            if method == "GET" and url.path == "/":
                self._index(url.query)
                return
            if self.server.logins is not None:
                if method == "GET" and url.path.startswith("/static/") and url.path[8:] in _LOGIN_FILES:
                    self._static(url.path[len("/static/"):])
                    return
                if method == "POST" and url.path == "/api/login":
                    self._check_origin()
                    self._login(self._body(json_required=True))
                    return
            if not self._authorized():
                raise self._refusal()
            if method == "GET" and url.path.startswith("/static/"):
                self._static(url.path[len("/static/"):])
                return
            session, path = self.server.session, url.path
            if mode is not None:
                # Each page has its address, /p/<id>/, and its API below it.
                page = _PAGE_ROUTE.match(url.path)
                if page is None:
                    if self.server.logins is not None and method == "POST" and url.path == "/api/logout":
                        self._check_origin()
                        self._logout()
                        return
                    raise ApiError(404, "Not found.")
                session, path = self.server.pages.page(page.group(1)), page.group(2)
                if method == "GET" and path == "/":
                    if session is None:   # gone after a long while: a new page
                        self._send(303, b"", "text/plain", {"Location": "/"})
                    else:
                        self._static("index.html")
                    return
                if session is None:
                    raise ApiError(404, tr("This page has ended; open lyrembed again."))
                if path in _DESKTOP_ONLY and not (path == "/api/quit" and session.return_url):
                    raise ApiError(404, tr("Not available when lyrembed runs as a server."))
            if not path.startswith("/api/"):
                raise ApiError(404, "Not found.")
            audio = _AUDIO_ROUTE.match(path) if method == "GET" else None
            if audio:
                self.server.contact()
                self._audio(session, int(audio.group(1)))
                return
            cover = _COVER_ROUTE.match(path) if method == "GET" else None
            if cover:
                data, content_type = session.cover(int(cover.group(1)))
                # The page asks with ?v=<cover id>, so a changed cover is a new address.
                self._send(200, data, content_type, cache="private, max-age=86400")
                return
            if method == "POST":
                self._check_origin()
            body = self._body(json_required=path != "/api/closing") if method == "POST" else {}
            self.server.contact()
            self._send_json(200, self._api(session, method, path, parse_qs(url.query), body))
            # Only once the answer is out: stopping first could end the
            # program while the answer is still being written.
            if path == "/api/closing":
                self.server.closing_at = time.monotonic()
            elif mode is not None and path == "/api/quit":
                # Done on a page another program opened: that page goes, lyrembed stays.
                threading.Thread(target=self.server.pages.end_page, args=(session,),
                                 name="lyrembed-page-done", daemon=True).start()
            elif path == "/api/quit" or (path == "/api/update/restart" and session.restart_requested):
                self.wfile.flush()
                self.server.stop.set()
        except (BrokenPipeError, ConnectionResetError):
            return  # the page went away mid-answer (a closed tab, a reload)
        except ApiError as exc:
            # The page reads the reason from JSON, also below a page's own address.
            if _API_PATH.match(self.path):
                self._send_json(exc.status, {"error": exc.message})
            else:
                self._send_text(exc.status, exc.message)
        except Exception as exc:  # a bug must not kill the server thread silently
            log.exception("web request failed: %s %s", method, self.path)
            self._send_json(500, {"error": tr("Internal error: {error}", error=exc)})

    def _login(self, body: dict) -> None:
        logins = self.server.logins
        assert logins is not None and self.server.mode is not None
        try:
            token = logins.attempt(self.client_address[0], str(body.get("password", "")))
        except servermode.TooManyTries as exc:
            message = tr("Too many wrong passwords; try again in {seconds} s.", seconds=f"{exc.seconds:.0f}")
            self._send(429, json.dumps({"error": message}).encode(), "application/json; charset=utf-8",
                       {"Retry-After": str(max(1, int(exc.seconds + 0.999)))})
            return
        if token is None:
            raise ApiError(403, tr("That isn't the password."))
        self._send(200, b'{"ok": true}', "application/json; charset=utf-8", {
            "Set-Cookie": f"{cookie_name(self.server.port)}={token}{self.server.mode.cookie_flags()}"})

    def _logout(self) -> None:
        assert self.server.logins is not None and self.server.mode is not None
        self.server.logins.logout(self._cookie_token())
        self._send(200, b'{"ok": true}', "application/json; charset=utf-8", {
            "Set-Cookie": f"{cookie_name(self.server.port)}=;{self.server.mode.cookie_flags()[1:]}; Max-Age=0"})

    # the network API (server mode)
    def _api_v1(self, method: str, path: str, query: dict) -> None:
        mode = self.server.mode
        assert mode is not None
        if mode.api_keys is None:
            raise ApiError(404, "The network API is off: it needs LYREMBED_API_KEYS_FILE.")
        scheme, _, given = self.headers.get("Authorization", "").partition(" ")
        program = mode.api_keys.name(given.strip()) if scheme.lower() == "bearer" else None
        if program is None:
            self._send(401, b'{"error": "A program key is needed: Authorization: Bearer <key>."}',
                       "application/json; charset=utf-8", {"WWW-Authenticate": "Bearer"})
            return
        body = self._body(json_required=True) if method == "POST" else {}
        self._send_json(200, self._v1(method, path, query, body, program))

    def _page_url(self, page_id: str) -> str:
        # The address the caller used (an allowed name, checked above), so
        # the browser goes through the same proxy.
        assert self.server.mode is not None
        return f"{self.server.mode.scheme}://{self.headers.get('Host', '')}/p/{page_id}/"

    def _v1_folder(self, raw) -> Path:
        assert self.server.mode is not None
        if not isinstance(raw, str):
            raise ApiError(400, "folder is a path relative to the music folder, such as \"Artist/Album\".")
        try:
            return self.server.mode.relative(raw)
        except servermode.OutsideRoot as exc:
            raise ApiError(403, tr("'{folder}' is outside {root}, the only folder this server shows.",
                                   folder=raw, root=self.server.mode.root)) from exc

    def _page_view(self, session: WebSession) -> dict:
        assert self.server.mode is not None
        job = session.job
        return {"page": session.page_id, "url": self._page_url(session.page_id),
                "folder": _relative(session.base_dir, self.server.mode.root),
                "bulkRun": bool(job is not None and job.running), "returnUrl": session.return_url}

    def _v1(self, method: str, path: str, query: dict, body: dict, program: str):
        pages, mode = self.server.pages, self.server.mode
        assert pages is not None and mode is not None
        if method == "GET" and path == "/api/v1/info":
            return api_info(mode)
        if method == "GET" and path == "/api/v1/aliases":
            return {"groups": [list(group) for group in config.alias_groups()]}
        if method == "POST" and path == "/api/v1/romanize":
            return api_romanize(body)
        if method == "POST" and path == "/api/v1/pages":
            folder = body.get("folder", "")
            resolved = self._v1_folder(folder) if folder else None
            back, name = body.get("returnUrl") or "", body.get("returnName") or ""
            if not isinstance(back, str) or not isinstance(name, str) or (back and not mode.return_ok(back)):
                raise ApiError(400, "returnUrl must be a page on the caller's computer (http://127.0.0.1:PORT/) "
                                    "or one given with --allow-return.")
            if name and not back:
                raise ApiError(400, "returnName only applies together with returnUrl.")
            session = pages.page_on(resolved) if resolved is not None else None
            if session is None:
                session = pages.new_page(resolved, back, name, strict=True)
            elif back:
                session.return_url, session.return_name = back, name
            return self._page_view(session)
        if method == "GET" and path == "/api/v1/pages":
            with pages.lock:
                listed = list(pages.pages.values())
            return {"pages": [self._page_view(s) for s in listed]}
        if (match := _V1_PAGE.match(path)) and method == ("POST" if match.group(2) else "GET"):
            with pages.lock:
                session = pages.pages.get(match.group(1))
                if session is not None and match.group(2):
                    # Gone at once (404 from now on, as after Done); its bulk
                    # run finishes the current track in the background.
                    pages.pages.pop(session.page_id, None)
            if session is None:
                raise ApiError(404, tr("There is no such page (any more): it was done or closed."))
            view = self._page_view(session)
            if match.group(2):
                threading.Thread(target=session.close, name="lyrembed-page-stop", daemon=True).start()
            return view
        if method == "POST" and path == "/api/v1/runs":
            isrc, romanize = bool(body.get("isrc")), body.get("romanize")
            overwrite, dry_run = bool(body.get("overwrite")), bool(body.get("dryRun"))
            if romanize is not None and not isinstance(romanize, bool):
                raise ApiError(400, "romanize is true, false or left out (the setting auto_romanize).")
            if isrc and (overwrite or romanize is not None):
                raise ApiError(400, "overwrite and romanize are about lyrics; an ISRC run never replaces an ISRC.")
            folder = self._v1_folder(body.get("folder", ""))
            run = pages.start_run("isrc" if isrc else "fetch", folder, program, romanize, overwrite, dry_run)
            return run.view(mode.root)
        if method == "GET" and path == "/api/v1/runs":
            with pages.lock:
                runs = list(pages.runs.values())
            return {"runs": [run.view(mode.root) for run in runs]}
        if match := _V1_RUN.match(path):
            with pages.lock:
                run = pages.runs.get(match.group(1))
            if run is None:
                raise ApiError(404, tr("There is no such run (any more)."))
            if method == "POST" and match.group(2):
                run.job.stop.set()
                return run.view(mode.root)
            if method == "GET" and not match.group(2):
                since = (query.get("since") or ["0"])[0]
                return run.view(mode.root, int(since) if since.isdigit() else 0)
        raise ApiError(404, "Not found.")

    def _index(self, query: str) -> None:
        if self.server.mode is not None:
            # No token in addresses: the proxy's login or the login page;
            # then a page of its own for this visit.
            if not self._authorized():
                self._static("login.html")
                return
            session = self.server.pages.new_page()
            self._send(303, b"", "text/plain", {"Location": f"/p/{session.page_id}/"})
            return
        given = (parse_qs(query).get("token") or [""])[0]
        if given and hmac.compare_digest(given.encode(), self.server.token.encode()):
            # The token leaves the address bar (and the history) at once.
            self._send(303, b"", "text/plain", {
                "Location": "/",
                "Set-Cookie": f"{cookie_name(self.server.port)}={self.server.token}; HttpOnly; SameSite=Strict; Path=/",
            })
            return
        if not self._authorized():
            raise ApiError(403, tr("Open lyrembed through the address it printed in the terminal."))
        self._static("index.html")

    def _static(self, name: str) -> None:
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR.resolve() not in target.parents or not target.is_file():
            raise ApiError(404, "Not found.")
        content_type = _CONTENT_TYPES.get(target.suffix)
        if content_type is None:
            raise ApiError(404, "Not found.")
        if target.suffix == ".html":
            body = _translated(target.read_text(encoding="utf-8")).encode("utf-8")
            self._send(200, body, content_type, {"Content-Security-Policy": _CSP})
            return
        self._send(200, target.read_bytes(), content_type)

    def _audio(self, session: WebSession, index: int) -> None:
        """Serve a track with byte ranges: without them a browser cannot seek."""
        path, content_type = session.audio(index)
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise ApiError(404, tr("'{file}' cannot be read: {error}", file=path.name, error=exc.strerror)) from exc
        start, end, status = 0, size - 1, 200
        wanted = self.headers.get("Range")
        if wanted:
            match = _RANGE.fullmatch(wanted.strip())
            if not match or not (match.group(1) or match.group(2)):
                raise ApiError(416, "Unsupported range.")
            if match.group(1):
                start = int(match.group(1))
                end = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
            else:
                start = max(0, size - int(match.group(2)))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        remaining = end - start + 1
        try:
            with path.open("rb") as handle:
                handle.seek(start)
                while remaining > 0:
                    chunk = handle.read(min(_CHUNK, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser dropped the request, as it does on every seek

    def _api(self, session: WebSession, method: str, path: str, query: dict, body: dict):
        if method == "GET" and path == "/api/library":
            return session.library()
        if method == "GET" and path == "/api/folders":
            return session.folders((query.get("path") or [""])[0])
        if method == "POST" and path == "/api/folder":
            return session.open_folder(str(body.get("path", "")))
        if method == "POST" and path == "/api/inspect":
            return session.inspect(str(body.get("lyrics", "")))
        if method == "GET" and path == "/api/jobs/current":
            since = (query.get("since") or ["0"])[0]
            return {"job": session.job_view(int(since) if since.isdigit() else 0)}
        if method == "POST" and path == "/api/jobs":
            romanize = body.get("romanize")
            return {"job": session.start_job(
                str(body.get("action", "")), body.get("tracks") or [], overwrite=bool(body.get("overwrite")),
                dry_run=bool(body.get("dryRun")), romanize=None if romanize is None else bool(romanize),
                delete_sidecars=bool(body.get("deleteSidecars")))}
        if method == "POST" and path == "/api/picard":
            return session.open_in_picard(body.get("tracks") or [])
        if method == "POST" and path == "/api/jobs/current/stop":
            return {"job": session.stop_job()}
        if method == "GET" and path == "/api/settings":
            return session.settings()
        if method == "POST" and path == "/api/settings":
            return session.save_settings(body.get("changes") or [])
        if method == "GET" and path == "/api/aliases":
            return session.aliases()
        if method == "POST" and path == "/api/aliases":
            return session.save_aliases(body.get("groups"))
        if method == "POST" and path == "/api/auto-romanize":
            return session.auto_romanize(str(body.get("lyrics", "")))
        if method == "POST" and path == "/api/romanizers":
            return session.romanizers(str(body.get("lyrics", "")))
        if method == "POST" and path == "/api/import":
            return session.start_import()
        if method == "POST" and path == "/api/romanize":
            return session.romanize(str(body.get("lyrics", "")), str(body.get("key", "")),
                                    str(body.get("hanDefault", "zh")), bool(body.get("keepOriginal")))
        if method == "GET" and path == "/api/update":
            return session.updates.view()
        if method == "POST" and path == "/api/update/check":
            return session.updates.check()
        if method == "POST" and path == "/api/update/install":
            return session.updates.install()
        if method == "POST" and path == "/api/update/restart":
            return session.request_restart()
        if method == "POST" and path == "/api/ping":
            # The page learns about a newer lyrembed found meanwhile.
            if self.server.mode is not None:
                return {"ok": True}
            return {"ok": True, "update": session.updates.view()}
        if method == "POST" and path in ("/api/closing", "/api/quit"):
            return {"ok": True}
        match = _TRACK_ROUTE.match(path)
        if match:
            index, action = int(match.group(1)), match.group(2)
            if method == "GET" and action is None:
                return session.track(index)
            if method == "POST" and action == "search":
                title, artist = body.get("title"), body.get("artist")
                return session.search(index, title=None if title is None else str(title),
                                      artist=None if artist is None else str(artist),
                                      refresh=bool(body.get("refresh")), aliases=bool(body.get("aliases")))
            if method == "POST" and action == "save":
                return session.save(index, str(body.get("lyrics", "")))
            if method == "POST" and action == "delete":
                return session.delete(index, bool(body.get("sidecar")))
            if method == "POST" and action == "extract":
                return session.extract(index)
        raise ApiError(404, "Not found.")


# The page's address, the first line serve prints: read by cdport and by
# dbus_service, keep the wording and never translate it.
RUNNING_LINE = "lyrembed is running at {url}"


def serve_network(mode: servermode.ServerMode, start: Path | None = None) -> int:
    """Server mode: answer the home network until Ctrl+C (a container's stop
    signal). Every visit gets a page of its own; closing it ends nothing,
    and a bulk run goes on without it. *start*: the folder new pages open."""
    server = _Server(None, "", mode=mode)
    assert server.pages is not None
    server.pages.start = start
    thread = threading.Thread(target=server.serve_forever, name="lyrembed-web", daemon=True)
    thread.start()
    try:
        # 0.0.0.0 is where it listens, not an address for a browser: the
        # names it answers are (localhost last, it only works on this computer).
        names = mode.addresses()
        ui.info(RUNNING_LINE.format(url=f"{mode.scheme}://{names[0]}/"))
        ui.info(tr("Server mode, behind the reverse proxy's login (its key on every request).") if mode.login == "proxy"
                else tr("Server mode, behind lyrembed's own password."))
        ui.info(tr("Open it at: {addresses}", addresses=", ".join(f"{mode.scheme}://{h}/" for h in names)))
        ui.info(tr("It shows {folder} and nothing outside it. Stop with Ctrl+C.", folder=mode.root))
        if mode.api_keys is not None:
            ui.info(tr("The network API (/api/v1/) takes the program keys in {file}.", file=mode.api_keys.path))
        sys.stdout.flush()
        ticks = 0
        while not server.stop.wait(1.0):
            ticks += 1
            if ticks % 60 == 0:
                server.pages.sweep()
    finally:
        with server.pages.lock:
            running = any(s.job is not None and s.job.running for s in server.pages.pages.values()) or \
                any(r.job.running for r in server.pages.runs.values())
        if running:
            ui.info(tr("Finishing the current track of the bulk runs…"))
        server.shutdown()
        server.server_close()
        server.pages.close()
    return 0


def serve(session: WebSession, open_browser: bool = True, port: int = 0, token: str = "",
          unvisited: float = 0) -> int:
    """Run the page until it is quit or closed; returns the exit code.

    port and token come from the lyrembed this one replaced after an update
    (cli.RESTART_ENV): the same address and cookie, so its open tab only
    needs to reload. When the port is taken meanwhile, a new one is printed.
    unvisited: stop when nobody opened the page for that many seconds (0:
    wait for ever). Pages started over D-Bus use it: a caller that never
    opened the address would otherwise keep lyrembed, and the service that
    started it, running until logout.
    """
    restarted = bool(token)
    began = time.monotonic()
    token = token or secrets.token_urlsafe(24)
    try:
        server = _Server(session, token, port)
    except OSError as exc:
        if not restarted:
            raise
        ui.warn(tr("The page's port {port} is no longer free ({error}); it has a new address.",
                   port=port, error=exc.strerror or exc))
        token = secrets.token_urlsafe(24)
        server = _Server(session, token, 0)
        open_browser = True
    url = f"http://127.0.0.1:{server.port}/?token={token}"
    # Where cdport's page sends the tab back; the cookie is already set.
    session.page_url = f"http://127.0.0.1:{server.port}/"
    thread = threading.Thread(target=server.serve_forever, name="lyrembed-web", daemon=True)
    thread.start()
    try:
        # The first line's wording is read by cdport (web._HANDOFF there) and
        # by dbus_service (_PAGE).
        ui.info(RUNNING_LINE.format(url=url))
        opened = open_browser and container.open_url(url)
        if session.return_url:
            ui.info(tr("Its Done button ends lyrembed and goes back to {name}.", name=session.return_name)
                    if session.return_name else tr("Its Done button ends lyrembed and goes back to the previous page."))
        else:
            if restarted and not open_browser:
                ui.info(tr("The page that was open reloads by itself."))
            elif not opened:
                ui.info(tr("Open that address in your browser."))
            ui.info(tr("Quit on the page, or press Ctrl+C here."))
        # Whoever started lyrembed may be reading the address from a pipe.
        sys.stdout.flush()
        if wants_update_check(session):
            session.updates.check(quiet=True)
        while not server.stop.wait(1.0):
            if server.page_gone() and not session.import_away():
                ui.info(tr("The page was closed - stopping."))
                break
            if unvisited and server.last_contact is None and time.monotonic() - began > unvisited:
                ui.info(tr("Nobody opened the page in {seconds} s - stopping.", seconds=f"{unvisited:.0f}"))
                break
        if session.restart_requested:
            session.restart_to = (server.port, token)
        if session.job is not None and session.job.running:
            ui.info(tr("Finishing the current track of the bulk run…"))
    finally:
        server.shutdown()
        server.server_close()
        session.close()
    return 0
