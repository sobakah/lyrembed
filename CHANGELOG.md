# Changelog

All notable changes to lyrembed are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [1.4.0] — 2026-12-12

### Added

- **lyrembed speaks German**: the page, the login page of server mode, the messages in the terminal
  and the app-menu entry (run `lyrembed --install` again to update the entry). It follows the
  system's language, in server mode each browser's.
- **The setting Language** (`language`) chooses English or German instead; the page changes at once.
- The network API's messages come in the language a request names in `Accept-Language`, else in
  English; those about a wrongly made request are always in English. `romanize --stdio` and D-Bus
  answer in English as before.

### Changed

- A decimal number in the settings may be written with a comma when the page isn't in English.
- Clearer messages about folders that are missing or hold too many files.

### Fixed

- The steps in the header no longer lie under **Import a CD** and **Bulk actions** in windows less
  than about 1150 px wide.
- The settings page shows the choice in effect when the config file writes it with capitals, such
  as `"Below"` for the romanization layout.
- Notices about a provider that limits requests no longer mention a key of the former terminal
  menus.

## [1.3.0] — 2026-12-06

### Added

- **Cantonese romanization in Jyutping** (with the optional package `ToJyutping`, part of
  `lyrembed[all]`): lyrics written in colloquial Cantonese (`嘅`, `咗`, `喺`, `佢`, …) are
  recognised and come out as `keoi5 dei6 hai2 dou6` instead of Mandarin Pīnyīn. For songs in
  standard written Chinese, pick **Cantonese** under **Romanize…**; programs such as Jewelcase
  can send the hint `yue` to `romanize --stdio`, D-Bus `Romanize` and `/api/v1/romanize`.

### Fixed

- Romanized lines no longer keep vowel signs and other combining marks of the original script
  (Hindi, Tamil, Arabic, Hebrew and others): `मैं तुमसे प्यार` becomes `maim tumse pyar`, not
  `mैं tुmsे p्yार`. Kana with a separate voicing mark are read correctly.
- Thai, Lao, Khmer and Burmese lyrics are left as written, with the reason, instead of being
  turned into unreadable letter-by-letter Latin.

## [1.2.0] — 2026-12-02

### Added

- **Server mode** (`--listen ADDRESS:PORT`): the page for the other devices at home, for example
  from a container on a NAS that holds your music. Always behind a login: a reverse proxy's
  (`LYREMBED_PROXY_KEY_FILE`) or lyrembed's own password (`LYREMBED_PASSWORD_FILE`). The page only
  opens folders inside `--root`, answers only the names given with `--allow-host`, and goes on
  when its tab closes; Quit, the update check, *Open in Picard* and *Import a CD* are left out.
  Each visit gets a page of its own, so two devices don't share one folder.
- **The network API** (`/api/v1/`) in server mode, for programs on other computers such as
  cdport and Jewelcase: the D-Bus interface's calls over HTTP (information, artist aliases,
  romanizing, a page on a folder with a way back, which the program can also end, runs of
  `--auto` with their progress and result), each program with a key of its own from
  `LYREMBED_API_KEYS_FILE`.

### Changed

- On a narrow screen such as a phone, the track list's number column is only as wide as the
  number, and its cells sit closer together.

## [1.1.0] — 2026-11-22

### Added

- **ISRCs from MusicBrainz:** the bulk action *Add missing ISRCs from MusicBrainz* and
  `--auto --isrc` add the ISRCs of each track's recording, so Jewelcase can match streaming songs
  to your files. Albums tagged by MusicBrainz Picard are found by their ID, others by a search for
  the album that only counts when every track fits. A dry run shows what would be added and which
  release was found; an ISRC a track already has is kept. At the end it lists the albums to check
  in MusicBrainz Picard, with a button on the page that opens them there.

## [1.0.2] — 2026-11-19

### Added

- **`--install`** writes the app menu entry and the D-Bus service in one go, **`--uninstall`**
  removes both again (before `pipx uninstall lyrembed`).

### Fixed

- A page or lyrics search started over D-Bus just as the idle service was ending could no longer
  be shown or stopped.
- While the D-Bus service waited for its runs after Ctrl+C, calls to it waited for their
  timeout; they now start a new service.

## [1.0.1] — 2026-11-14

### Added

- **Fedora Silverblue, Bluefin and other image-based systems:** lyrembed runs on the host with
  pipx, or in a toolbox or distrobox, whose app menu entry and D-Bus service start it in the
  container; from there the page opens in the host's browser. The README has a section for
  these systems.

## [1.0.0] — 2026-11-11

The first release. lyrembed finds synchronized and plain lyrics for an album, checks that they
belong to the track, romanizes Korean, Japanese and Chinese lyrics, and embeds them into FLAC, MP3,
OGG Vorbis, Opus and M4A files. You work on a page in your browser that only your own computer can
reach; `--auto` tags a whole folder in the terminal without asking.

### Features

- **A page in your browser.** The folder's tracks with their covers and lyrics status, search
  results next to a preview, an editor, bulk actions and every setting. It runs on `127.0.0.1`
  only, opens only with the secret address lyrembed prints, and loads nothing from the internet.
- **Several lyrics providers.** LRCLIB (its exact lookup by title, artist, album and length, and
  its search), NetEase Cloud Music and QQ Music are asked in parallel; Megalobiz, the artist's
  aliases and the optional `syncedlyrics` engine follow only when that finds no synced lyrics that
  fit. Rate limits and providers that pad their answers with unrelated songs are reported.
- **Only results that fit the track.** The artist must match (aliases included), and the title
  too, or the length for a title in another language. Synced lyrics rank first, and the result
  batch mode would pick is marked **Best match**; the rest sits behind a click.
- **Instrumental tracks are recognised** by version notes in the title (`(Inst.)`, `(Off Vocal)`,
  `伴奏` …), the language tag `zxx`, the providers' instrumental flags and, optionally, MusicBrainz;
  batch mode and the bulk fetch skip them.
- **An editor that plays the track** and lights up the current line: shift all lines, start a
  line at the current position (which also turns plain lyrics into synced ones), switch between
  search results while the song keeps playing, romanize, or edit the text. Apple Lossless tracks
  play through a temporary FLAC copy made with ffmpeg.
- **Romanization** of Korean (Revised Romanization), Japanese (Hepburn), Chinese (Pinyin with
  tones) and any other script, preserving timestamps. Lyrics that mix scripts are converted per
  run in one pass, Latin text is never touched, and no character is lost. Replace each line or
  keep it with the romanized line below; **Romanize when saving** does it without the editor.
- **Batch mode.** `lyrembed DIR --auto` tags every track with a confident match, also from cron:
  `--dry-run` reports without writing, `--overwrite` backs up the lyrics it replaces, `--romanize`
  romanizes what it embeds. It never prompts and ends with a clear exit code.
- **Bulk actions on the page**: fetch lyrics automatically, romanize embedded lyrics, extract them
  to `.lrc` files, or delete them, for a chosen set of tracks, with each track's result as it
  comes. Lyrics and `.lrc` files they replace are backed up first.
- **Tagging** of FLAC, OGG Vorbis and Opus (`LYRICS`), MP3 (`USLT`, synced `SYLT` read and
  replaced) and M4A (`©lyr`), optionally with a `.lrc` file next to each track. Covers are only
  read.
- **Settings and artist aliases on the page**, checked before saving and written key by key into
  the config file, which keeps its other keys and comments. About 200 built-in alias groups
  (K-pop, Japanese and Chinese artists, spellings with and without diacritics) can be extended.
- **Import a CD** with [cdport](https://github.com/sobakah/cdport) from the page: cdport rips and
  tags the disc in the same tab and brings it back with the new album open.
- **For other programs**: `lyrembed romanize --stdio` romanizes lyrics for display, a D-Bus
  interface (`io.github.sobakah.lyrembed1`) lets a player such as
  [Jewelcase](https://github.com/sobakah/jewelcase) romanize, open pages and fetch lyrics, also
  from a Flatpak, and `--return-url` sends the tab back to the page that opened lyrembed.
- **Updates from the page**: lyrembed looks for a newer release when its page starts, installs it
  with pipx and restarts on the same address.
- **An app-menu entry** with `lyrembed --install-desktop-entry` (Linux and BSD desktops).
- **Installing**: `pipx install "lyrembed[all] @ git+https://github.com/sobakah/lyrembed.git"`;
  Python 3.10 or newer, ffmpeg optional for Apple Lossless.

[Unreleased]: https://github.com/sobakah/lyrembed/compare/1.2.0...HEAD
[1.2.0]: https://github.com/sobakah/lyrembed/compare/1.1.0...1.2.0
[1.1.0]: https://github.com/sobakah/lyrembed/compare/1.0.2...1.1.0
[1.0.2]: https://github.com/sobakah/lyrembed/compare/1.0.1...1.0.2
[1.0.1]: https://github.com/sobakah/lyrembed/compare/1.0.0...1.0.1
[1.0.0]: https://github.com/sobakah/lyrembed/releases/tag/1.0.0
