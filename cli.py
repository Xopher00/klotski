"""
Command-line interface for the Klotski OTP cipher.

Commands
--------
    keygen   Generate a one-time pad (a book of unique puzzles).
    encrypt  Encode a message using the next unused puzzle in the pad.
    decrypt  Decode a message using the matching puzzle from the pad.
    demo     Run a self-contained demonstration.
"""

import argparse
import json
import random
import sys
from pathlib import Path

from .puzzle import Block, KlotskiPuzzle
from .generator import _empty_cells, example_puzzle
from .multi_channel import capacity_info, multi_encode, multi_decode
from .hybrid import encode as hybrid_encode, decode as hybrid_decode


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------

_DIR_TO_NAME = {(-1, 0): 'U', (1, 0): 'D', (0, -1): 'L', (0, 1): 'R'}
_NAME_TO_DIR = {v: k for k, v in _DIR_TO_NAME.items()}


def _puzzle_to_dict(puzzle: KlotskiPuzzle) -> dict:
    return {
        'board_rows':   puzzle.board_rows,
        'board_cols':   puzzle.board_cols,
        'blocks': [
            {
                'id':    b.id,
                'rows':  b.rows,
                'cols':  b.cols,
                'moves': sorted(_DIR_TO_NAME[m] for m in b.moves),
            }
            for b in puzzle.blocks
        ],
        'solved_state': [list(pos) for pos in puzzle.solved_state],
    }


def _dict_to_puzzle(d: dict) -> KlotskiPuzzle:
    blocks = [
        Block(
            b['id'], b['rows'], b['cols'],
            frozenset(_NAME_TO_DIR[m] for m in b['moves'])
        )
        for b in d['blocks']
    ]
    solved = tuple(tuple(pos) for pos in d['solved_state'])
    return KlotskiPuzzle(d['board_rows'], d['board_cols'], blocks, solved)


def _state_to_list(state):
    return [list(pos) for pos in state]

def _list_to_state(lst):
    return tuple(tuple(pos) for pos in lst)

def _moves_to_list(moves):
    return [list(m) for m in moves]

def _list_to_moves(lst):
    return [tuple(m) for m in lst]


# ---------------------------------------------------------------------------
# Puzzle generation
# ---------------------------------------------------------------------------

def _generate_puzzle(base: KlotskiPuzzle, rng: random.Random) -> KlotskiPuzzle:
    """
    Generate a varied puzzle by adding 0–2 free 1×1 blocks at random empty
    cells in the solved state, always leaving at least 2 cells free for
    sliding movement.

    The walk-based codec revisits states freely, so a few hundred states with
    good branching (avg B > 1) is sufficient to encode messages of any length.
    """
    base.build()
    empty = _empty_cells(base, base.solved_state)
    rng.shuffle(empty)
    # Leave at least 2 empty cells so blocks can still slide
    max_extra = max(0, len(empty) - 2)
    n_extra   = rng.randint(0, min(2, max_extra))

    blocks = list(base.blocks)
    solved = list(base.solved_state)
    for pos in empty[:n_extra]:
        new_id = len(blocks)
        blocks.append(Block.free(new_id, 1, 1))
        solved.append(pos)
    return KlotskiPuzzle(base.board_rows, base.board_cols, blocks, tuple(solved))


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_keygen(args):
    base, _ = example_puzzle()
    rng     = random.SystemRandom()

    print(f"Generating {args.count} puzzle(s)…")
    entries = []
    for i in range(args.count):
        puzzle = _generate_puzzle(base, rng)
        puzzle.build()
        info   = capacity_info(puzzle)
        entries.append({
            'index':       i,
            'used':        False,
            'capacity_bytes': int(info['total_bits_approx'] / 8),
            'puzzle':      _puzzle_to_dict(puzzle),
        })
        print(f"  [{i+1:3d}/{args.count}]  "
              f"board {puzzle.board_rows}×{puzzle.board_cols}  "
              f"{len(puzzle.blocks)} blocks  "
              f"~{info['total_bits_approx']:.1f} bits capacity")

    pad = {'version': 1, 'count': args.count, 'puzzles': entries}
    Path(args.output).write_text(json.dumps(pad, indent=2))
    print(f"\nPad written to: {args.output}")
    print("Keep this file secret and share it with your recipient in advance.")


def cmd_encrypt(args):
    pad_path = Path(args.pad)
    pad      = json.loads(pad_path.read_text())

    # Read message
    if args.file:
        message = Path(args.file).read_bytes()
    else:
        message = args.message.encode()

    # Any unused puzzle works — hybrid mode handles any message size
    entry = next((e for e in pad['puzzles'] if not e['used']), None)
    if entry is None:
        print("Error: pad exhausted — generate a new one.", file=sys.stderr)
        sys.exit(1)

    puzzle = _dict_to_puzzle(entry['puzzle'])
    puzzle.build()

    meta, initial_state, solution_moves = hybrid_encode(puzzle, message)

    ciphertext = {
        'pad_index':     entry['index'],
        'initial_state': _state_to_list(initial_state),
        'moves':         _moves_to_list(solution_moves),
        **meta,
    }
    Path(args.output).write_text(json.dumps(ciphertext, indent=2))

    # Mark used
    entry['used'] = True
    pad_path.write_text(json.dumps(pad, indent=2))

    remaining = sum(1 for e in pad['puzzles'] if not e['used'])
    mode      = meta['mode']
    print(f"Encrypted with puzzle #{entry['index']} ({mode} mode).")
    print(f"Ciphertext: {args.output}  ({len(solution_moves)} moves)")
    print(f"Pad pages remaining: {remaining}")


def cmd_decrypt(args):
    pad        = json.loads(Path(args.pad).read_text())
    ciphertext = json.loads(Path(args.input).read_text())

    idx   = ciphertext['pad_index']
    entry = next((e for e in pad['puzzles'] if e['index'] == idx), None)
    if entry is None:
        print(f"Error: puzzle #{idx} not found in pad.", file=sys.stderr)
        sys.exit(1)

    puzzle         = _dict_to_puzzle(entry['puzzle'])
    puzzle.build()
    initial_state  = _list_to_state(ciphertext['initial_state'])
    solution_moves = _list_to_moves(ciphertext['moves'])
    meta           = {k: ciphertext[k] for k in ('mode',) +
                      (('blob',) if ciphertext.get('mode') == 'hybrid' else ())}

    message = hybrid_decode(puzzle, meta, initial_state, solution_moves)

    if args.output:
        Path(args.output).write_bytes(message)
        print(f"Decrypted message written to: {args.output}")
    else:
        sys.stdout.buffer.write(message)
        sys.stdout.buffer.flush()


def cmd_demo(args):
    from .generator import fit_puzzle

    puzzle, _ = example_puzzle()
    puzzle.build()

    msg = b"Hello. This message is hidden inside a Klotski puzzle solution."

    print("=== Klotski OTP cipher — demo ===\n")
    print(f"Message ({len(msg)} bytes):\n  {msg.decode()}\n")

    puzzle = fit_puzzle(puzzle, msg, verbose=False)
    puzzle.build()

    info = capacity_info(puzzle)
    print(f"Puzzle: {puzzle.board_rows}×{puzzle.board_cols} board, "
          f"{len(puzzle.blocks)} blocks")
    print(f"Capacity: ~{info['total_bits_approx']:.1f} bits "
          f"(path: {info['path_bits_approx']:.1f} + "
          f"labels: {info['perm_bits']:.1f})\n")

    initial, solution = multi_encode(puzzle, msg)
    recovered         = multi_decode(puzzle, initial, solution)

    print("Encoded board (what an observer sees):")
    print(puzzle.render(initial))
    print(f"\nSolution: {len(solution)} moves")
    print(f"Recovered: {recovered.decode()}")
    print(f"Match: {recovered == msg}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        prog='python -m klotski',
        description='Klotski one-time pad cipher',
    )
    sub = parser.add_subparsers(dest='command')

    # keygen
    kg = sub.add_parser('keygen', help='Generate a one-time pad')
    kg.add_argument('--count',  type=int, default=20,
                    help='Number of puzzles to generate (default: 20)')
    kg.add_argument('--output', default='pad.json',
                    help='Output file (default: pad.json)')

    # encrypt
    enc = sub.add_parser('encrypt', help='Encrypt a message')
    enc.add_argument('--pad',     required=True,  help='Pad file')
    enc.add_argument('--output',  required=True,  help='Output ciphertext file')
    msg_group = enc.add_mutually_exclusive_group(required=True)
    msg_group.add_argument('--message', help='Message string')
    msg_group.add_argument('--file',    help='Message file (binary)')

    # decrypt
    dec = sub.add_parser('decrypt', help='Decrypt a message')
    dec.add_argument('--pad',    required=True,  help='Pad file')
    dec.add_argument('--input',  required=True,  help='Ciphertext file')
    dec.add_argument('--output', default=None,   help='Output file (default: stdout)')

    # demo
    sub.add_parser('demo', help='Run a self-contained demonstration')

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return

    {
        'keygen':  cmd_keygen,
        'encrypt': cmd_encrypt,
        'decrypt': cmd_decrypt,
        'demo':    cmd_demo,
    }[args.command](args)
