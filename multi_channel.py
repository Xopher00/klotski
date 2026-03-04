"""
Multi-channel Klotski encoder.

Two independent channels are multiplexed into a single (initial_state, solution)
pair:

  Channel D  — solution PATH
      The integer M_path is encoded via a backward-walk arithmetic codec
      whose move ordering is INVARIANT to within-group label permutation.
      Moves are sorted by (group_index, intra_group_position_rank, dr, dc)
      rather than (block_id, dr, dc).  This means relabelling blocks within
      a group does not change the encoded information.

  Channel A  — LABEL PERMUTATION
      Blocks that are identical in shape and movement mask are
      interchangeable.  Within each such group of n_i blocks we freely
      permute which label (block index) maps to which position.
      This gives  Π n_i!  extra values — the integer M_perm is encoded there.

Because Channel D uses a permutation-invariant move ordering, the two
channels are genuinely independent:

    M = M_path * perm_cap + M_perm    (M_perm in [0, perm_cap))

Encoding procedure
------------------
1. Compute perm_cap = Π n_i!.
2. Split M: M_perm = M % perm_cap, M_path = M // perm_cap.
3. Encode M_path using the permutation-invariant backward-walk codec
   → (initial_state, solution_moves).
4. Read the current permutation index of initial_state → this is a
   function of M_path only (deterministic, but arbitrary from M's view).
   Compute the target permutation as M_perm combined with it, and apply
   a relabelling so the final permutation index equals M_perm.

Actually, the cleanest approach:
4. Canonicalize initial_state (sort labels within each group by position).
5. Apply the permutation for M_perm to that canonical state, relabelling
   solution_moves' block IDs accordingly.

Decoding procedure
------------------
1. Read M_perm from initial_state's permutation index (position-based).
2. Call _multi_decode_int(puzzle, initial_state, solution_moves) to get
   M_path — this works WITHOUT un-permuting because the codec's move
   ordering is permutation-invariant.
3. Reconstruct M = M_path * perm_cap + M_perm.
"""

import math
from math import factorial
from typing import Dict, List, Tuple

from .puzzle import Block, KlotskiPuzzle, Move, State


# ---------------------------------------------------------------------------
# Group helpers
# ---------------------------------------------------------------------------

def _group_signature(block: Block) -> Tuple:
    """Hashable signature identical for interchangeable blocks."""
    return (block.rows, block.cols, frozenset(block.moves))


def _get_groups(blocks: List[Block]) -> Dict[Tuple, List[int]]:
    """
    Return sig -> [sorted block_ids].  All groups returned (size >= 1).
    """
    groups: Dict[Tuple, List[int]] = {}
    for b in blocks:
        sig = _group_signature(b)
        groups.setdefault(sig, []).append(b.id)
    for sig in groups:
        groups[sig].sort()
    return groups


def _perm_capacity(blocks: List[Block]) -> int:
    """Product of n_i! for every interchangeable block group."""
    groups = _get_groups(blocks)
    cap = 1
    for ids in groups.values():
        cap *= factorial(len(ids))
    return cap


# ---------------------------------------------------------------------------
# Permutation-invariant move ordering
# ---------------------------------------------------------------------------

def _multi_valid_moves(puzzle: KlotskiPuzzle, state: State,
                       groups: Dict[Tuple, List[int]]) -> List[Move]:
    """
    All valid moves from state, sorted by a key that is INVARIANT to
    within-group label permutation:

        (group_index, intra_group_position_rank, dr, dc)

    group_index      : index of group in sorted(groups.keys())
    position_rank    : rank of this block's position among its group members'
                       positions, sorted lexicographically (row-major)

    Two states that differ only by a within-group label swap will produce
    moves lists with the same sequence of positions and directions, just
    with different block_id annotations.  The INDICES of choices are
    therefore identical → path codec is label-permutation-invariant.
    """
    sigs_sorted = sorted(groups.keys())
    sig_to_idx  = {sig: i for i, sig in enumerate(sigs_sorted)}

    # Gather raw valid moves
    raw: List[Move] = []
    for i, block in enumerate(puzzle.blocks):
        for dr, dc in sorted(block.moves):
            new_state = tuple(
                (state[j][0] + (dr if j == i else 0),
                 state[j][1] + (dc if j == i else 0))
                for j in range(len(state))
            )
            if puzzle._valid(new_state):
                raw.append((i, dr, dc))

    def sort_key(move: Move):
        bid, dr, dc = move
        b     = puzzle.blocks[bid]
        sig   = _group_signature(b)
        gids  = groups[sig]
        # Sort group members' current positions to find rank of this block
        positions = sorted(state[g] for g in gids)
        pos_rank  = positions.index(state[bid])
        return (sig_to_idx[sig], pos_rank, dr, dc)

    raw.sort(key=sort_key)
    return raw


# ---------------------------------------------------------------------------
# Permutation-invariant path codec (encode_int / decode_int equivalents)
# ---------------------------------------------------------------------------

def _multi_encode_int(puzzle: KlotskiPuzzle,
                      groups: Dict[Tuple, List[int]],
                      M: int) -> Tuple[State, List[Move]]:
    """Encode integer M using the permutation-invariant move ordering."""
    state = puzzle.solved_state
    backward_moves: List[Move] = []
    forced_visited: set = set()

    while M > 0:
        moves = _multi_valid_moves(puzzle, state, groups)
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
        (bid, -dr, -dc) for bid, dr, dc in reversed(backward_moves)
    ]
    return initial_state, solution_moves


def _multi_decode_int(puzzle: KlotskiPuzzle,
                      groups: Dict[Tuple, List[int]],
                      initial_state: State,
                      solution_moves: List[Move]) -> int:
    """
    Decode integer M from (initial_state, solution_moves) using the
    permutation-invariant move ordering.

    Crucially, this returns the SAME value even if initial_state has been
    relabelled within groups (the move indices are position-based, not
    label-based).
    """
    states = [initial_state]
    state  = initial_state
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

        moves = _multi_valid_moves(puzzle, enc_state, groups)
        b = len(moves)
        if b == 1:
            continue
        if enc_move not in moves:
            raise ValueError(f"Move {enc_move} not found at step {k}")
        pairs.append((moves.index(enc_move), b))

    M = 0
    for choice, b in reversed(pairs):
        M = M * b + choice
    return M


# ---------------------------------------------------------------------------
# Lehmer permutation rank / unrank
# ---------------------------------------------------------------------------

def _perm_rank(perm: List[int]) -> int:
    """Lehmer rank of perm (permutation of range(len(perm)))."""
    n = len(perm)
    rank = 0
    remaining = list(range(n))
    for i, val in enumerate(perm):
        pos = remaining.index(val)
        rank += pos * factorial(n - 1 - i)
        remaining.pop(pos)
    return rank


def _perm_unrank(rank: int, n: int) -> List[int]:
    """Inverse of _perm_rank."""
    remaining = list(range(n))
    perm = []
    for i in range(n, 0, -1):
        f = factorial(i - 1)
        pos, rank = divmod(rank, f)
        perm.append(remaining.pop(pos))
    return perm


# ---------------------------------------------------------------------------
# Mixed-radix encode/decode for all groups
# ---------------------------------------------------------------------------

def _perm_index_from_state(state: State, blocks: List[Block],
                            groups: Dict[Tuple, List[int]]) -> int:
    """
    Read the combined permutation index from state.

    Within each group, the canonical label ordering is: sort blocks by
    position, assign sorted_ids[0] to the block at the smallest position,
    etc.  The current assignment defines a permutation; its Lehmer rank is
    the group's contribution.

    Groups processed in sorted(groups.keys()) order, big-endian mixed-radix.
    """
    sigs = sorted(groups.keys())
    combined = 0
    for sig in sigs:
        ids = groups[sig]
        n   = len(ids)
        if n == 1:
            continue
        sorted_ids   = sorted(ids)
        id_to_slot   = {bid: i for i, bid in enumerate(sorted_ids)}
        by_pos       = sorted(ids, key=lambda bid: state[bid])
        # by_pos[k] is the label currently at the k-th position (sorted)
        perm         = [id_to_slot[bid] for bid in by_pos]
        rank         = _perm_rank(perm)
        combined     = combined * factorial(n) + rank
    return combined


def _apply_perm_index_to_canonical(
        canon_state: State, blocks: List[Block],
        groups: Dict[Tuple, List[int]],
        perm_index: int) -> Tuple[State, Dict[int, int]]:
    """
    Apply the combined permutation index to a CANONICAL state (within each
    group, labels are already assigned in sorted order to sorted positions).

    Returns new_state and label_map {old_id -> new_id}.
    """
    sigs = sorted(groups.keys())

    # Decode perm_index group by group (reverse order — last sig is LSB)
    group_perms: Dict[Tuple, List[int]] = {}
    remaining = perm_index
    for sig in reversed(sigs):
        ids = groups[sig]
        n   = len(ids)
        if n == 1:
            group_perms[sig] = [0]
            continue
        f   = factorial(n)
        remaining, r = divmod(remaining, f)
        group_perms[sig] = _perm_unrank(r, n)

    label_map: Dict[int, int] = {b.id: b.id for b in blocks}

    for sig in sigs:
        ids = groups[sig]
        n   = len(ids)
        if n == 1:
            continue
        sorted_ids   = sorted(ids)
        perm         = group_perms[sig]
        # In canonical state: slots_by_pos == sorted_ids
        for k, old_bid in enumerate(sorted_ids):
            new_bid          = sorted_ids[perm[k]]
            label_map[old_bid] = new_bid

    new_positions = list(canon_state)
    for old_bid, new_bid in label_map.items():
        new_positions[new_bid] = canon_state[old_bid]
    return tuple(new_positions), label_map


def _canonicalize_state(state: State, blocks: List[Block],
                         groups: Dict[Tuple, List[int]]) -> Tuple[State, Dict[int, int]]:
    """
    Within each group, assign labels so the block at the smallest position
    gets the smallest label index.  Returns (canon_state, label_map).
    label_map: {old_id -> new_id}.
    """
    label_map: Dict[int, int] = {b.id: b.id for b in blocks}

    for ids in groups.values():
        n = len(ids)
        if n == 1:
            continue
        sorted_ids = sorted(ids)
        by_pos     = sorted(ids, key=lambda bid: state[bid])
        for new_bid, old_bid in zip(sorted_ids, by_pos):
            label_map[old_bid] = new_bid

    new_positions = list(state)
    for old_bid, new_bid in label_map.items():
        new_positions[new_bid] = state[old_bid]
    return tuple(new_positions), label_map


def _remap_moves(solution_moves: List[Move],
                  label_map: Dict[int, int]) -> List[Move]:
    """Replace block_id in each move according to label_map."""
    return [(label_map.get(bid, bid), dr, dc) for bid, dr, dc in solution_moves]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def perm_cap(puzzle: KlotskiPuzzle) -> int:
    """Total permutation capacity for this puzzle's block set."""
    return _perm_capacity(puzzle.blocks)


def multi_encode(puzzle: KlotskiPuzzle, data: bytes) -> Tuple[State, List[Move]]:
    """
    Encode data using both the path channel and the label-permutation channel.

    Returns (initial_state, solution_moves) — a valid puzzle position and its
    solution, indistinguishable from a normal Klotski solution.
    """
    payload = b'\x01' + len(data).to_bytes(4, 'big') + data
    M = int.from_bytes(payload, 'big')

    groups = _get_groups(puzzle.blocks)
    cap    = _perm_capacity(puzzle.blocks)
    M_perm = M % cap
    M_path = M // cap

    # --- Channel D: path (permutation-invariant codec) ---
    initial_state, solution_moves = _multi_encode_int(puzzle, groups, M_path)

    # --- Channel A: label permutation ---
    # Canonicalize initial_state first, then apply the target permutation.
    canon_state, cmap = _canonicalize_state(initial_state, puzzle.blocks, groups)
    canon_moves       = _remap_moves(solution_moves, cmap)

    perm_state, label_map = _apply_perm_index_to_canonical(
        canon_state, puzzle.blocks, groups, M_perm
    )
    permuted_moves = _remap_moves(canon_moves, label_map)

    return perm_state, permuted_moves


def multi_decode(puzzle: KlotskiPuzzle, initial_state: State,
                 solution_moves: List[Move]) -> bytes:
    """
    Decode data from a (initial_state, solution_moves) pair produced by
    multi_encode.
    """
    groups = _get_groups(puzzle.blocks)
    cap    = _perm_capacity(puzzle.blocks)

    # Channel A: read permutation index directly from initial_state
    M_perm = _perm_index_from_state(initial_state, puzzle.blocks, groups)

    # Channel D: decode path — works directly on permuted state/moves because
    # the move ordering is permutation-invariant
    M_path = _multi_decode_int(puzzle, groups, initial_state, solution_moves)

    # Reconstruct M
    M = M_path * cap + M_perm

    payload = M.to_bytes((M.bit_length() + 7) // 8, 'big')
    if not payload or payload[0] != 0x01:
        raise ValueError(
            "Decode failed: missing 0x01 prefix — wrong puzzle or corrupt path"
        )
    data_len = int.from_bytes(payload[1:5], 'big')
    return payload[5:5 + data_len]


def capacity_info(puzzle: KlotskiPuzzle) -> dict:
    """Return a summary of the encoding capacity of each channel."""
    puzzle.build()
    groups = _get_groups(puzzle.blocks)
    cap    = _perm_capacity(puzzle.blocks)
    perm_bits = math.log2(cap) if cap > 1 else 0.0

    group_details = []
    for sig, ids in sorted(groups.items()):
        n = len(ids)
        group_details.append({
            'signature': sig,
            'block_ids': ids,
            'size': n,
            'capacity': factorial(n),
            'bits': math.log2(factorial(n)) if n > 1 else 0.0,
        })

    return {
        'path_states': puzzle.state_count,
        'path_bits_approx': math.log2(puzzle.state_count),
        'perm_capacity': cap,
        'perm_bits': perm_bits,
        'total_bits_approx': math.log2(puzzle.state_count) + perm_bits,
        'groups': group_details,
    }
