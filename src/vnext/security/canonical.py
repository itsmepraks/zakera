"""Canonical encoding shared by authenticated vNext security records."""

import json


def canonical_json_bytes(value: object) -> bytes:
    """Encode JSON deterministically for authenticated metadata and signatures."""

    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")

