"""
Combinatorial ranking (Lehmer code) for Klotski board states.

Maps any valid board configuration to a unique integer index and back,
using the physical constraints of the puzzle as the compression.

Theory
------
Blocks are placed in a fixed canonical order.  For each block, we enumerate
all positions it could legally occupy given which cells are already taken.
The rank of the actual position within that sorted list, weighted by the
number of valid arrangements of the remaining blocks, gives the contribution
to the total index.

    index = Σ  rank_i  ×  count_arrangements(remaining blocks, remaining cells)

Because block shapes vary, `count_arrangements` cannot be reduced to a simple
factorial — it is computed recursively with memoization keyed on
(block_index, frozenset_of_occupied_cells).

Capacity
--------
The total number of valid states equals count_arrangements(0, frozenset()).
For the standard 5×4 board with 8 blocks this is typically in the tens of
millions, requiring ~26 bits — the most compressed representation possible
for that board.
"""

from functools import lru_cache
from typing import FrozenSet, List, Tuple

from .puzzle import Block, State


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _cells(block: Block, r: int, c: int) -> FrozenSet[Tuple[int, int]]:
    """Return the frozenset of cells occupied by block placed at (r, c)."""
    return frozenset(
        (r + dr, c + dc)
        for dr in range(block.rows)
        for dc in range(block.cols)
    )


def _valid_positions(block: Block, occupied: FrozenSet,
                     board_rows: int, board_cols: int) -> List[Tuple[int, int]]:
    """
    All positions where block can be placed without overlapping occupied cells,
    in canonical (row-major) order.
    """
    positions = []
    for r in range(board_rows - block.rows + 1):
        for c in range(board_cols - block.cols + 1):
            if not _cells(block, r, c) & occupied:   # no overlap
                positions.append((r, c))
    return positions


# ---------------------------------------------------------------------------
# Memoised arrangement counter
# ---------------------------------------------------------------------------

def make_counter(blocks: List[Block], board_rows: int, board_cols: int):
    """
    Return a memoised function:
        count(block_index, occupied) -> int

    giving the number of valid ways to place blocks[block_index:] into the
    cells not in `occupied`.
    """
    @lru_cache(maxsize=None)
    def count(block_idx: int, occupied: FrozenSet) -> int:
        if block_idx == len(blocks):
            return 1  # all blocks placed — one valid arrangement
        block = blocks[block_idx]
        total = 0
        for r, c in _valid_positions(block, occupied, board_rows, board_cols):
            total += count(block_idx + 1, occupied | _cells(block, r, c))
        return total

    return count


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def state_to_index(state: State, blocks: List[Block],
                   board_rows: int, board_cols: int) -> int:
    """
    Map a board state to its canonical integer index (Lehmer rank).

    The index is in [0, total_states) where total_states is the total number
    of valid arrangements of these blocks on this board.
    """
    count    = make_counter(blocks, board_rows, board_cols)
    index    = 0
    occupied: FrozenSet = frozenset()

    for i, block in enumerate(blocks):
        actual_pos = state[i]
        positions  = _valid_positions(block, occupied, board_rows, board_cols)

        for pos in positions:
            if pos == actual_pos:
                break
            # Count all arrangements reachable via this alternative position
            index += count(i + 1, occupied | _cells(block, pos[0], pos[1]))

        occupied = occupied | _cells(block, actual_pos[0], actual_pos[1])

    return index


def index_to_state(index: int, blocks: List[Block],
                   board_rows: int, board_cols: int) -> State:
    """
    Map an integer index back to its board state (inverse Lehmer rank).

    Raises ValueError if index is out of range.
    """
    count    = make_counter(blocks, board_rows, board_cols)
    total    = count(0, frozenset())
    if not (0 <= index < total):
        raise ValueError(f"Index {index} out of range [0, {total})")

    state: List[Tuple[int, int]] = []
    occupied: FrozenSet = frozenset()

    for i, block in enumerate(blocks):
        positions = _valid_positions(block, occupied, board_rows, board_cols)

        for pos in positions:
            new_occ = occupied | _cells(block, pos[0], pos[1])
            weight  = count(i + 1, new_occ)
            if index < weight:
                state.append(pos)
                occupied = new_occ
                break
            index -= weight

    return tuple(state)


def total_states(blocks: List[Block], board_rows: int, board_cols: int) -> int:
    """Total number of valid arrangements of these blocks on this board."""
    return make_counter(blocks, board_rows, board_cols)(0, frozenset())
