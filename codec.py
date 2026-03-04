"""
Klotski steganographic codec — exact mixed-radix arithmetic coding.

Encoding
--------
The message is treated as a large integer M.  A fixed 0x01 prefix byte is
prepended to the payload so M is always positive and byte-boundaries are
recoverable without a sentinel.

Walking BACKWARDS from the solved state, at each branch point (B > 1 moves
available) we pick move M % B and divide M //= B.  Forced steps (B == 1) are
taken without consuming any of M.  The walk stops when M == 0.

The resulting initial state is what the receiver sees — a valid puzzle
position.  The solution path (forward moves from initial to solved) carries
the message.

Decoding
--------
Replay the solution path forward to reconstruct every state, then reverse to
get encoding order.  Accumulate choices in reverse digit order to rebuild M,
then strip the 0x01 prefix and length prefix to recover the original bytes.

Why mixed-radix over floor(log2)
---------------------------------
floor(log2(B)) wastes the fractional bit at every branch point.  Mixed-radix
uses the exact capacity: log2(B) bits per step, no rounding, no waste.
"""

from typing import List, Tuple
from .puzzle import KlotskiPuzzle, State, Move


def encode_int(puzzle: KlotskiPuzzle, M: int) -> Tuple[State, List[Move]]:
    """
    Low-level encoder: takes an integer M and encodes it into a puzzle position
    + solution path.  M must be >= 0; M == 0 returns solved_state with no moves.
    """
    state = puzzle.solved_state
    backward_moves: List[Move] = []
    forced_visited: set = set()

    while M > 0:
        moves = puzzle.valid_moves(state)
        if not moves:
            raise ValueError("Encoding stuck: no valid moves from current state")
        b = len(moves)
        if b == 1:
            if state in forced_visited:
                raise ValueError("Encoding stuck: forced-move cycle detected")
            forced_visited.add(state)
            move = moves[0]
        else:
            forced_visited.clear()
            move = moves[M % b]
            M //= b
        backward_moves.append(move)
        state = puzzle.apply_move(state, move)

    initial_state = state
    solution_moves: List[Move] = [
        (block_id, -dr, -dc)
        for block_id, dr, dc in reversed(backward_moves)
    ]
    return initial_state, solution_moves


def decode_int(puzzle: KlotskiPuzzle, initial_state: State,
               solution_moves: List[Move]) -> int:
    """
    Low-level decoder: returns the integer M encoded in the solution path.
    """
    states = [initial_state]
    state = initial_state
    for move in solution_moves:
        state = puzzle.apply_move(state, move)
        states.append(state)

    enc_states = list(reversed(states))
    n = len(solution_moves)

    pairs: List[Tuple[int, int]] = []
    for k in range(n):
        enc_state = enc_states[k]
        fwd_move  = solution_moves[n - 1 - k]
        enc_move  = (fwd_move[0], -fwd_move[1], -fwd_move[2])

        moves = puzzle.valid_moves(enc_state)
        b = len(moves)
        if b == 1:
            continue
        if enc_move not in moves:
            raise ValueError(f"Move {enc_move} not found in canonical list at step {k}")
        pairs.append((moves.index(enc_move), b))

    M = 0
    for choice, b in reversed(pairs):
        M = M * b + choice
    return M


def encode(puzzle: KlotskiPuzzle, data: bytes) -> Tuple[State, List[Move]]:
    """
    Encode data into a puzzle position + solution path.

    Returns:
        initial_state  — the puzzle handed to the receiver
        solution_moves — forward path from initial_state to solved_state
    """
    # 0x01 prefix ensures M > 0 even for empty data and preserves leading
    # zero bytes in the length prefix for small messages.
    payload = b'\x01' + len(data).to_bytes(4, 'big') + data
    M = int.from_bytes(payload, 'big')

    state = puzzle.solved_state
    backward_moves: List[Move] = []
    forced_visited: set = set()

    while M > 0:
        moves = puzzle.valid_moves(state)
        if not moves:
            raise ValueError("Encoding stuck: no valid moves from current state")

        b = len(moves)
        if b == 1:
            if state in forced_visited:
                raise ValueError("Encoding stuck: forced-move cycle detected")
            forced_visited.add(state)
            move = moves[0]
        else:
            forced_visited.clear()
            move = moves[M % b]
            M //= b

        backward_moves.append(move)
        state = puzzle.apply_move(state, move)

    initial_state = state
    solution_moves: List[Move] = [
        (block_id, -dr, -dc)
        for block_id, dr, dc in reversed(backward_moves)
    ]
    return initial_state, solution_moves


def decode(puzzle: KlotskiPuzzle, initial_state: State,
           solution_moves: List[Move]) -> bytes:
    """
    Decode a message from a puzzle position and its solution path.

    Reconstruction identity:
        M_k = B_k * M_{k+1} + choice_k
    Applied from step n-1 down to 0, starting from M = 0, recovers M exactly.
    """
    # Reconstruct full state sequence: initial → ... → solved
    states = [initial_state]
    state = initial_state
    for move in solution_moves:
        state = puzzle.apply_move(state, move)
        states.append(state)

    # Reverse to get encoding order: solved → ... → initial
    enc_states = list(reversed(states))
    n = len(solution_moves)

    # Collect (choice, B) pairs in encoding order
    pairs: List[Tuple[int, int]] = []
    for k in range(n):
        enc_state = enc_states[k]
        fwd_move  = solution_moves[n - 1 - k]
        enc_move  = (fwd_move[0], -fwd_move[1], -fwd_move[2])

        moves = puzzle.valid_moves(enc_state)
        b = len(moves)
        if b == 1:
            continue  # forced — no information encoded

        if enc_move not in moves:
            raise ValueError(f"Move {enc_move} not found in canonical list at step {k}")

        pairs.append((moves.index(enc_move), b))

    # Reconstruct M in reverse digit order
    M = 0
    for choice, b in reversed(pairs):
        M = M * b + choice

    # Recover payload: strip 0x01 prefix + 4-byte length + data
    payload = M.to_bytes((M.bit_length() + 7) // 8, 'big')
    if not payload or payload[0] != 0x01:
        raise ValueError("Decode failed: missing 0x01 prefix — wrong puzzle or corrupt path")
    data_len = int.from_bytes(payload[1:5], 'big')
    return payload[5:5 + data_len]
