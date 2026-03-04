"""
Hybrid encryption: Klotski OTP + AES-256-GCM.

For small payloads (<= DIRECT_THRESHOLD bytes) the data is encoded directly
into the Klotski puzzle walk (pure OTP mode).

For larger payloads:
  1. Generate a random 32-byte AES-256 key.
  2. Encrypt the payload with AES-256-GCM (random 12-byte nonce).
  3. Encode the 32-byte key into the Klotski puzzle walk (OTP mode).
  4. Bundle key-ciphertext + AES blob into a single dict.

The recipient:
  1. Decodes the Klotski walk → 32-byte AES key.
  2. Decrypts the AES blob → original payload.

The interface (encode/decode) is identical in both modes.  The caller never
needs to know which mode was used; the output dict carries a 'mode' field.
"""

import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .puzzle import KlotskiPuzzle, State, Move
from .multi_channel import multi_encode, multi_decode
from typing import List, Tuple

# Payloads at or below this size are encoded directly into the puzzle walk.
DIRECT_THRESHOLD = 128   # bytes


def encode(puzzle: KlotskiPuzzle,
           data: bytes) -> Tuple[dict, State, List[Move]]:
    """
    Encode data, choosing direct or hybrid mode automatically.

    Returns:
        meta           — dict with mode and (in hybrid mode) the AES blob
        initial_state  — puzzle starting position
        solution_moves — solution path
    """
    if len(data) <= DIRECT_THRESHOLD:
        initial_state, solution_moves = multi_encode(puzzle, data)
        meta = {'mode': 'direct'}
    else:
        # Generate a fresh AES-256 key and encrypt the payload
        key   = os.urandom(32)
        nonce = os.urandom(12)
        aes   = AESGCM(key)
        blob  = nonce + aes.encrypt(nonce, data, None)

        # Encode only the 32-byte key into the Klotski puzzle
        initial_state, solution_moves = multi_encode(puzzle, key)
        meta = {
            'mode': 'hybrid',
            'blob': blob.hex(),
        }

    return meta, initial_state, solution_moves


def decode(puzzle: KlotskiPuzzle, meta: dict,
           initial_state: State, solution_moves: List[Move]) -> bytes:
    """
    Decode data from (meta, initial_state, solution_moves).
    Works for both direct and hybrid mode.
    """
    klotski_payload = multi_decode(puzzle, initial_state, solution_moves)

    if meta['mode'] == 'direct':
        return klotski_payload

    # hybrid: klotski_payload is the AES key
    key  = klotski_payload
    blob = bytes.fromhex(meta['blob'])
    nonce, ciphertext = blob[:12], blob[12:]
    aes  = AESGCM(key)
    return aes.decrypt(nonce, ciphertext, None)
