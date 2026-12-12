# Interfaces for other programs

Four ways for a program to use lyrembed. They answer in English, with two exceptions: what `lyrembed FOLDER` prints for people is in the system's language, and the network API can be asked for another one.

| Way | For |
|---|---|
| [The command line](#the-command-line) | opening the page on a folder, or running batch mode |
| [romanize --stdio](#romanize---stdio) | romanizing lyrics for display |
| [D-Bus](#d-bus) | both of these, also from inside a Flatpak |
| [The network API](#the-network-api) | a lyrembed in [server mode](SERVER.md) on another computer |

Exit codes are the same everywhere: 0 done or quit, 1 some files failed in batch mode, 2 an unusable folder, config or option, 130 stopped with Ctrl+C.

## The command line

```bash
lyrembed FOLDER --no-browser --return-url http://127.0.0.1:41877/ --return-name cdport
```

- lyrembed prints the line `lyrembed is running at URL`, in English on every system. Open that address in the browser. It holds a secret that opens everything the page can do, so don't store it or pass it on.
- With `--return-url`, **Done – back to NAME** replaces **Quit**. It ends lyrembed and sends the tab back. The address must be on the same computer: `http`, `127.0.0.1` or `localhost`, and a port.
- The process ends when the page is done, so wait for it and then read the album again.
- `lyrembed FOLDER --auto` works without a page and never asks anything.

## romanize --stdio

`lyrembed romanize --stdio` reads one JSON object per line and answers each with one line, until its input ends. It writes nothing and doesn't use the network.

```
→ {"id": 1, "lyrics": "[00:01.00]사랑해요", "han_hint": null}
← {"id": 1, "lyrics": "[00:01.00]사랑해요\n[00:01.00]saranghaeyo", "language": "ko", "reason": ""}
```

- The romanized line always goes below the original, whatever the settings say. Timestamps are kept.
- `lyrics` is `null` when there is nothing to do, and `reason` says why (already Latin, already romanized, a package is missing).
- `language` is `ko`, `ja`, `zh`, `yue`, `mixed`, `any` or `null`.
- A line that isn't a valid request gets an `error`.

`han_hint` says what you know about Chinese characters that several languages share, for example from a language tag:

| Hint | Effect |
|---|---|
| `"ja"` | Characters that nothing in the lyrics decides are read as Japanese |
| `"zh"` | They are read as Chinese |
| `"yue"` | Chinese is read as Cantonese. Colloquial Cantonese is recognised without it |
| `null` | lyrembed decides |

A hint never outweighs evidence in the lyrics. Older versions refuse `"yue"`: check that `lyrembed romanize --help` names it, or that the `GetInfo` or `info` call lists `yue`.

## D-Bus

```bash
lyrembed --install-dbus-service      # or --install, with the app menu entry
```

The session bus then starts lyrembed when a program calls it. Run the command again when lyrembed is installed somewhere else. `--remove-dbus-service` undoes it. A Flatpak needs `--talk-name=io.github.sobakah.lyrembed`.

Bus name `io.github.sobakah.lyrembed`, object `/io/github/sobakah/lyrembed`, interface `io.github.sobakah.lyrembed1`:

| Call | What it does |
|---|---|
| `GetInfo() → a{sv}` | `Version`, `InterfaceVersion` (1), `MusicFolder` (empty when there is none), `RomanizationLayout`, `MaxFileCount`, `Romanizes` (the languages whose packages are installed: `ko`, `ja`, `zh`, `yue`, `any`) |
| `ArtistAliases() → aas` | Groups of names for the same artist, built-in and the user's |
| `Romanize(s lyrics, s han_hint) → (s lyrics, s language, s reason)` | As `romanize --stdio`, with `""` for `null` |
| `OpenPage(s folder) → (s run, b opened)` | Opens the page on a folder in the default browser (`""`: the folder picker). A page already open there is shown again. `opened` is false when no browser could be started |
| `ShowPage(s run) → b` | Opens a page's tab again |
| `FetchLyrics(s folder, a{sv} options) → s run` | Batch mode on a folder inside the music folder. Option `Romanize` (`b`) goes before the setting |
| `Runs() → a(sss)` | What is running: run, kind (`page` or `fetch`), folder |
| `Stop(s run)` | As Ctrl+C: the current track is finished first |
| signal `Finished(s run, i exit_code)` | A run ended |

```bash
gdbus call --session -d io.github.sobakah.lyrembed -o /io/github/sobakah/lyrembed \
  -m io.github.sobakah.lyrembed1.Romanize '[00:01.00]사랑해요' ''
```

- The interface gives a sandboxed program no way out: no call runs a command, the page's address is never handed over, and `FetchLyrics` works only inside the music folder (`XDG_MUSIC_DIR` or `~/Music`).
- A page nobody opens ends after ten minutes. The service ends after five minutes without calls or runs, and the bus starts it again.

## The network API

The same calls over HTTP, from a lyrembed in [server mode](SERVER.md).

Set `LYREMBED_API_KEYS_FILE` to a file with one line per program: a name, a space and a key of at least 16 characters. `#` starts a comment. The file is read again when it changes. Without it there is no API. To make a key:

```bash
head -c 24 /dev/urandom | base64
```

- Every request sends `Authorization: Bearer KEY`, and its body as JSON.
- Behind a proxy that logs in, the proxy has to let `/api/v1/` through without asking for a password, and still add its own key.
- Folders are named relative to `--root` (`"Artist/Album"`, or `""` for the root itself).
- Messages are in English, or in the language `Accept-Language` asks for. Those about a wrongly made request (a missing key, a field of the wrong type) are always in English.

| Call | What it does |
|---|---|
| `GET /api/v1/info` | `version`, `apiVersion` (1), `musicFolder`, `romanizationLayout`, `maxFileCount`, `romanizes` |
| `GET /api/v1/aliases` | `{"groups": [[…], …]}` |
| `POST /api/v1/romanize` | `{"lyrics", "han_hint"}` → `{"lyrics", "language", "reason"}`, as `romanize --stdio` |
| `POST /api/v1/pages` | `{"folder", "returnUrl", "returnName"}`, all optional → `{"page", "url", "folder", "bulkRun", "returnUrl"}`. Open `url` in the browser. A page already open on the folder is returned again |
| `GET /api/v1/pages`, `GET /api/v1/pages/ID` | The open pages, or one. 404 when it's done |
| `POST /api/v1/pages/ID/stop` | Ends a page. Its bulk run finishes the current track |
| `POST /api/v1/runs` | `{"folder", "romanize", "overwrite", "dryRun"}`: batch mode on the folder. With `"isrc": true` it adds missing ISRCs instead, and takes neither `romanize` nor `overwrite` |
| `GET /api/v1/runs`, `GET /api/v1/runs/ID?since=N` | The runs, or one with its rows from row `N` on, and `exitCode` when it has ended. Finished runs stay for 24 hours |
| `POST /api/v1/runs/ID/stop` | As Ctrl+C: the current track is finished first |

```bash
curl -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"folder": "Artist/Album"}' https://nas.local:8443/api/v1/runs
```

- `returnUrl` must be on the caller's computer (`http://127.0.0.1:PORT/…`), or given to lyrembed with `--allow-return`. The page then has **Done – back to NAME**, which ends that page.
- A run is refused with 409 while another works on the same folder, or on one inside the other.
- Changes made on the server may not reach your program's file watcher. Read the album again when its run has ended.
