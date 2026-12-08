"""Demonstrate snapshot difference for mutation during a delayed hash update."""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any, cast

import numpy as np

from scan2cad_recovery.adaptive.contracts import sha256_of_array
from scripts.screen_array_hash_buffer import buffer_hash


def main() -> None:
    original_sha256 = hashlib.sha256
    array = np.zeros(4096, dtype=np.uint8)
    old_hash = sha256_of_array(array)
    array.fill(1)
    new_hash = sha256_of_array(array)
    assert old_hash != new_hash
    observed: dict[str, str] = {}
    for label, func in (("original", sha256_of_array), ("buffer", buffer_hash)):
        array.fill(0)
        entered = threading.Event()
        changed = threading.Event()

        class DelayedHash:
            def __init__(self) -> None:
                self.digest = original_sha256()

            def update(self, data: bytes | bytearray | memoryview) -> None:
                if len(data) == array.nbytes:
                    entered.set()
                    assert changed.wait(5), "mutator timed out"
                self.digest.update(data)

            def hexdigest(self) -> str:
                return self.digest.hexdigest()

        def mutate() -> None:
            assert entered.wait(5), "hash update timed out"
            array.fill(1)
            changed.set()

        thread = threading.Thread(target=mutate)
        thread.start()
        try:
            setattr(hashlib, "sha256", cast(Any, DelayedHash))
            observed[label] = func(array)
        finally:
            setattr(hashlib, "sha256", original_sha256)
            thread.join(timeout=5)
        assert not thread.is_alive()
    assert observed == {"original": old_hash, "buffer": new_hash}
    result = {
        "original": "hash of pre-mutation snapshot",
        "buffer": "hash of post-mutation contents",
        "method": "interposed hash update synchronizes mutation before reading payload",
    }
    Path(
        "docs/superpowers/evidence/array-hash-snapshot-witness-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
