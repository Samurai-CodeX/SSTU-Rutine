"""Application version and offline release records, shared with the build spec."""
from datetime import date
import json
from pathlib import Path
import re


# Retain the version previously displayed by the application. Update deliberately
# for a release; UI displays and bundle metadata read this single source.
APP_VERSION = "0.1"
DEVELOPER_CREDIT = "Design and Developed by CodeNoir"
HISTORY_FILENAME = "release_history.json"
NO_RELEASE_NOTES = "No release notes available for this version."


def current_year():
    return date.today().year


def footer_text():
    return f"{DEVELOPER_CREDIT}\n© {current_year()} · v{APP_VERSION}"


def _release_order(release):
    # Numeric version ordering avoids putting 1.9 ahead of 1.10. Stable builds
    # follow prereleases of the same version; known dates break equal-version ties.
    match = re.match(r"^(\d+(?:\.\d+)*)(.*)$", release["version"])
    numbers = tuple(int(part) for part in match[1].split(".")) if match else ()
    numbers = numbers + (0,) * max(0, 4 - len(numbers))
    suffix = match[2].split("+")[0] if match else release["version"]
    return numbers, not suffix, release["date"] or ""


def load_release_history(path: Path):
    """Read optional bundled notes without guessing missing releases or dates."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        data = {}
    records = data.get("releases", []) if isinstance(data, dict) else []
    releases = {}
    for record in records if isinstance(records, list) else []:
        if not isinstance(record, dict) or not isinstance(record.get("version"), str):
            continue
        version = record["version"].strip().removeprefix("v")
        if not version or version in releases:
            continue
        released = record.get("date")
        try:
            released = date.fromisoformat(released).isoformat() if isinstance(released, str) else None
        except ValueError:
            released = None
        notes = record.get("notes", [])
        notes = [note.strip() for note in notes if isinstance(note, str) and note.strip()] if isinstance(notes, list) else []
        releases[version] = {"version": version, "date": released, "notes": notes}
    releases.setdefault(APP_VERSION, {"version": APP_VERSION, "date": None, "notes": []})
    return sorted(releases.values(), key=_release_order, reverse=True)
