"""Test-only key provider for vNext security contract tests.

This provider keeps raw keys in process memory and is not a production key store.
"""

from __future__ import annotations

import secrets
from collections import defaultdict
from typing import Callable, DefaultDict, Dict, Optional, Set

from .envelope import GCM_NONCE_BYTES, KeyRef, NonceReuseError


class InMemoryKeyProvider:
    """Deterministic boundary fixture; never use for real owner data."""

    def __init__(self, nonce_source: Optional[Callable[[], bytes]] = None) -> None:
        self._keys: Dict[KeyRef, bytes] = {}
        self._reserved_nonces: DefaultDict[KeyRef, Set[bytes]] = defaultdict(set)
        self._nonce_source = nonce_source or (lambda: secrets.token_bytes(GCM_NONCE_BYTES))

    def add_key(self, key_ref: KeyRef, key: bytes) -> None:
        self._keys[key_ref] = key

    def load_aead_key(self, key_ref: KeyRef) -> bytes:
        try:
            return self._keys[key_ref]
        except KeyError as exc:
            raise KeyError("unknown key reference") from exc

    def reserve_nonce(self, key_ref: KeyRef) -> bytes:
        nonce = self._nonce_source()
        if nonce in self._reserved_nonces[key_ref]:
            raise NonceReuseError("key provider attempted to reuse a nonce")
        self._reserved_nonces[key_ref].add(nonce)
        return nonce

