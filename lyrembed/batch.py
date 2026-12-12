"""Batch mode (--auto): the confident match for every track, printed as it goes.

It may run from cron, so it never asks anything; everything interactive
happens on the browser page (web.py).
"""

from __future__ import annotations

import time
from pathlib import Path

from . import config, core
from .i18n import tr, trn
from .tagging import MetadataCache
from .ui import StyleUI, error, info, print_banner, success, transient, warn


def open_music_directory(path: Path) -> tuple[Path, list[Path]] | None:
    """The resolved folder and its music files, or None after saying why it
    cannot be used."""
    resolved = path.expanduser().resolve()
    files, problem = core.check_music_directory(resolved)
    if problem is not None:
        (error if problem.severe else warn)(f"\n{problem.message}")
        return None
    return resolved, files


# --- batch mode --------------------------------------------------------------
def _print_steps(steps, tally: core.Tally) -> None:
    """Print a batch or bulk run as it goes and count its outcomes.

    A search shows a status line while it runs: it happens inside the
    generator when the next step is asked for, so that request is what the
    status line wraps.
    """
    steps = iter(steps)
    step = None
    while True:
        try:
            if isinstance(step, core.Searching):
                with transient(f"{step.prefix}: {step.activity}…"):
                    step = next(steps)
            else:
                step = next(steps)
        except StopIteration:
            return
        if isinstance(step, core.Pause):
            if step.limited:
                waiting = tr("{providers} is limiting requests; waiting {seconds} s, then trying again.",
                             providers=", ".join(step.limited), seconds=f"{step.seconds:g}")
                print(f"{StyleUI.GRAY}{step.prefix}: {waiting}{StyleUI.RESET}")
            time.sleep(step.seconds)
        elif isinstance(step, core.Notice):
            warn(step.message)
        elif isinstance(step, core.Outcome):
            tally.add(step)
            for message in step.warnings:
                warn(f"{step.prefix}: {message}")
            line = f"{step.prefix}: {step.message}"
            if step.result == "done":
                success(line)
            elif step.result == "planned":
                print(f"{StyleUI.CYAN}{line}{StyleUI.RESET}")
            elif step.result == "failed":
                error(line)
            elif step.notable:
                warn(line)
            else:
                print(f"{StyleUI.GRAY}{line}{StyleUI.RESET}")


def run_batch(files: list[Path], base_dir: Path, cache: MetadataCache,
              overwrite: bool, dry_run: bool) -> int:
    romanize = bool(config.get("settings", "auto_romanize", False))
    print_banner(trn("Batch mode ({n} file)", "Batch mode ({n} files)", len(files))
                 + (tr(", romanizing") if romanize else "") + (tr(" - dry run") if dry_run else ""))
    backup_root = core.backup_directory() if overwrite and not dry_run else None
    tally = core.Tally()
    _print_steps(core.batch(files, base_dir, cache, overwrite, dry_run, backup_root, romanize), tally)

    print_banner(tr("Batch summary"))
    _print_tally(tr("Applied"), tally)
    if tally.backed_up and backup_root is not None:
        info("  " + tr("Replaced lyrics were backed up to {folder}", folder=backup_root))
    return 1 if tally.failed else 0


def run_isrcs(files: list[Path], cache: MetadataCache, dry_run: bool) -> int:
    """--auto --isrc: the ISRCs MusicBrainz knows, into tracks that have none."""
    print_banner(trn("Adding ISRCs from MusicBrainz ({n} file)", "Adding ISRCs from MusicBrainz ({n} files)",
                     len(files)) + (tr(" - dry run") if dry_run else ""))
    tally = core.Tally()
    outcomes: list[core.Outcome] = []

    def kept(steps):
        for step in steps:
            if isinstance(step, core.Outcome):
                outcomes.append(step)
            yield step

    _print_steps(kept(core.isrcs(files, cache, dry_run)), tally)
    check, without = core.isrc_review(outcomes, cache)
    if check:
        _print_review(tr("To check in MusicBrainz Picard"), check)
    if without:
        _print_review(tr("On MusicBrainz without an ISRC (it could be added there)"), without, brief=True)

    print_banner(tr("Summary"))
    _print_tally(tr("Would add") if dry_run else tr("Added"), tally)
    return 1 if tally.failed else 0


def _print_tally(done: str, tally: core.Tally) -> None:
    print(f"  {StyleUI.GREEN}{done}: {tally.done}{StyleUI.RESET}   "
          f"{StyleUI.YELLOW}{tr('Skipped')}: {tally.skipped}{StyleUI.RESET}   "
          f"{StyleUI.RED}{tr('Failed')}: {tally.failed}{StyleUI.RESET}")


def _print_review(title: str, albums: list[core.ReviewAlbum], brief: bool = False) -> None:
    """Albums by folder, with their tracks and why: full paths, to open in
    Picard. *brief* lists the folders only."""
    tracks = sum(len(album.items) for album in albums)
    print_banner(f"{title}: " + tr("{tracks} on {albums}", tracks=trn("{n} track", "{n} tracks", tracks),
                                   albums=trn("{n} album", "{n} albums", len(albums))))
    for album in albums:
        name = " - ".join(x for x in (album.artist, album.album) if x) or album.folder.name
        print(f"  {StyleUI.BOLD}{name}{StyleUI.RESET} ({len(album.items)})  {StyleUI.GRAY}{album.folder}{StyleUI.RESET}")
        if brief:
            continue
        if album.reason:
            print(f"    {album.reason}")
        else:
            for meta, outcome in album.items:
                print(f"    {meta.title or meta.path.name}: {outcome.reason}")
