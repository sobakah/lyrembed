"""Configuration loading with recursive merging of user overrides."""

from __future__ import annotations

import copy
import json
import logging
import os
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

from . import i18n
from .i18n import mark, tr

log = logging.getLogger(__name__)

__version__ = "1.3.0"
PROJECT_URL = "https://github.com/sobakah/lyrembed"

DEFAULT_CONFIG: dict[str, Any] = {
    # Extra groups from the user; the built-in ones live in aliases.json.
    "aliases": [],
    "cleaning": {
        "feature_regex": r"[\(\[][\s]*(?:feat\.?|featuring|ft\.?)\s+[^\)\]]+[\)\]]",
        "trailing_feature_regex": r"\s+(?:feat\.?|featuring|ft\.?)\s+.*$",
        "korean_bracket_regex": r"[\(\[][^\)\]]*[가-힣ㄱ-ㅎㅏ-ㅣ][^\)\]]*[\)\]]",
        "japanese_bracket_regex": r"[\(\[][^\)\]]*[ぁ-ゖァ-ヺ一-龥][^\)\]]*[\)\]]",
        "chinese_bracket_regex": r"[\(\[][^\)\]]*[一-龥][^\)\]]*[\)\]]",
        "ignore_words_artist_match": ["the", "and", "feat", "ft", "with", "&"],
        "strip_all_brackets": False,
    },
    "api": {
        "lrclib_url": "https://lrclib.net/api",
        "netease_search_url": "https://music.163.com/api/search/pc",
        "netease_lyric_url": "https://music.163.com/api/song/lyric",
        "qqmusic_search_url": "https://c.y.qq.com/soso/fcgi-bin/client_search_cp",
        "qqmusic_lyric_url": "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg",
        "megalobiz_url": "https://api.megalobiz.com/api/public/v1",
        "megalobiz_api_key": "",
        "timeout_seconds": 6,
        "netease_search_limit": 6,
        "user_agent": f"lyrembed/{__version__} ({PROJECT_URL})",
        "max_workers": 8,
        "retry_total": 2,
        "retry_backoff": 0.3,
        "duration_tolerance_seconds": 2,
        "syncedlyrics_timeout_seconds": 15,
        "syncedlyrics_as_fallback": True,
        "syncedlyrics_providers": ["Musixmatch", "Genius"],
        "batch_delay_seconds": 1.0,
        "enable_lrclib": True,
        "enable_netease": True,
        "enable_qqmusic": True,
        "enable_megalobiz": True,
        "enable_syncedlyrics": True,
        "enable_musicbrainz": False,
        "musicbrainz_url": "https://musicbrainz.org/ws/2",
    },
    "settings": {
        "language": i18n.SYSTEM,
        "supported_extensions": [".flac", ".mp3", ".ogg", ".opus", ".m4a"],
        "non_latin_ratio_threshold": 0.1,
        "max_search_depth": 3,
        "max_file_count": 250,
        "search_cache_entries": 64,
        "prefer_latin": False,
        "prefer_synced": True,
        "sort_by_tags": False,
        "write_sidecar_lrc": False,
        "id3_v2_version": 4,
        "uslt_language": "eng",
        "romanization_layout": "replace",
        "auto_romanize": False,
        "prefer_album_artist": False,
        "search_all_aliases": False,
        "color": "auto",
        "check_for_updates": True,
    },
}

# What each setting does, written next to it into config.example.json.
SETTING_HELP: dict[str, Any] = {
    "aliases": (
        "Your own artist alias groups, added to the built-in ones in "
        "lyrembed/aliases.json (groups sharing a name are merged). Each group lists "
        "names of one artist, e.g. [[\"Hoshino Gen\", \"星野源\"]]."
    ),
    "cleaning": mark({
        "feature_regex": "Removes '(feat. X)' / '[ft. X]' from titles and artists before searching.",
        "trailing_feature_regex": "Removes a trailing ' feat. X' without brackets.",
        "korean_bracket_regex": "Removes bracketed Korean subtitles, e.g. 'Love Scenario (사랑을 했다)'.",
        "japanese_bracket_regex": "Removes bracketed Japanese subtitles.",
        "chinese_bracket_regex": "Removes bracketed Chinese subtitles.",
        "ignore_words_artist_match": "Words ignored when comparing artist names word by word.",
        "strip_all_brackets": (
            "true removes everything in (...) and [...] from title, artist and album "
            "before searching, e.g. member lists: 'Group (\"A\", \"B\")'. Also drops '(Live)'."
        ),
    }),
    "api": mark({
        "lrclib_url": "LRCLIB API base URL.",
        "netease_search_url": "NetEase search endpoint.",
        "netease_lyric_url": "NetEase lyrics endpoint.",
        "qqmusic_search_url": "QQ Music search endpoint.",
        "qqmusic_lyric_url": "QQ Music lyrics endpoint.",
        "megalobiz_url": "Megalobiz public API base URL.",
        "megalobiz_api_key": (
            "Optional free key from megalobiz.com/developers: raises its limits from 30 requests a "
            "minute and 1,000 a day per IP."
        ),
        "timeout_seconds": "Timeout per HTTP request.",
        "netease_search_limit": "How many NetEase search results to consider; lyrics are fetched for the best three.",
        "max_workers": "Parallel requests per search.",
        "retry_total": "Retries for failed requests.",
        "retry_backoff": "Backoff factor between retries, in seconds.",
        "duration_tolerance_seconds": "Allowed length difference for a confident (automatic) match.",
        "syncedlyrics_timeout_seconds": "How long to wait for the syncedlyrics scrapers.",
        "syncedlyrics_as_fallback": (
            "true runs the syncedlyrics scrapers only when LRCLIB, NetEase and QQ Music find no synced "
            "lyrics that fit; false runs them with every search."
        ),
        "syncedlyrics_providers": (
            "Sources syncedlyrics may use, in its own order. LRCLIB, NetEase and Megalobiz are left out because "
            "lyrembed asks them directly; [] lets syncedlyrics use all of its sources."
        ),
        "batch_delay_seconds": "Pause between tracks in batch mode, to go easy on LRCLIB.",
        "enable_lrclib": "Search LRCLIB.",
        "enable_netease": "Search NetEase.",
        "enable_qqmusic": "Search QQ Music (strong for Chinese, Korean and Japanese music).",
        "enable_megalobiz": (
            "Search Megalobiz (community-synced lyrics, often several versions) when the first "
            "providers find no synced lyrics that fit."
        ),
        "enable_syncedlyrics": "Search via syncedlyrics (needs the optional package).",
        "enable_musicbrainz": (
            "true asks MusicBrainz whether a track is instrumental, for files tagged with a "
            "MusicBrainz recording ID (Picard). One extra request per track, at most one per second."
        ),
        "musicbrainz_url": "MusicBrainz API base URL.",
    }),
    "settings": mark({
        "language": (
            "The language of the page and of the messages in the terminal. \"system\" follows the system's "
            "(in server mode the browser's); a code such as \"en\" or \"de\" chooses one."
        ),
        "supported_extensions": "File types to scan; can only narrow the five supported ones.",
        "non_latin_ratio_threshold": "Share of lyric lines with non-Latin letters above which lyrics count as original script (0.1 = 10%).",
        "max_search_depth": "Folder levels to scan below the start folder.",
        "max_file_count": "Stop the scan above this many files; 0 = no limit.",
        "search_cache_entries": "Searches kept in memory per session.",
        "prefer_latin": "true ranks romanized lyrics first; false leaves the script out of the ranking.",
        "prefer_synced": "true ranks synced lyrics above plain ones, even above an exact match with plain lyrics only.",
        "sort_by_tags": "true sorts by disc/track number, false by file name.",
        "write_sidecar_lrc": "Also write a .lrc file next to each track.",
        "id3_v2_version": "ID3v2 version (3 or 4) for MP3s without a tag; existing tags keep theirs.",
        "uslt_language": "Three-letter language code stored with MP3 lyrics.",
        "romanization_layout": (
            "\"replace\" or \"below\" (keep the original line): preselected when romanizing on the page, "
            "and used by the bulk action and batch mode."
        ),
        "auto_romanize": (
            "true romanizes the lyrics batch mode (--auto) embeds: detected script, layout from "
            "romanization_layout, Latin lyrics left alone. --romanize / --no-romanize override it "
            "for one run."
        ),
        "prefer_album_artist": "true searches with the album artist instead of the track artist.",
        "search_all_aliases": (
            "true searches every alias of the artist right away. false (default) searches the "
            "tag's artist first and the aliases only when that finds no synced lyrics, or on "
            "\"Also search as\" in the search results."
        ),
        "color": "Colours in the terminal output (batch mode, messages): \"auto\", \"always\" or \"never\".",
        "check_for_updates": (
            "Look for a newer lyrembed every time the page starts, in the background (asks GitHub "
            "through git), and offer to update it with pipx. Settings has a button to look right away. "
            "Batch mode never looks."
        ),
    }),
}

# Each setting's name on the settings page.
SETTING_NAMES: dict[str, dict[str, str]] = {
    "cleaning": mark({
        "feature_regex": "Feature regex",
        "trailing_feature_regex": "Trailing feature regex",
        "korean_bracket_regex": "Korean bracket regex",
        "japanese_bracket_regex": "Japanese bracket regex",
        "chinese_bracket_regex": "Chinese bracket regex",
        "ignore_words_artist_match": "Ignore words artist match",
        "strip_all_brackets": "Strip all brackets",
    }),
    "api": mark({
        "lrclib_url": "LRCLIB URL",
        "netease_search_url": "NetEase search URL",
        "netease_lyric_url": "NetEase lyric URL",
        "qqmusic_search_url": "QQ Music search URL",
        "qqmusic_lyric_url": "QQ Music lyric URL",
        "megalobiz_url": "Megalobiz URL",
        "megalobiz_api_key": "Megalobiz API key",
        "timeout_seconds": "Timeout seconds",
        "netease_search_limit": "NetEase search limit",
        "max_workers": "Max workers",
        "retry_total": "Retry total",
        "retry_backoff": "Retry backoff",
        "duration_tolerance_seconds": "Duration tolerance seconds",
        "syncedlyrics_timeout_seconds": "syncedlyrics timeout seconds",
        "syncedlyrics_as_fallback": "syncedlyrics as fallback",
        "syncedlyrics_providers": "syncedlyrics providers",
        "batch_delay_seconds": "Batch delay seconds",
        "enable_lrclib": "Enable LRCLIB",
        "enable_netease": "Enable NetEase",
        "enable_qqmusic": "Enable QQ Music",
        "enable_megalobiz": "Enable Megalobiz",
        "enable_syncedlyrics": "Enable syncedlyrics",
        "enable_musicbrainz": "Enable MusicBrainz",
        "musicbrainz_url": "MusicBrainz URL",
    }),
    "settings": mark({
        "language": "Language",
        "supported_extensions": "Supported extensions",
        "non_latin_ratio_threshold": "Non-Latin ratio threshold",
        "max_search_depth": "Max search depth",
        "max_file_count": "Max file count",
        "search_cache_entries": "Search cache entries",
        "prefer_latin": "Prefer Latin",
        "prefer_synced": "Prefer synced",
        "sort_by_tags": "Sort by tags",
        "write_sidecar_lrc": "Write sidecar .lrc",
        "id3_v2_version": "ID3v2 version",
        "uslt_language": "USLT language",
        "romanization_layout": "Romanization layout",
        "auto_romanize": "Auto romanize",
        "prefer_album_artist": "Prefer album artist",
        "search_all_aliases": "Search all aliases",
        "color": "Colour",
        "check_for_updates": "Check for updates",
    }),
}

EXAMPLE_ABOUT = [
    "lyrembed does NOT read this file. It lists every setting with its built-in default.",
    "To change settings, create ~/.config/lyrembed/config.json (or pass --config FILE)",
    "with only the keys you want to change; everything else keeps its default. Example:",
    "{ \"settings\": { \"prefer_latin\": true }, \"cleaning\": { \"strip_all_brackets\": true } }",
    "Keys starting with an underscore, like this one, are comments and ignored.",
    "Built-in artist aliases are in lyrembed/aliases.json; add your own under \"aliases\".",
    "lyrembed --list-aliases shows every alias group in effect.",
]


def example_config() -> dict:
    """The content of config.example.json: defaults with their explanations.

    Each value is preceded by an '_<key>' comment, which load_config ignores,
    so a copied example still works. api.user_agent is left out: it is derived
    from the version, and a copied value would freeze it.
    """
    example: dict[str, Any] = {"_about": EXAMPLE_ABOUT}
    for section, default in DEFAULT_CONFIG.items():
        help_text = SETTING_HELP.get(section)
        if not isinstance(default, dict):
            example[f"_{section}"] = help_text
            example[section] = copy.deepcopy(default)
            continue
        entries: dict[str, Any] = {}
        for key, value in default.items():
            if section == "api" and key == "user_agent":
                continue
            entries[f"_{key}"] = help_text[key]
            entries[key] = copy.deepcopy(value)
        example[section] = entries
    return example


def write_example(path: Path) -> None:
    path.write_text(json.dumps(example_config(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _strip_comments(value: Any) -> Any:
    """Drop '_'-prefixed keys: comments in the example config."""
    if isinstance(value, dict):
        return {k: _strip_comments(v) for k, v in value.items() if not str(k).startswith("_")}
    return value


# --- artist aliases ----------------------------------------------------------
def builtin_aliases_path():
    return resources.files(__package__).joinpath("aliases.json")


@lru_cache(maxsize=1)
def builtin_aliases() -> tuple[tuple[str, ...], ...]:
    """The groups in lyrembed/aliases.json, read once.

    Kept in a data file rather than in code, so what is in effect can be read
    and extended without reading Python.
    """
    try:
        raw = builtin_aliases_path().read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError) as exc:
        log.error("Built-in artist aliases could not be loaded: %s", exc)
        return ()
    groups = []
    for key, value in data.items():
        if key.startswith("_") or not isinstance(value, list):
            continue
        groups.extend(tuple(str(name) for name in group) for group in value if isinstance(group, list))
    return tuple(groups)


@lru_cache(maxsize=8)
def _merged_aliases(user: tuple[tuple[str, ...], ...]) -> tuple[tuple[str, ...], ...]:
    """Built-in plus user groups; groups that share a name become one, so a
    user group extending a built-in one does not split the artist in two."""
    merged: list[list[str]] = []
    for group in builtin_aliases() + user:
        names = [name for name in group if name.strip()]
        lowered = {name.lower() for name in names}
        overlapping = [g for g in merged if lowered & {name.lower() for name in g}]
        combined = [name for g in overlapping for name in g]
        for name in names:
            if name.lower() not in {c.lower() for c in combined}:
                combined.append(name)
        merged = [g for g in merged if g not in overlapping] + [combined]
    return tuple(tuple(g) for g in merged if len(g) > 1)


def alias_groups(cfg: dict | None = None) -> tuple[tuple[str, ...], ...]:
    """The built-in groups merged with the user's, from *cfg* or the
    config in effect (the D-Bus service reads the file anew at each call)."""
    user = (CONFIG if cfg is None else cfg).get("aliases", [])
    if not isinstance(user, list):
        user = []
    user_groups = tuple(
        tuple(str(name) for name in group) for group in user if isinstance(group, list)
    )
    return _merged_aliases(user_groups)


class ConfigError(Exception):
    """Raised when a configuration file exists but cannot be used."""


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge *override* into a copy of *base*.

    Unlike a flat ``dict.update()`` this keeps default sub-keys alive when the
    user only overrides part of a section.
    """
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def config_home() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) if xdg else Path.home() / ".config"


def config_search_paths() -> list[Path]:
    """The user's config, then a ``config.json`` in a source checkout."""
    paths = [config_home() / "lyrembed" / "config.json"]
    checkout = Path(__file__).resolve().parent.parent
    if (checkout / "pyproject.toml").is_file():
        paths.append(checkout / "config.json")
    return paths


# Values of the right type can still be unusable: max_workers 0 silently
# turned LRCLIB off, a negative preview_lines cut lines off the end.
# (preview_lines went with the terminal menus; see _RETIRED.)
_MINIMUMS: dict[tuple[str, str], float] = {
    ("api", "timeout_seconds"): 1,
    ("api", "netease_search_limit"): 1,
    ("api", "max_workers"): 1,
    ("api", "retry_total"): 0,
    ("api", "retry_backoff"): 0,
    ("api", "duration_tolerance_seconds"): 0,
    ("api", "syncedlyrics_timeout_seconds"): 1,
    ("api", "batch_delay_seconds"): 0,
    ("settings", "non_latin_ratio_threshold"): 0,
    ("settings", "max_search_depth"): 0,
    ("settings", "max_file_count"): 0,
    ("settings", "search_cache_entries"): 1,
}
_CHOICES: dict[tuple[str, str], tuple] = {
    ("settings", "language"): (i18n.SYSTEM, *i18n.languages()),
    ("settings", "color"): ("auto", "always", "never", "on", "off", "true", "false", "1", "0"),
    ("settings", "romanization_layout"): ("replace", "below"),
    ("settings", "id3_v2_version"): (3, 4),
}


_MAXIMUMS: dict[tuple[str, str], float] = {
    ("settings", "non_latin_ratio_threshold"): 1,
}


def _out_of_range(section: str, key: str, value: Any) -> str | None:
    """Why a value of the right type cannot be used, or None."""
    minimum = _MINIMUMS.get((section, key))
    if minimum is not None and value < minimum:
        return tr("must be at least {number}", number=minimum)
    maximum = _MAXIMUMS.get((section, key))
    if maximum is not None and value > maximum:
        return tr("must be at most {number}", number=maximum)
    if section == "cleaning" and key.endswith("_regex") and value:
        # A broken pattern used to be skipped without a word when cleaning.
        try:
            re.compile(value)
        except re.error as exc:
            return tr("is not a valid regular expression ({error})", error=exc)
    if (section, key) == ("settings", "uslt_language") and not re.fullmatch(r"[A-Za-z]{3}", value):
        return tr("must be a three-letter language code such as 'eng' or 'jpn'")
    choices = _CHOICES.get((section, key))
    if choices is not None and _as_listed(section, key, value) not in choices:
        return tr("must be one of {values}", values=", ".join(repr(c) for c in choices))
    return None


def _as_listed(section: str, key: str, value: Any) -> Any:
    """A choice as _CHOICES writes it: "DE" in a config file means "de"."""
    if isinstance(value, str):
        for choice in _CHOICES.get((section, key), ()):
            if isinstance(choice, str) and choice.lower() == value.lower():
                return choice
    return value


def _invalid_alias_groups(groups: list) -> list[str]:
    """A flat list ["BTS", "Bangtan Boys"] instead of a list of groups used to
    be dropped without a word by alias_groups()."""
    return [repr(group) for group in groups
            if not (isinstance(group, list) and all(isinstance(name, str) for name in group))]


# Settings of the terminal menus, which the browser page replaced.
# A config file may still have them: worth a note, but not "unknown key".
_RETIRED = {
    ("settings", "default_editor"), ("settings", "preview_lines"), ("settings", "enter_opens_preview"),
}


def _matches_type(value: Any, default: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, list):
        if not isinstance(value, list):
            return False
        return not default or all(_matches_type(item, default[0]) for item in value)
    return isinstance(value, type(default))


def _validate(merged: dict, user: dict, source: Path) -> list[str]:
    """Replace values of the wrong type with the default and report them.

    Without this a string where a list belongs is iterated character by
    character, and a non-numeric limit crashes deep inside a worker thread.
    """
    warnings: list[str] = []
    for section, values in user.items():
        if section not in DEFAULT_CONFIG:
            warnings.append(tr("{file}: unknown section '{section}' is ignored.", file=source, section=section))
            continue
        default_section = DEFAULT_CONFIG[section]
        if not _matches_type(values, default_section):
            warnings.append(tr("{file}: '{section}' has the wrong type, using the defaults.",
                               file=source, section=section))
            merged[section] = copy.deepcopy(default_section)
            continue
        if section == "aliases":
            invalid = _invalid_alias_groups(values)
            if invalid:
                warnings.append(tr(
                    "{file}: 'aliases' must be a list of groups such as "
                    "[[\"BTS\", \"Bangtan Boys\"]]; ignoring {groups}.", file=source, groups=", ".join(invalid)))
                merged[section] = [group for group in values if not _invalid_alias_groups([group])]
            continue
        if not isinstance(default_section, dict):
            continue
        for key, value in values.items():
            names = {"file": source, "setting": f"{section}.{key}"}
            if (section, key) in _RETIRED:
                warnings.append(tr("{file}: '{setting}' belonged to the terminal menus, which the browser page "
                                   "replaced; it does nothing now and can be removed.", **names))
            elif key not in default_section:
                warnings.append(tr("{file}: unknown key '{setting}' is ignored.", **names))
            elif not _matches_type(value, default_section[key]):
                expected = type(default_section[key]).__name__
                warnings.append(tr("{file}: '{setting}' should be of type {type}, using the default {default}.",
                                   type=expected, default=repr(default_section[key]), **names))
                merged[section][key] = copy.deepcopy(default_section[key])
            elif (problem := _out_of_range(section, key, value)) is not None:
                # Translators: {problem} is one of "must be at least 1", "must be one of …" and the like.
                warnings.append(tr("{file}: '{setting}' {problem}, using the default {default}.",
                                   problem=problem, default=repr(default_section[key]), **names))
                merged[section][key] = copy.deepcopy(default_section[key])
            elif (section, key) in _CHOICES:
                merged[section][key] = _as_listed(section, key, value)
    return warnings


def _read(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(tr("Configuration file '{file}' is invalid: {error}", file=path, error=exc)) from exc
    if not isinstance(loaded, dict):
        raise ConfigError(tr("Configuration file '{file}' is not a JSON object.", file=path))
    return _strip_comments(loaded)


def load_config(explicit_path: Path | None = None) -> tuple[dict, list[str]]:
    """Return ``(config, warnings)``.

    Defaults are always present; user values are merged on top recursively.
    A file passed explicitly must be usable - running with defaults the user
    did not ask for is worse than stopping - so it raises ConfigError. A broken
    file found on the search paths only produces a warning.
    """
    if explicit_path is not None:
        if not explicit_path.is_file():
            raise ConfigError(tr("Config file not found: {file}", file=explicit_path))
        loaded = _read(explicit_path)
        merged = _deep_merge(DEFAULT_CONFIG, loaded)
        warnings = _validate(merged, loaded, explicit_path)
        merged["_source"] = str(explicit_path)
        return merged, warnings

    warnings: list[str] = []
    for path in config_search_paths():
        if not path.is_file():
            continue
        try:
            loaded = _read(path)
        except ConfigError as exc:
            warnings.append(tr("{problem} Using the defaults.", problem=exc))
            continue
        merged = _deep_merge(DEFAULT_CONFIG, loaded)
        warnings += _validate(merged, loaded, path)
        merged["_source"] = str(path)
        return merged, warnings

    fallback = copy.deepcopy(DEFAULT_CONFIG)
    fallback["_source"] = "built-in defaults"
    return fallback, warnings


# Populated by the CLI entry point; imported lazily by the other modules.
CONFIG: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
CONFIG["_source"] = "built-in defaults"


def set_config(config: dict) -> None:
    global CONFIG
    CONFIG = config


def get(section: str, key: str, default: Any = None) -> Any:
    """Safe accessor that never raises KeyError on a missing section."""
    section_data = CONFIG.get(section)
    if not isinstance(section_data, dict):
        section_data = DEFAULT_CONFIG.get(section, {})
    if key in section_data:
        return section_data[key]
    return DEFAULT_CONFIG.get(section, {}).get(key, default)


# --- changing settings from the page -----------------------------------------
def user_config_path() -> Path:
    """Where changed settings go: the file in effect, else the first search path."""
    source = CONFIG.get("_source", "")
    if source and source != "built-in defaults":
        return Path(source)
    return config_search_paths()[0]


def setting_problem(section: str, key: str, value: Any) -> str | None:
    """Why *value* cannot be saved for section.key, or None; the same checks
    load_config applies, so a saved value is never thrown out at the next start."""
    default_section = DEFAULT_CONFIG.get(section)
    if not isinstance(default_section, dict) or key not in default_section:
        return tr("is not a setting")
    default = default_section[key]
    if not _matches_type(value, default):
        return tr("should be of type {type}", type=type(default).__name__)
    return _out_of_range(section, key, value)


def save_settings(changes: dict[str, dict[str, Any]], aliases: list | None = None) -> Path:
    """Write *changes* (and the user's *aliases*) to the config file in effect
    and apply them to the running config.

    Only the given keys change: the file's other keys and its '_' comments stay.
    A file that is not valid JSON is never overwritten - it may hold the user's
    work - and the previous version is kept as config.json.bak.
    """
    for section, values in changes.items():
        for key, value in values.items():
            problem = setting_problem(section, key, value)
            if problem:
                raise ConfigError(f"'{section}.{key}' {problem}.")
    if aliases is not None:
        invalid = _invalid_alias_groups(aliases)
        if invalid:
            raise ConfigError(tr("Alias groups must be lists of names; not {groups}.", groups=", ".join(invalid)))

    path = user_config_path()
    raw: dict = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ConfigError(tr("'{file}' cannot be read, so it is not overwritten: {error}", file=path, error=exc)) from exc
        if not isinstance(raw, dict):
            raise ConfigError(tr("'{file}' is not a JSON object, so it is not overwritten.", file=path))
    for section, values in changes.items():
        if not isinstance(raw.get(section), dict):
            raw[section] = {}
        raw[section].update(copy.deepcopy(values))
    if aliases is not None:
        raw["aliases"] = copy.deepcopy(aliases)

    temporary = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps(raw, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if path.is_file():
            path.with_name(path.name + ".bak").write_bytes(path.read_bytes())
        os.replace(temporary, path)
    except OSError as exc:
        raise ConfigError(tr("Could not write '{file}': {error}", file=path, error=exc)) from exc

    for section, values in changes.items():
        CONFIG.setdefault(section, copy.deepcopy(DEFAULT_CONFIG[section])).update(copy.deepcopy(values))
    if aliases is not None:
        CONFIG["aliases"] = copy.deepcopy(aliases)
    CONFIG["_source"] = str(path)
    return path
