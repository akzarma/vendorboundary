"""Version 1 input boundary; pure validation functions plus a local JSON reader."""

from __future__ import annotations

import json
import re
from pathlib import Path

MAX_BYTES = 4 * 1024 * 1024
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@/-]{0,127}", re.ASCII)


class InputError(ValueError):
    """The document does not conform to the accepted input schema."""


def read_json(path: str) -> object:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise InputError("duplicate key in JSON object")
            result[key] = value
        return result

    def reject_constant(_):
        raise InputError("non-finite JSON number")

    file = Path(path)
    try:
        if not file.is_file():
            raise InputError("input must be a local regular file")
        with file.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise InputError("input exceeds 4 MiB")
        return json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique,
            parse_constant=reject_constant,
        )
    except InputError:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise InputError("could not read local UTF-8 JSON") from exc


def obj(value, location, required, optional=()):
    if (
        not isinstance(value, dict)
        or not set(required) <= value.keys()
        or not value.keys() <= set(required) | set(optional)
    ):
        raise InputError(f"{location}: expected object with documented keys")
    return value


def version(value, location):
    if type(value) is not int or value != 1:
        raise InputError(f"{location}: expected schema_version 1")


def seq(value, location, *, minimum=0, maximum=10000):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise InputError(f"{location}: expected list with {minimum}..{maximum} entries")
    return value


def ident(value, location):
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise InputError(f"{location}: expected short ASCII identifier")
    return value


def idlist(value, location, *, minimum=0, maximum=128):
    result = [
        ident(item, location)
        for item in seq(value, location, minimum=minimum, maximum=maximum)
    ]
    if len(set(result)) != len(result):
        raise InputError(f"{location}: duplicate identifier")
    return sorted(result)
