"""
Core puzzle types: Block and KlotskiPuzzle.

A puzzle is defined by a board size, a list of Blocks (each with a position,
shape, and movement mask), and a solved_state.  KlotskiPuzzle maps the
solvable submanifold — the set of board configurations reachable from the
solved state — via BFS.
"""

from collections import deque
from dataclasses import dataclass
from typing import FrozenSet, List, Tuple

UP    = (-1,  0)
DOWN  = ( 1,  0)
LEFT  = ( 0, -1)
RIGHT = ( 0,  1)

State = Tuple[Tuple[int, int], ...]   # one (row, col) per block
Move  = Tuple[int, int, int]          # (block_id, dr, dc)


@dataclass(frozen=True)
class Block:
    """A rectangular block with a movement mask."""
    id: int
    rows: int
    cols: int
    moves: FrozenSet

    @staticmethod
    def free(id, rows, cols):
        return Block(id, rows, cols, frozenset([UP, DOWN, LEFT, RIGHT]))

    @staticmethod
    def horizontal(id, rows, cols):
        return Block(id, rows, cols, frozenset([LEFT, RIGHT]))

    @staticmethod
    def vertical(id, rows, cols):
        return Block(id, rows, cols, frozenset([UP, DOWN]))

    @staticmethod
    def fixed(id, rows, cols):
        return Block(id, rows, cols, frozenset())


class KlotskiPuzzle:
    def __init__(self, board_rows: int, board_cols: int,
                 blocks: List[Block], solved_state: State):
        self.board_rows  = board_rows
        self.board_cols  = board_cols
        self.blocks      = blocks
        self.solved_state = solved_state
        self._solvable: set = None

    # ------------------------------------------------------------------
    # Validity
    # ------------------------------------------------------------------

    def _valid(self, state: State) -> bool:
        seen = set()
        for i, (r, c) in enumerate(state):
            b = self.blocks[i]
            if r < 0 or c < 0:
                return False
            if r + b.rows > self.board_rows or c + b.cols > self.board_cols:
                return False
            for dr in range(b.rows):
                for dc in range(b.cols):
                    cell = (r + dr, c + dc)
                    if cell in seen:
                        return False
                    seen.add(cell)
        return True

    # ------------------------------------------------------------------
    # Moves
    # ------------------------------------------------------------------

    def valid_moves(self, state: State) -> List[Move]:
        """
        All valid moves from state in canonical order: sorted by
        (block_id, dr, dc).  This ordering is geometry-derived and stable
        across all states — the fixed alphabet of the lattice.
        """
        moves = []
        for i, block in enumerate(self.blocks):
            for dr, dc in sorted(block.moves):
                new_state = tuple(
                    (state[j][0] + (dr if j == i else 0),
                     state[j][1] + (dc if j == i else 0))
                    for j in range(len(state))
                )
                if self._valid(new_state):
                    moves.append((i, dr, dc))
        return moves

    def apply_move(self, state: State, move: Move) -> State:
        block_id, dr, dc = move
        return tuple(
            (state[i][0] + dr, state[i][1] + dc) if i == block_id else state[i]
            for i in range(len(state))
        )

    # ------------------------------------------------------------------
    # Solvable submanifold
    # ------------------------------------------------------------------

    def build(self):
        """BFS from solved_state — enumerate the solvable submanifold."""
        if self._solvable is not None:
            return
        visited = {self.solved_state}
        queue = deque([self.solved_state])
        while queue:
            state = queue.popleft()
            for move in self.valid_moves(state):
                nb = self.apply_move(state, move)
                if nb not in visited:
                    visited.add(nb)
                    queue.append(nb)
        self._solvable = visited

    @property
    def state_count(self) -> int:
        self.build()
        return len(self._solvable)

    def is_solvable(self, state: State) -> bool:
        self.build()
        return state in self._solvable

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def render(self, state: State) -> str:
        grid = [['.' for _ in range(self.board_cols)]
                for _ in range(self.board_rows)]
        chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
        for i, (r, c) in enumerate(state):
            b = self.blocks[i]
            ch = chars[i % len(chars)]
            for dr in range(b.rows):
                for dc in range(b.cols):
                    grid[r + dr][c + dc] = ch
        return '\n'.join(' '.join(row) for row in grid)
