"""
Adaptive puzzle generation.

fit_puzzle() is the main entry point: given a base puzzle and a message,
it returns a puzzle guaranteed to have enough states to encode the message.
If the base puzzle is too small, grow_puzzle() adds free 1×1 blocks or
expands the board until the solvable submanifold is large enough.
"""

import math
from typing import List, Tuple

from .puzzle import Block, KlotskiPuzzle, State


def _empty_cells(puzzle: KlotskiPuzzle, state: State) -> List[Tuple[int, int]]:
    """Return all unoccupied cells in the given state."""
    occupied = set()
    for i, (r, c) in enumerate(state):
        b = puzzle.blocks[i]
        for dr in range(b.rows):
            for dc in range(b.cols):
                occupied.add((r + dr, c + dc))
    return [
        (r, c)
        for r in range(puzzle.board_rows)
        for c in range(puzzle.board_cols)
        if (r, c) not in occupied
    ]


def grow_puzzle(puzzle: KlotskiPuzzle, target_states: int,
                verbose: bool = True) -> KlotskiPuzzle:
    """
    Grow the puzzle until its solvable submanifold reaches target_states.

    Strategy (repeated until target reached):
      1. Try placing a free 1×1 block at each empty cell in the solved state.
         Keep the placement that gains the most states.
      2. If no placement increases the state count (board too crowded),
         add a row to open up movement room, then retry.

    Returns a new KlotskiPuzzle — the original is unchanged.
    """
    blocks     = list(puzzle.blocks)
    solved     = list(puzzle.solved_state)
    board_rows = puzzle.board_rows
    board_cols = puzzle.board_cols

    puzzle.build()
    current = puzzle.state_count

    while current < target_states:
        p = KlotskiPuzzle(board_rows, board_cols, blocks, tuple(solved))
        p.build()
        empty = _empty_cells(p, p.solved_state)

        best_gain = 0
        best_pos  = None
        for (r, c) in empty:
            new_id = len(blocks)
            test_b = blocks + [Block.free(new_id, 1, 1)]
            test_s = tuple(solved) + ((r, c),)
            test_p = KlotskiPuzzle(board_rows, board_cols, test_b, test_s)
            test_p.build()
            gain = test_p.state_count - current
            if gain > best_gain:
                best_gain = gain
                best_pos  = (r, c)

        if best_pos is not None:
            new_id = len(blocks)
            blocks.append(Block.free(new_id, 1, 1))
            solved.append(best_pos)
            current += best_gain
            if verbose:
                print(f"  Block at {best_pos} → {current} states (+{best_gain})")
        else:
            board_rows += 1
            p = KlotskiPuzzle(board_rows, board_cols, blocks, tuple(solved))
            p.build()
            current = p.state_count
            if verbose:
                print(f"  Board expanded to {board_rows}×{board_cols} → {current} states")

    return KlotskiPuzzle(board_rows, board_cols, blocks, tuple(solved))


def fit_puzzle(base_puzzle: KlotskiPuzzle, data: bytes,
               avg_bits_per_state: float = 1.9,
               verbose: bool = True) -> KlotskiPuzzle:
    """
    Return a puzzle large enough to encode data in a single traversal.
    Grows the base puzzle if needed.

    avg_bits_per_state is a conservative estimate used to compute the
    required state count.  The actual capacity depends on the specific
    branching structure of the generated puzzle.
    """
    bits_needed   = len(data) * 8 + 40  # +40: 0x01 prefix + 4-byte length
    states_needed = math.ceil(bits_needed / avg_bits_per_state)

    base_puzzle.build()
    if base_puzzle.state_count >= states_needed:
        return base_puzzle

    if verbose:
        print(f"Puzzle has {base_puzzle.state_count} states, "
              f"need {states_needed} — growing...")
    return grow_puzzle(base_puzzle, states_needed, verbose=verbose)


def example_puzzle() -> Tuple[KlotskiPuzzle, State]:
    """
    Extended 4×5 Klotski layout (5 rows, 4 cols) with 2 free 1×1 blocks.

    Solved state:
      C G B B
      C . D D
      E . F F
      E A A H
      . A A .
    """
    blocks = [
        Block.free(0, 2, 2),        # A — main block
        Block.horizontal(1, 1, 2),  # B
        Block.vertical(2, 2, 1),    # C
        Block.horizontal(3, 1, 2),  # D
        Block.vertical(4, 2, 1),    # E
        Block.horizontal(5, 1, 2),  # F
        Block.free(6, 1, 1),        # G
        Block.free(7, 1, 1),        # H
    ]

    solved = (
        (3, 1),  # A
        (0, 2),  # B
        (0, 0),  # C
        (1, 2),  # D
        (2, 0),  # E
        (2, 2),  # F
        (0, 1),  # G
        (3, 3),  # H
    )

    start = (
        (0, 0),  # A
        (0, 2),  # B
        (1, 3),  # C
        (2, 0),  # D
        (3, 0),  # E
        (3, 2),  # F
        (4, 0),  # G
        (4, 3),  # H
    )

    return KlotskiPuzzle(5, 4, blocks, solved), start
