# Klotski Cipher

A steganographic one-time pad cipher built on Klotski sliding block puzzles.

Messages are hidden inside the solution path of a puzzle. To an outside observer, the ciphertext looks like someone sharing a Klotski puzzle and its solution — nothing more.

## How it works

A Klotski puzzle has a **solved state** and thousands of reachable configurations. To encode a message:

1. Starting from the solved state, walk backwards through the puzzle graph.
2. At every branch point (more than one valid move), use the message bits to choose which way to go.
3. The final position is handed to the receiver as the starting puzzle.
4. The receiver solves it — the sequence of choices they make reconstructs the message.

Two independent channels carry information:

- **Path channel** — which moves are chosen at each branch point (the main channel)
- **Label channel** — which physical piece has which label (encodes a small extra integer)

For messages larger than 128 bytes, the system automatically switches to **hybrid mode**: a random AES-256 key is encoded in the puzzle walk, and the actual message is encrypted with AES-256-GCM. The move count stays short regardless of message size.

## Installation

```bash
pip install .
```

Or for development:

```bash
pip install -e .
```

Requires Python 3.11+ and the `cryptography` package.

## Quick start

### 1. Generate a one-time pad

```bash
klotski keygen --count 20 --output pad.json
```

This creates `pad.json` containing 20 unique puzzles. **Share this file with your recipient once, through a secure channel.** Each puzzle is used exactly once.

### 2. Encrypt a message

```bash
klotski encrypt --pad pad.json --message "Meet at noon." --output msg.json
```

Or encrypt a file:

```bash
klotski encrypt --pad pad.json --file secret.pdf --output msg.json
```

`msg.json` contains an initial board state and a list of moves — a valid Klotski puzzle solution. Send it openly.

### 3. Decrypt

```bash
klotski decrypt --pad pad.json --input msg.json
```

Or write to a file:

```bash
klotski decrypt --pad pad.json --input msg.json --output recovered.pdf
```

### Run the demo

```bash
klotski demo
```

## Security model

| Property | Detail |
|----------|--------|
| **Key** | `pad.json` — the shared puzzle definitions |
| **Ciphertext** | `msg.json` — initial board state + move sequence |
| **OTP security** | Each puzzle is used exactly once; destroying it after use gives forward secrecy |
| **Steganography** | Ciphertext is indistinguishable from a normal puzzle solution |
| **Hybrid mode** | Messages > 128 bytes use AES-256-GCM; the puzzle encodes the AES key |

The system provides **information-theoretic security** (equivalent to a one-time pad) as long as each puzzle is used for one message only and the pad is kept secret.

## Using from Python

```python
from klotski import example_puzzle, multi_encode, multi_decode, capacity_info
from klotski.hybrid import encode, decode

puzzle, _ = example_puzzle()
puzzle.build()

# Check capacity
info = capacity_info(puzzle)
print(f"~{info['total_bits_approx']:.1f} bits available")

# Encode
meta, initial_state, solution_moves = encode(puzzle, b"your message")

# Decode
message = decode(puzzle, meta, initial_state, solution_moves)
```

## File formats

### `pad.json`

```json
{
  "version": 1,
  "count": 20,
  "puzzles": [
    {
      "index": 0,
      "used": false,
      "puzzle": {
        "board_rows": 5,
        "board_cols": 4,
        "blocks": [
          {"id": 0, "rows": 2, "cols": 2, "moves": ["D", "L", "R", "U"]},
          ...
        ],
        "solved_state": [[3,1], [0,2], ...]
      }
    }
  ]
}
```

### `msg.json` (direct mode)

```json
{
  "pad_index": 0,
  "mode": "direct",
  "initial_state": [[0,1], [0,3], ...],
  "moves": [[0,1,0], [3,-1,0], ...]
}
```

### `msg.json` (hybrid mode)

```json
{
  "pad_index": 1,
  "mode": "hybrid",
  "blob": "a3f9...",
  "initial_state": [[0,1], [0,3], ...],
  "moves": [[0,1,0], [3,-1,0], ...]
}
```

`blob` is the AES-GCM nonce + ciphertext, hex-encoded.
