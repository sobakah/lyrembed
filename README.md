<p align="center"><img src="lyrembed/static/icon.svg" width="112" alt=""></p>

# lyrembed

Finds lyrics for your music files, lets you check them while the song plays, and embeds them. It's made with Korean, Japanese and Chinese music in mind, and romanizes lyrics if you want.

You work on a page in your browser that only your own computer can open. Batch mode does whole folders from the terminal. lyrembed runs on Linux, macOS and Windows, in English and German.

## Features

**Finding lyrics**

- Searches LRCLIB, NetEase and QQ Music, then Megalobiz if none of them has synced lyrics that fit.
- Lists only results that fit the track's artist and title. The best match is marked.
- Knows about 200 artists by their other names (*TXT* is *Tomorrow X Together*). You can add your own.
- Tells you when a track is probably instrumental, and why.

**Checking and editing**

- The editor plays the track and lights up the line being sung.
- Shift all lines, or set the start of one line while you listen. This also turns plain lyrics into synced ones.
- Compare the versions you found while the song keeps playing.

**Romanizing**

- Korean, Japanese, Mandarin (Pīnyīn), Cantonese (Jyutping) and most other scripts.
- Replaces the original lines, or puts the romanized line below each one.

**Whole folders**

- Fetch, romanize, extract or delete lyrics for many tracks at once. Fetching has a dry run.
- Add missing ISRCs from MusicBrainz, so players can match your files to a streaming service's songs.
- Lyrics that a bulk action or batch mode replaces or deletes are backed up first.

**Files**

- FLAC, MP3, OGG Vorbis, Opus and M4A, and `.lrc` files next to them if you want.
- Only tags are written. The audio never changes.

## Install

You need Python 3.10 or newer, git and [pipx](https://pipx.pypa.io/).

```bash
pipx install "lyrembed[all] @ git+https://github.com/sobakah/lyrembed.git"
lyrembed --install      # Linux: app menu entry, and D-Bus service for other programs
```

The page tells you about new versions and installs them when you choose to.

- `[all]` adds the packages for romanization. Without it, lyrembed still finds and embeds lyrics, and says which package a feature needs.
- To listen to Apple Lossless (ALAC) files, you also need `ffmpeg`.
- If fish doesn't find `lyrembed`, run `fish_add_path ~/.local/bin` once.
- To remove it: `lyrembed --uninstall`, then `pipx uninstall lyrembed`.

To run it from a checkout instead, use `pip install -e ".[all]"` in a virtual environment, or start `./run.py`.

### Fedora Silverblue, Bluefin and other image-based systems

lyrembed runs on the host. The image has Python, git and ffmpeg; only pipx is missing, and it installs itself without changing the image:

```bash
curl -LO https://github.com/pypa/pipx/releases/latest/download/pipx.pyz
python3 pipx.pyz install pipx && rm pipx.pyz
~/.local/bin/pipx install "lyrembed[all] @ git+https://github.com/sobakah/lyrembed.git"
```

#### With cdport

cdport runs in a toolbox, because cyanrip has to be built there. For *Import a CD* and cdport's lyrics step:

1. Set up the toolbox as [cdport's README](https://github.com/sobakah/cdport#fedora-silverblue-bluefin-and-other-image-based-systems) says, and leave out its line for lyrembed. The toolbox shares your home folder, and with it the lyrembed installed above.
2. Run `lyrembed --install` inside the toolbox, not on the host. The app menu and the D-Bus service then start lyrembed there, where it finds a cdport that can rip.

- The page still opens in your normal browser.
- The toolbox needs your system's Fedora release, or lyrembed's Python isn't there and lyrembed doesn't start.
- Don't install lyrembed a second time in the toolbox: it would replace the one on the host.

## Use the page

```bash
lyrembed ~/Music/Artist/Album
```

1. Choose a track. If it has no lyrics, the search starts at once.
2. Choose a result. **Check and edit** plays it with the song.
3. Press **Save**, or **Save and go to the next track**.

Nothing is written to a file until you save. **Quit** or closing the tab ends lyrembed.

- **Romanize when saving** converts a result before it's saved. In the editor, **Romanize…** lets you choose the language, which helps when lyrics hold nothing but shared Chinese characters.
- Choose **Cantonese** there for songs written in standard Chinese. Colloquial Cantonese is recognised by itself.
- In the editor, Space plays and pauses, ← and → jump 5 seconds, N starts the chosen line now, and Ctrl+S saves.
- **Bulk actions** work on the tracks you pick, and show the result of each.

## Batch mode

```bash
lyrembed ~/Music/Artist --auto --dry-run     # says what it would do
lyrembed ~/Music/Artist --auto               # embeds every confident match
lyrembed ~/Music/Artist --auto --isrc        # adds missing ISRCs instead
```

Batch mode never asks anything. It embeds lyrics only if they are synced, the artist fits, and the title and length fit or LRCLIB names the exact recording. Tracks that have lyrics are skipped, unless you add `--overwrite`.

A dry run writes nothing. `lyrembed --help` lists every option. The exit code is 0 when all went well, 1 when files failed, 2 when the folder or an option can't be used, and 130 after Ctrl+C.

## ISRCs

An ISRC identifies a recording. lyrembed takes them from MusicBrainz and never replaces one a file already has.

- Albums are found by the MusicBrainz ID that [Picard](https://picard.musicbrainz.org/) writes, otherwise by a search. A release found by searching is used only if every track of the album fits it.
- Do a dry run first. It names each release that was found by searching.
- At the end you see which albums to check, with **Open in Picard** for each.
- MusicBrainz allows one request a second for your whole connection. If it refuses, for example because Picard is busy too, lyrembed waits and tries again.

## Settings

**Settings** on the page explains every setting. The ones you may want first:

| Setting | What it does |
|---|---|
| Language | The system's language, or always English or German |
| Romanization layout | Replace the original lines, or keep them |
| Auto romanize | Batch mode romanizes what it embeds |
| Write sidecar .lrc | Also writes a `.lrc` file next to each track |
| Prefer album artist | Helps when the tags list every member or guest of a song |
| Enable MusicBrainz | Asks MusicBrainz whether a track is instrumental |

The page writes only what you change, to `~/.config/lyrembed/config.json`. [config.example.json](config.example.json) lists every key with its default. `--config FILE` uses another file.

Your own artist names are at the end of the settings page.

## With other programs

- [cdport](https://github.com/sobakah/cdport) rips CDs. **Import a CD** on lyrembed's page opens it, and its lyrics step opens lyrembed.
- [Jewelcase](https://github.com/sobakah/jewelcase), a music player for GNOME, gets lyrics and romanizations from lyrembed.
- Navidrome, Jellyfin, Symfonium, Feishin and foobar2000 show the embedded lyrics.

How a program of your own can use lyrembed, over D-Bus, the command line or the network, is described in [docs/INTERFACES.md](docs/INTERFACES.md).

## Server mode

lyrembed can run on a NAS that holds your music, so you can open its page from your other devices at home. It's always behind a login. [docs/SERVER.md](docs/SERVER.md) explains how to set it up.

### The network API

Programs on other computers use lyrembed in server mode through `/api/v1/`, each with its own key. The calls are in [docs/INTERFACES.md](docs/INTERFACES.md#the-network-api).

## Limits

- Chinese characters that Japanese uses too can't always be told apart. If nothing else in the lyrics decides, they are read as Chinese, unless you choose the language.
- Japanese romanization is approximate: particles may be joined to the word before them, and unusual readings and names can be wrong.
- Thai, Lao, Khmer and Burmese aren't romanized. They have no spaces between words, so converting them letter by letter gives unreadable text.
- NetEase and Megalobiz limit how often you can ask. lyrembed says so when it happens; try again later.
- The optional syncedlyrics source currently finds nothing: Musixmatch and Genius don't answer it usefully.

## License

MIT.
