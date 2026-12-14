# lyrembed – notes for Claude Code

lyrembed searches, checks, romanizes and embeds synchronized (`.lrc`) and plain lyrics into FLAC,
MP3, OGG Vorbis, Opus and M4A files. The owner works on a page in the browser, served by lyrembed
itself on 127.0.0.1; batch mode (`--auto`) runs in the terminal. In English and German. Python
3.10+, no web framework, no build step for the page (Preact and htm, copied in). User docs:
`README.md`, `docs/SERVER.md`, `docs/INTERFACES.md`; there is no design document. lyrembed owns the
family's shared page look (`static/base.css`, `static/icons.js`): its rules are under Conventions
below, and the other repositories point here.

## The program family

<!-- This section is the same in all seven repositories. Change it in all of them or none. -->

Seven programs by the same owner, each in its own private repository `sobakah/<name>` with its own
CLAUDE.md. Other sessions work in the other repositories: change one only when the owner asks.

| Program | What it does | Works with |
|---|---|---|
| picktag | Tags and searches pictures, videos and documents (GTK 4, libadwaita) | reads keepbest's and media-optimizer's file journals; starts keepbest for *Find Duplicates* |
| keepbest | Finds duplicate pictures and videos and keeps the best copy (page in the browser) | hands its tab to media-optimizer; writes a file journal; D-Bus service for picktag |
| media-optimizer | Converts pictures, GIFs and videos to smaller formats (page in the browser) | started from keepbest; writes a file journal |
| cdport | Rips CDs, tags them and adds covers and lyrics (page in the browser) | starts lyrembed; D-Bus service for Jewelcase |
| lyrembed | Finds lyrics, embeds them in music files, romanizes them (page in the browser) | started from cdport; D-Bus service for Jewelcase |
| Jewelcase | A GNOME music player for an album library, with Spotify (GTK 4, libadwaita) | uses cdport and lyrembed; changes music files only when permitted (its pull from a NAS) |
| Jewelcase Mobile | Jewelcase's idea on Android: Spotify playlists played from your own files, synced lyrics (Compose, Material 3) | code copied from Jewelcase; changes music files only when permitted (its pull from a NAS) |

The file journal format is specified in picktag's `docs/JOURNAL_SPEC.md`. The programs with a page
share its look (libadwaita's design language): `static/base.css` and `static/icons.js` are
lyrembed's, copied unchanged into cdport, keepbest and media-optimizer; change them in lyrembed and
copy them back. Setup details of the owner's machine are in `CLAUDE.local.md` (not in git).

On image-based systems (Fedora Silverblue, Bluefin) the programs run on the host where the image
has what they need (pipx from its zipapp, or layered with `rpm-ostree`); cdport runs in a toolbox,
where cyanrip can be built, and Jewelcase comes as a Flatpak bundle on its releases. In a toolbox
or distrobox, what the host starts (app-menu entry, D-Bus service) enters the container, and what
a program opens in other apps (browser, Flatpaks, file manager) leaves it: `container.py`,
lyrembed's, copied unchanged into cdport, keepbest and media-optimizer; picktag's
`core/desktop.py`. The suites of the four make no container unless a test asks (an autouse
fixture), so they run alike in a toolbox. Each desktop program's README has a section *Fedora
Silverblue, Bluefin and other image-based systems* under its installation.

### Working rules

- **Commits**: commit finished work once its tests pass, locally, on the default branch;
  experiments stay uncommitted. **Push, tags and releases only when the owner says so**; a request
  to release includes commit, tag and push. Pushed history is never rewritten; a mistake in a
  release is fixed with a new version.
- **Commit messages**: English; a subject of at most 72 characters saying what changed; a body
  wrapped at 72 saying why and what was verified. Written directly, no draft files.
  How commits are cut, and how long a body is: [docs/COMMITS.md](docs/COMMITS.md); read it before
  committing.
- **Before pushing**, check the diff for personal data: the owner's name, home paths, file and
  folder names or contents from the owner's libraries, details of the owner's machine. Those
  belong in `CLAUDE.local.md`.
- **Verify, don't assert.** Run the code before saying something works; say what was tested and
  what wasn't. Outside reviews have been wrong before: check each claim.
- **Every bug fix comes with a test that fails without it.**
- **Tests never touch the owner's data** (libraries, music, settings, journals, the trash), the
  network or real hardware; they use temporary folders and generated media.
- **Ask first** before installing system packages, deleting or overwriting the owner's files, or
  changing a default the owner chose.
- Stop processes by PID, never with `pkill -f`. Commands for the owner to paste are written for
  fish; examples in the docs use bash.

### Versions and releases

- Versions have three parts and tags no `v` (`1.2.0`). New features raise the minor version. A
  release of a few changes that fix bugs is a patch, also when a fix changes behaviour. The
  version lives in one place (see Releasing below).
- Every user-visible change goes under `## [Unreleased]` at the top of `CHANGELOG.md` when it is
  committed. Don't propose a release after every change: say what is waiting and suggest one when
  a feature or a few fixes have gathered.
- A release: the version raised, `## [Unreleased]` becomes `## [X.Y.Z] — YYYY-MM-DD`, the full test
  suite passes, one commit `<program> X.Y.Z: <what it brings>`, an annotated tag
  `git tag -a X.Y.Z -m "<program> X.Y.Z"`, push of the branch and the tag, then a GitHub release
  titled `<program> X.Y.Z` whose notes are that version's CHANGELOG section.
- Installed copies look for newer releases by their tags, so a tag above the current version must
  never exist. Pre-releases below 1.0.0 on GitHub are an archive; they are not mentioned in the
  repository.

### Documentation

- `README.md` is for people using the program: what it does, installing, using it, settings,
  working with the other programs, limits. Current state only.
- `CHANGELOG.md` follows Keep a Changelog, newest first: `### Added`, `### Changed`, `### Fixed`,
  bullets in the user's terms (a bold lead-in for the important ones), no internal reasons, no
  commit hashes.
- `CLAUDE.md` is for Claude sessions: the same section order in every repository. Keep a reason
  only where it stops a session from undoing a decision.
- Update README and CHANGELOG in the commit that changes the behaviour.
- Before changing or reworking a document, read [docs/DOCUMENTATION.md](docs/DOCUMENTATION.md):
  what belongs where, length, how to check each claim against the program.

### Wording

British spelling (colour, behaviour, analyse); names of code, GTK, GNOME and Android stay as they
are. Program names are written as above (lower case, except Jewelcase and Jewelcase Mobile).
Terms used in all seven:

| Use | Not |
|---|---|
| folder | directory (except in code and option names) |
| the page (the program's page in the browser) | web UI, frontend, site |
| settings | options, preferences (except GNOME's *Preferences* window in the GTK apps) |
| dry run (`--dry-run`) | simulation, test run |
| the trash; *move to the trash* | recycle bin, wastebin |
| the owner (in CLAUDE.md) | the user, the maintainer, a name |
| you (in README) | the user |
| Enter, Esc, Ctrl+C | ENTER, Return, ^C |

## Layout

```
run.py                   Launcher for checkouts (thin wrapper)
lyrembed/
  cli.py                 Argument parsing, config loading, start-up, romanize --stdio
  core.py                Scanning, saving, backups, batch, bulk and ISRC runs; no output, no prompts
  web.py                 The page's HTTP server and JSON API, server mode's pages, the network API
  batch.py               Batch mode (--auto): prints core's steps in the terminal
  providers.py           LRCLIB, NetEase, QQ Music, Megalobiz, syncedlyrics, ranking, search cache,
                         MusicBrainz (instrumental check, a release's ISRCs)
  tagging.py             Metadata and cover reading, writing, mtime-keyed cache
  text.py                Tag cleaning, artist matching, script handling, romanization
  i18n.py                Languages: chooses one, reads translations/*.po, tr() and trn()
  ui.py                  Terminal colours, messages and the status line
  config.py              Version, defaults, setting names and explanations, config merging
  selfupdate.py          A newer lyrembed: release tags via git, the pipx command, the restart
  desktop.py             The app-menu entry (freedesktop.org), written on request
  dbus_service.py        The D-Bus interface (--dbus) and its service file
  container.py           Toolbox and distrobox (see the family block)
  servermode.py          Server mode: options, proxy key or password login, Host and Origin, root
  aliases.json           Built-in artist alias groups (package data)
  translations/de.po     The German texts (package data)
  static/                The page: index.html, app.js, style.css, lrc.js (the editor's LRC logic),
                         i18n.js (tr() for the page), login.html and login.js, base.css and
                         icons.js (the family's look), icon.svg, logo.svg, vendor/preact-htm.js
tools/translations.py    Keeps translations/*.po in step with the source and checks them
config.example.json      Generated from config.py (see Conventions)
docs/                    SERVER.md, INTERFACES.md (both for users), DOCUMENTATION.md (how to write),
                         COMMITS.md (how to write commits)
tests/                   test_lyrembed.py; *.test.mjs (run by the pytest suite when node exists)
```

`i18n.py`, `i18n.js`, `servermode.py` and `container.py` know nothing of lyrembed: they are, or are
to be, copied unchanged into cdport, keepbest and media-optimizer. What is lyrembed's goes elsewhere.

## Commands

```bash
pip install -e ".[all,dev]"     # all optional backends plus pytest/pyflakes
python -m pytest -q             # under 20 s; tests of missing optional packages or programs skip
python -m pyflakes lyrembed/ tests/ run.py tools/
python tools/translations.py    # new and changed texts into translations/*.po, to translate there
python run.py ~/Music/Album --no-browser         # the page; prints its address
python run.py ~/Music/Album --auto --dry-run --color never
python -c "from pathlib import Path; from lyrembed import config; config.write_example(Path('config.example.json'))"
```

Always run both pytest and pyflakes before finishing a change.

## Rules that must not break

Most of these were found by debugging against real data; reverting one brings back a bug that is
hard to spot.

**Romanization**

- **Route every pykakasi conversion through `text._romanize_japanese`.** pykakasi deletes
  characters it cannot read, sometimes the next one too, and leaves them out of its token list
  (`区别` → `ku`). Test partial loss, not just total loss.
- **Han evidence comes from codecs, not hand-kept lists** (`_charset_evidence`: GB2312, CP950,
  EUC-JP). CP950, because plain Big5 lacks `裏` and Big5-HKSCS has `駅`; pypinyin is no source, it
  reads shinjitai.
- Japanese-only evidence counts only when the text has Kana (`trust_ja`). An unreadable Han
  character is Chinese evidence only without Kana: pykakasi lacks 17 JIS X 0208 kanji.
- A line of shared characters alone (`約束`) says nothing: `_asian_languages` lets the rest decide.
- **Cantonese is the one hand-kept list** (`_CANTONESE_CHARS`): only characters Mandarin never
  writes; its comment names those left out. Two occurrences make lyrics Cantonese and outweigh the
  hint `zh`. Absence proves nothing: most Cantopop is standard written Chinese. Jyutping is the
  owner's choice; Yale was not wanted.
- Jewelcase Mobile copies that list and the threshold (`rust/src/cjk.rs`): a change here is one
  there.
- **Romanization works on script runs, never whole lines**: a second backend destroys the first's
  output. Adjacent runs with the same target are merged first (`見` reads `ken`, `見つけた`
  `mitsuketa`). Route new paths through `_plan_runs`.
- **Non-letters are `KEEP`**: test `isalpha()`, not `isascii()`. `ー` counts as Kana only next to
  Kana. Combining marks take their letter's class, or they stay in the Latin text (`p्yाr`).
- **Thai, Lao, Khmer and Burmese stay as written** (`_UNROMANIZED_SCRIPTS`): no word spaces, vowels
  written before their consonant, so anyascii gives nonsense (`เธอ` → `etho`).
- **Latin vs. original is counted per lyric line**, not per letter: one Hangul or Han character is
  a syllable. `MIXED` means two Asian scripts, not Asian plus English.
- **Credit lines are skipped by the whitelist `_CREDIT_LABELS`**, not by a colon: a lyric line may
  contain one.
- **`romanize --stdio` and D-Bus `Romanize` are Jewelcase's interface**; they stay compatible and
  give the same answers:
  - Jewelcase looks for `--stdio` and `"yue"`, quoted, in `lyrembed romanize --help`, and keeps one
    process running: one flushed answer per line, the JSON shape unchanged.
  - Both use the built-in settings, not the owner's file, and the layout "below".
  - `han_hint` settles undecided Han runs only, as Kana would: `我爱你` must not come out in Rōmaji.
  - `yue` in `Romanizes` is how a caller learns the hint is understood, so the interface version
    stays 1.

**Searching**

- **Results must fit the track; there is no fallback to everything.** Only a missing title matches
  any. A record without an artist is listed but never embedded unattended (`pick_automatic`). The
  rest goes to `SearchReport.unrelated`.
- For an instrumental track neither length nor LRCLIB's `/get` vouches for a result. Instrumental
  flags count only on a record of the searched track.
- **Keep the request count low, NetEase above all**: one search after another, lyrics for at most
  `_NETEASE_LYRIC_FETCHES` songs, aliases in a second round only when the first finds no synced
  lyrics that fit. QQ Music follows the same rules.
- Filler and refusals are reported as provider notices, never dropped.
- The syncedlyrics engine runs in the second round, never with its own LRCLIB and NetEase sources.
- **LRCLIB 429**: not in the session's retry list. At most `_LRCLIB_PARALLEL` requests at once, and
  batch mode's full search reuses the quick `/get` result (`after_quick`). A refusal stops the
  track's queued queries and later rounds. Batch mode waits a refusal out even when another
  provider found lyrics.
- **Megalobiz** is skipped after a 429 until `Retry-After` and never put into `rate_limited`, or a
  batch run would wait for a daily limit. Its terms ask to link the lyric's page (`Candidate.url`).
- **Provider threads are daemons** (`_DaemonPool`): a ThreadPoolExecutor's are joined at exit, and
  syncedlyrics has no timeout.
- **Results are merged across concurrent responses**: `/get` and `/search` return the same record,
  so `exact` is merged, not taken from whichever finished first.

**ISRCs** (`core.isrcs`)

- **The tag names are Picard's**, because Jewelcase and Jewelcase Mobile match Spotify songs by
  them: `ISRC`, `TSRC`, `----:com.apple.iTunes:ISRC`. All of a recording's ISRCs are written;
  ID3v2.3 gets only the first (mutagen would join them with `/`).
- **An ISRC a file has is never replaced**: `tagging.write_isrcs` reads the file afresh and
  refuses. The iTunes `xid ` atom and `TXXX:ISRC` count as one.
- **A wrong ISRC is worse than none.** The recording ID decides; disc and track number only when
  the title agrees. A track number is the position on the disc or the number printed on the
  release (cyanrip numbers disc 2 on from disc 1).
- **A release found by searching counts only when every run track of the album fits it**: number,
  length and title; a translated title only while more than half of the album fits by title. The
  notice names the release: the dry run is how it is checked.
- MusicBrainz IDs are taken out of the tag's value (some rips carry `MUSICBRAINZ_ALBUMID=<id>`)
  and checked as a UUID. A release group's ID, which answers 404 as a release, searches by `rgid:`.
- **MusicBrainz's 503s are waited out by the run** (`Pause` steps, so Stop ends them), not by the
  session: urllib3's quick retries counted against the limit, which is per address and shared with
  Picard. One request a second, shared with the instrumental check.
- **Open in Picard** takes track numbers, never paths.

**Program structure**

- **Never index `CONFIG["section"]` directly**: `config.get(section, key, default)`. Merging is
  recursive and deep-copies.
- **`core` never prints, prompts or sleeps.** Problems come back as values. Batch and bulk runs are
  generators of steps; waiting is the caller's job (`Pause`), so Stop on the page can end it.
- **Batch mode never prompts** (cron). Without `--auto` an unusable folder is no error: the page
  opens with the picker.
- **`cli.main` decides the exit code in one place.** Programs that start `lyrembed DIR` wait for
  it, so the page must end the process: Quit, closing the tab, or Ctrl+C.
- **The launcher must not be named `lyrembed.py`**: it would import itself.
- **Settings are written key by key** (`config.save_settings`): other keys and `_` comments stay,
  the previous file becomes `config.json.bak`, invalid JSON is never overwritten. `api.user_agent`
  is not offered: a saved copy would freeze the version.
- Retired settings get a note, not "unknown key" (`config._RETIRED`).

**Languages**

- **Every text a person reads stands in English in `tr()` or `trn()`**, in Python and on the page:
  a whole sentence with `{names}`, whose values may be a piece of `html` on the page. Constants read
  before a language is chosen are wrapped in `mark()` and go through `tr()` where they are used.
- **A commit that adds or changes a text also has its German.** `tools/translations.py` puts the
  texts into the catalogues and names what is missing; the test suite fails while anything is.
- A new language is `tools/translations.py --new CODE NAME` and its translations, nothing else.
- **What programs read stays English**: D-Bus, `romanize --stdio`, `--help`, the "lyrembed is
  running at" line, log messages, the network API's answers to a wrongly made request.
  `cli.main` chooses a language only after those. So do server mode's set-up errors
  (`servermode.SetupError`): they name options, as `--help` does, and `servermode.py` is copied to
  programs without an `i18n.py`.
- **Code never compares translated words**: reasons carry fields for that
  (`core.Unromanized.missing`, `.unneeded`).
- **`i18n.js` falls back to English without a catalogue**: after an update the old server still
  runs and serves the new `static/` unprocessed; throwing there left the page blank.
- The server answers each request in its own language (a context variable). A thread started for a
  request needs `i18n.bound`.
- German is worded like Jewelcase's; the head of `de.po` lists the words used.

**The page and its server**

- **The web server answers only its own page**: 127.0.0.1 only; the address's token becomes an
  HttpOnly, SameSite=Strict cookie; `Host` is checked (DNS rebinding); POSTs need the page's
  `Origin` and JSON; the page has a CSP. Lyrics are rendered as text, never as markup.
- **The token cookie's name carries the port**: cookies belong to a host, and a second lyrembed
  (cdport starts one) overwrote the first one's.
- **Timing**: `/api/quit` stops only after its reply is written. The page counts as gone 10 s after
  a `closing` beacon (a reload sends it too) or after 90 s without a ping (Chrome runs a hidden
  tab's timers once a minute).
- **What shows after the server stopped is in the page from the start**, or its icon is requested
  from a server that is gone.
- **The editor's text is the one source of truth**: `lrc.js` parses it on every change. The timing
  shift stays separate until saved. A positive `[offset:]` shows lyrics earlier; `applyShift` folds
  it in and drops it. Stamping a line moves the lines below that share its timestamp.
- Lyrics get LF line ends where they enter (`text.unix_newlines`).
- **Audio needs byte ranges, and ALAC a copy**: browsers refuse it, so `WebSession.audio` converts
  it once per file version, outside `self.lock`.
- **Covers are judged by their bytes** (`tagging.image_type`): tags name wrong types, and an SVG
  could carry script.
- **Bulk runs record every step before stopping**: an `Outcome` arrives after its file was written,
  so `web.Job` records it first and only then checks the stop flag.
- **Updates** (cdport has a copy of `selfupdate`): never in batch mode or with `--return-url`, and
  git never prompts. pipx replaces `static/` under the running server, so the page offers the
  restart at once. It keeps port and token (`LYREMBED_RESTART`, removed from the environment at
  once: a cdport started later must not see it).
- **The app-menu entry starts the lyrembed that wrote it** (`desktop.launch_command`). `Exec`
  arguments follow the spec's two escaping layers.

**Server mode** (`web.serve_network`, `web.Pages`; for users: `docs/SERVER.md`)

- **Without `--listen` nothing changes**: every rule above about the local page stays.
- **Every request is checked in this order**: `Host`, then the proxy's key (static files included)
  or the login's cookie, then `Origin` on POSTs. Only `_LOGIN_FILES` and `/api/login` come before
  the login.
- Server mode's settings come from the command line and the environment, never from the config file
  the page edits.
- **Paths from the page go through `WebSession._inside`**: resolved, symlinks followed, refused
  outside `--root`. Tracks that link out of it are dropped.
- **The desktop's actions are refused, not only hidden** (`_DESKTOP_ONLY`), and the page never ends
  the process. **Done** ends only its page.
- **No two runs on overlapping folders**: page and API runs are checked and started under
  `Pages.lock`.
- **The network API** takes a program key, never a cookie; the page takes no key. Its calls mirror
  D-Bus's; a breaking change gets `/api/v2` beside it.

**cdport**

- **`--return-url` takes local addresses only** (`cli.local_page`), so lyrembed can't be used to
  send a tab elsewhere.
- **Keep the wording "lyrembed is running at <url>"** (`web.RUNNING_LINE`): cdport and the D-Bus
  service find the page by it. It is flushed, or it stays buffered behind a pipe.
- **Import a CD** (`web.Import`) reads cdport's output to the end for "cdport finished: <folder>":
  `importing` stays true until then, not until the process is gone, or the last line is missed.
  While cdport runs, the page does not count as gone. Not offered with `--return-url` (no loop).

**D-Bus** (`dbus_service`; for users: `docs/INTERFACES.md`)

- A change that breaks callers gets a `lyrembed2` interface beside `lyrembed1`. Declare a call once,
  in `INTROSPECTION`.
- **No way out of a sandbox**: no call runs a command. The page's address never goes over the bus,
  also not in `Runs`: its token opens the whole API, and a Flatpak shares the host's 127.0.0.1.
  `FetchLyrics` works only inside the music folder, never the home-folder fallback.
- A page run gets `--color never`, or escape codes hide its address from `_PAGE`.
- `Stop` sends SIGINT once per run, and a run that ends is always signalled. The service never ends
  while runs go on: under dbus-broker it is a systemd unit whose end kills its cgroup.
- Idle, the loop sends `ReleaseName` and ends only once that is answered and nothing came
  meanwhile, or a call routed here just before would go unanswered. A run started meanwhile takes
  the name back. When the loop ends with runs going, `_let_go` releases the name first.
- Anything but a `ServiceError` is answered with `org.freedesktop.DBus.Error.Failed`, traceback on
  stderr.
- `--install-dbus-service` asks the bus to `ReloadConfig`; dbus-broker needs it.

## Conventions

- **Errors are reported, never swallowed.** No bare `except: pass`. File operations raise
  `TaggingError`; provider failures go into `SearchReport.add_error`.
- **Write lyrics with `core.write_lyrics`**: it reports a failed sidecar as a warning instead of
  ending the session.
- **Optional dependencies stay optional**: a missing package disables exactly one feature and says
  so where it is used; never import one at module scope without a guarded fallback. jeepney is a
  dependency, but imported only for D-Bus.
- **All terminal output goes through `ui`.** Everything the owner decides happens on the page,
  never in a prompt.
- **Expensive objects are built once**: the `requests.Session`, the pykakasi converter, regexes.
- **Type hints and docstrings** on public functions; docstrings say why, not what the code shows.
- **Settings**: a new setting needs `config.SETTING_HELP` and `SETTING_NAMES` entries, and
  `config.example.json` regenerated (also after changing a default or a text), or tests fail. The
  README names only the settings most people want.
- **Artist aliases** (`aliases.json`): every name must be unambiguous: not an ordinary word, not
  shared by several artists, not inside another group's name (`Mayday` would join *Mayday Parade*
  with 五月天).

**The family's page look** (the other repositories point here)

- `static/base.css` (tokens, buttons, fields, header bar, steps, status pages, toasts) and
  `static/icons.js` are copied unchanged into cdport, keepbest and media-optimizer, like `vendor/`.
  Change them here, then copy them there, in a session for that repository. What only one page has
  goes in its own `style.css`.
- libadwaita's design language. The header bar is always: program, workflow steps in the middle
  (icons, no numbers), actions. The content is a centred column (`main`, `.narrow`, `.wide`).
- Programs differ by accent (lyrembed blue, cdport teal) and small icon. Accents are a shade darker
  than libadwaita's, which white text is too faint on.
- `icon.svg` is unreadable below about 64 px: small places use `logo.svg`.
- Here the steps navigate (`FLOW` in `app.js`); Bulk actions and Settings lie beside the flow.
- German words are longer: look at a changed layout in German too.
- No build step, nothing loaded from the internet. `vendor/preact-htm.js` is htm's
  `preact/standalone.module.js`, unchanged; to update it, replace the file and the checksum in
  `vendor/LICENSES.txt`, nothing else.

## Testing

- The suite must pass with no optional packages installed: `@pytest.mark.skipif(not
  text.HAS_KAKASI, ...)` or the equivalent.
- **Never hit the network.** Monkeypatch `providers.get_session` and, where useful,
  `providers._lrclib_queries`.
- Tests that save settings use the fixture `config_home`. Tests run in English (`in_english`); one
  about another language sets `LANG` or calls `i18n.use`.
- Audio fixtures: the base64 FLAC in `MINIMAL_FLAC_B64`; no binary files in the repo.
- Prefer asserting the observable result (`"mitsuketayo" in out`) over internal calls.
- The page is covered by API and session tests. Clicking through it is a manual check in headless
  Chrome, outside the repo, with faked providers and generated tracks.
- The private dbus-daemon of `test_dbus_on_a_real_bus_started_by_the_bus` needs
  `<allow eavesdrop="true"/>`, or the client hangs.
- Third-party dictionaries and providers change: run a quick script before claiming a romanization
  or search fix works.

## Releasing

The version lives only in `lyrembed/config.py` (`__version__`); `pyproject.toml` and
`api.user_agent` take it from there. Then follow the release steps in the shared block above.

### The image on the NAS

lyrembed also runs as a container on the owner's NAS (server mode), from the image `lyrembed`. It
is built by the `nas-services` repository, beside this one (its CLAUDE.md and `images/`), and the
NAS doesn't update it by itself. So a release isn't finished with the GitHub release; after it:

```bash
cd ../nas-services
images/build.sh lyrembed   # from the highest release tags of the local checkouts
podman run --rm localhost/lyrembed   # must print the new version
images/push.sh lyrembed    # to the NAS's registry
```

Then tell the owner that the project `nas-services` needs a *Redeploy* in the NAS's Docker app:
that step is the owner's. If the push fails (NAS off, login expired), say so; don't work around
it. Never push an image built from an unreleased `main`, and never to a public registry: it holds
the source. A release that changes server mode's options, environment variables, ports or what the
image must contain also needs a change in `nas-services` (`deploy/compose.yaml`,
`images/lyrembed/`): name it to the owner instead of changing that repository.

## Gotchas

- NetEase: after a burst it answers every search with popular songs (or code -462), which looks
  like "not found". `/api/search/get` answers anonymous clients with filler only; the default is
  `/api/search/pc`.
- QQ Music has no instrumental flag: its lyrics are then the notice
  `此歌曲为没有填词的纯音乐，请您欣赏`.
- LRCLIB rate-limits per client (HTTP 429 via Cloudflare). Megalobiz's public API: 30 requests a
  minute and 1,000 a day per IP.
- The syncedlyrics engine's sources (Musixmatch, Genius) return filler or refuse.
- jeepney: use `receive`/`send` after start-up and wait for `RequestName` by hand:
  `send_and_get_reply` drops every other message, and the call that made the bus start lyrembed can
  come first. An activated service answers on `DBUS_STARTER_ADDRESS`.

## Open items

- D-Bus activation by dbus-broker itself (service file installed, nothing started by hand) is not
  known to have been checked; a private dbus-daemon and a hand-started `--dbus` were.
- **Cantonese without ToJyutping**: lyrics in colloquial Cantonese get no romanization, also with
  the hint `zh`. Whether Pīnyīn should be the fallback is the owner's to decide.
- **Thai** is a nice-to-have, not to be started unasked. What failed on Python 3.15: pythainlp's
  `royin` misspells common words (`สวัสดี` → `swatdi`); `thai2rom_onnx` needs onnxruntime, which
  has no wheels there, and tltk doesn't build. Worth trying: pythainlp's `lookup` with its corpus,
  or the model once onnxruntime supports the Python in use. Romanized Thai can't be searched for
  instead: LRCLIB has practically none.
- The page's Romanize dialog with the Cantonese choices was not clicked through (API tests only).
