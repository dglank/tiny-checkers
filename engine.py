# Tiny checkers engine for make.fun (MIT).
# Original design: alpha-beta + transposition table + capture quiescence,
# iterative deepening to a FIXED node budget (never a clock), so every
# replay plays the same moves. English draughts, OpenSpiel dialect:
# compulsory capture, multi-jumps continue, crowning ends the move,
# no flying kings, 40 quiet plies draw, 400 ply cap.
import json
import os
import sys
import urllib.error
import urllib.request

ENV_URL = os.environ.get("MAKEFUN_ENV_URL") or sys.exit("MAKEFUN_ENV_URL missing")
NODES = 22000
MAXD = 40              # iterative-deepening ceiling
MATE = 100000
FILES = "abcdefgh"

# ---- board geometry: squares 0..31, rank = i>>2, file = (i&3)*2 + (rank&1)
# dirs: 0 up-left, 1 up-right, 2 down-left, 3 down-right (up = toward rank 8)
STEP = [[-1] * 4 for _ in range(32)]
JUMP = [[-1] * 4 for _ in range(32)]
for _sq in range(32):
    _r = _sq >> 2
    _f = (_sq & 3) * 2 + (_r & 1)
    for _d, (_dr, _df) in enumerate(((1, -1), (1, 1), (-1, -1), (-1, 1))):
        _r1, _f1 = _r + _dr, _f + _df
        if 0 <= _r1 < 8 and 0 <= _f1 < 8 and (_r1 + _f1) % 2 == 0:
            STEP[_sq][_d] = _r1 * 4 + (_f1 >> 1)
            _r2, _f2 = _r + 2 * _dr, _f + 2 * _df
            if 0 <= _r2 < 8 and 0 <= _f2 < 8:
                JUMP[_sq][_d] = _r2 * 4 + (_f2 >> 1)

# piece codes: 0 empty, 1 black man, 2 black king, 3 white man, 4 white king
# side: 0 black (moves up), 1 white (moves down)
FWD = ((0, 1), (2, 3))          # forward dirs per side
ALLD = (0, 1, 2, 3)

# ---- evaluation tables (own design; values in centipawns, man = 100)
MANV, KINGV = 100, 175
PSTM = [0] * 32                 # black man table
PSTK = [0] * 32                 # black king table
for _sq in range(32):
    _r = _sq >> 2
    _f = (_sq & 3) * 2 + (_r & 1)
    _v = (0, 2, 6, 12, 20, 30, 44, 0)[_r]
    if 2 <= _r <= 5 and 2 <= _f <= 5:
        _v += 3
    if _f == 0 or _f == 7:
        _v -= 2
    if _r == 0:
        _v += 7 if _f in (2, 6) else 4 if _f == 4 else -2 if _f == 0 else 0
    PSTM[_sq] = _v
    PSTK[_sq] = 3 * (min(_f, 7 - _f) + min(_r, 7 - _r)) - 6


def evaluate(b, side):
    """Side-relative score from board b (list of 32 piece codes)."""
    s = 0
    mb = mw = nb = nw = 0
    for sq, p in enumerate(b):
        if p == 1:
            s += MANV + PSTM[sq]
            mb += MANV
            nb += 1
        elif p == 2:
            s += KINGV + PSTK[sq]
            mb += KINGV
            nb += 1
        elif p == 3:
            s -= MANV + PSTM[31 - sq]
            mw += MANV
            nw += 1
        elif p == 4:
            s -= KINGV + PSTK[31 - sq]
            mw += KINGV
            nw += 1
    # endgame: the side ahead grows more ahead as pieces come off
    n = nb + nw
    if n < 24:
        d = mb - mw
        if d:
            s += d * (24 - n) // 16
    # support: a man with a friendly piece diagonally behind it is harder
    # to attack (a capture of it can be answered)
    for sq, p in enumerate(b):
        if p == 1:
            if b[STEP[sq][2]] in (1, 2) or b[STEP[sq][3]] in (1, 2):
                s += 5
        elif p == 3:
            if b[STEP[sq][0]] in (3, 4) or b[STEP[sq][1]] in (3, 4):
                s -= 5
    return s if side == 0 else -s


# ---- Zobrist hashing (fixed LCG, deterministic across runs)
_seed = 0x9E3779B97F4A7C15


def _rnd():
    global _seed
    _seed = (_seed * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
    return _seed


ZOB = [[_rnd() for _ in range(32)] for _ in range(5)]
ZSIDE = _rnd()


def hash_board(b, side):
    h = ZSIDE if side else 0
    for sq, p in enumerate(b):
        if p:
            h ^= ZOB[p][sq]
    return h


# ---- move generation. A move is (path, caps): path = tuple of squares,
# caps = tuple of jumped squares. Quiet move: caps == ().
def _caps(b, side, sq, path, caps, out):
    piece = b[sq]
    king = piece == 2 or piece == 4
    for d in ALLD if king else FWD[side]:
        mid = STEP[sq][d]
        land = JUMP[sq][d]
        if mid < 0 or land < 0 or b[land]:
            continue
        t = b[mid]
        if not t or (t < 3) == (side == 0):
            continue
        b[land] = piece
        b[sq] = 0
        b[mid] = 0
        path.append(land)
        caps.append(mid)
        crown = (piece == 1 and land >= 28) or (piece == 3 and land < 4)
        if crown:
            out.append((tuple(path), tuple(caps)))
        else:
            n0 = len(out)
            _caps(b, side, land, path, caps, out)
            if len(out) == n0:
                out.append((tuple(path), tuple(caps)))
        path.pop()
        caps.pop()
        b[mid] = t
        b[sq] = piece
        b[land] = 0


def gen_moves(b, side):
    """All legal moves for side; captures only when any exist."""
    caps = []
    for sq, p in enumerate(b):
        if p and (p < 3) == (side == 0):
            _caps(b, side, sq, [sq], [], caps)
    if caps:
        return caps
    out = []
    for sq, p in enumerate(b):
        if not p or (p < 3) != (side == 0):
            continue
        king = p == 2 or p == 4
        for d in ALLD if king else FWD[side]:
            t = STEP[sq][d]
            if t >= 0 and not b[t]:
                out.append(((sq, t), ()))
    return out


def do_move(b, mv, h):
    """Apply move; return (captured pieces, crowned, new hash)."""
    path, caps = mv
    piece = b[path[0]]
    h ^= ZOB[piece][path[0]]
    taken = []
    for c in caps:
        t = b[c]
        taken.append(t)
        b[c] = 0
        h ^= ZOB[t][c]
    b[path[0]] = 0
    crown = (piece == 1 and path[-1] >= 28) or (piece == 3 and path[-1] < 4)
    np = piece + 1 if crown else piece
    b[path[-1]] = np
    h ^= ZOB[np][path[-1]] ^ ZSIDE
    return taken, crown, h


def undo_move(b, mv, taken, crown):
    path, caps = mv
    piece = b[path[-1]]
    b[path[-1]] = 0
    b[path[0]] = piece - 1 if crown else piece
    for c, t in zip(caps, taken):
        b[c] = t


# ---- search
class Abort(Exception):
    pass


TT = {}
KILLER = [[None, None] for _ in range(128)]
HIST = [[[0] * 32 for _ in range(32)] for _ in range(2)]
nodes = 0


def order_moves(moves, tt_move, side, ply):
    def key(mv):
        path, caps = mv
        if mv == tt_move:
            return 1 << 30
        s = 0
        if caps:
            s += 20000 + 100 * len(caps)
        if (path[-1] >= 28 and side == 0) or (path[-1] < 4 and side == 1):
            s += 5000
        k = KILLER[ply]
        if mv == k[0]:
            s += 4000
        elif mv == k[1]:
            s += 3000
        s += HIST[side][path[0]][path[-1]]
        return s

    return sorted(moves, key=key, reverse=True)


def quiesce(b, alpha, beta, side, ply, quiet):
    global nodes
    nodes += 1
    if nodes > NODES:
        raise Abort
    if quiet >= 40:
        return 0
    caps = []
    for sq, p in enumerate(b):
        if p and (p < 3) == (side == 0):
            _caps(b, side, sq, [sq], [], caps)
    if not caps:
        return evaluate(b, side)
    caps = order_moves(caps, None, side, ply)
    for mv in caps:
        taken, crown, h2 = do_move(b, mv, 0)
        try:
            v = -quiesce(b, -beta, -alpha, 1 - side, ply + 1, 0)
        except Abort:
            undo_move(b, mv, taken, crown)
            raise
        undo_move(b, mv, taken, crown)
        if v >= beta:
            return beta
        if v > alpha:
            alpha = v
    return alpha


def search(b, depth, alpha, beta, side, ply, quiet, h):
    global nodes
    nodes += 1
    if nodes > NODES:
        raise Abort
    if quiet >= 40:
        return 0
    if depth <= 0:
        return quiesce(b, alpha, beta, side, ply, quiet)
    ent = TT.get((h, quiet))
    tt_move = None
    if ent and ent[0] >= depth:
        _d, flag, val, bm = ent
        tt_move = bm
        if flag == 0:
            return val
        if flag == 1 and val >= beta:
            return val
        if flag == 2 and val <= alpha:
            return val
    moves = gen_moves(b, side)
    if not moves:
        return -MATE + ply
    moves = order_moves(moves, tt_move, side, ply)
    best = -MATE
    best_mv = None
    a = alpha
    for mv in moves:
        taken, crown, h2 = do_move(b, mv, h)
        try:
            v = -search(b, depth - 1, -beta, -a, 1 - side, ply + 1,
                        0 if mv[1] else quiet + 1, h2)
        except Abort:
            undo_move(b, mv, taken, crown)
            raise
        undo_move(b, mv, taken, crown)
        if v > best:
            best = v
            best_mv = mv
        if v > a:
            a = v
            if a >= beta:
                if not mv[1]:
                    k = KILLER[ply]
                    if mv != k[0]:
                        k[1] = k[0]
                        k[0] = mv
                    HIST[side][mv[0][0]][mv[0][-1]] += depth * depth
                break
    if best <= alpha:
        flag = 2
    elif best >= beta:
        flag = 1
    else:
        flag = 0
    TT[(h, quiet)] = (depth, flag, best, best_mv)
    return best


def root_move(b, side, quiet):
    """Iterative deepening to the fixed node budget; returns move tuple."""
    global nodes
    moves = gen_moves(b, side)
    if len(moves) == 1:
        return moves[0]
    h = hash_board(b, side)
    best = moves[0]
    nodes = 0
    for depth in range(1, MAXD + 1):
        try:
            v = search(b, depth, -MATE, MATE, side, 0, quiet, h)
            ent = TT.get((h, quiet))
            if ent and ent[3] is not None:
                best = ent[3]
            if abs(v) > MATE - 100:
                break
        except Abort:
            break
    return best


# ---- env protocol
def post(path, body):
    req = urllib.request.Request(
        ENV_URL + path,
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        e.read()
        raise


def parse_pos(position):
    """Position string -> (board list, side, quiet plies)."""
    parts = position.split()
    mp = {".": 0, "b": 1, "B": 2, "w": 3, "W": 4}
    b = [mp[c] for c in parts[0]]
    side = 0 if parts[1] == "b" else 1
    quiet = int(parts[2]) if len(parts) > 2 else 0
    return b, side, quiet


def move_str(mv):
    out = []
    for sq in mv[0]:
        r = sq >> 2
        f = (sq & 3) * 2 + (r & 1)
        out.append(FILES[f] + str(r + 1))
    return "".join(out)


def parse_env_move(s):
    """Env move string -> (path, caps) move tuple."""
    path = []
    for i in range(0, len(s), 2):
        f = FILES.index(s[i])
        r = int(s[i + 1]) - 1
        path.append(r * 4 + (f >> 1))
    caps = []
    for a, c in zip(path, path[1:]):
        if abs((a >> 2) - (c >> 2)) == 2:
            ra, rb = a >> 2, c >> 2
            fa = (a & 3) * 2 + (ra & 1)
            fb = (c & 3) * 2 + (rb & 1)
            caps.append(((ra + rb) // 2) * 4 + (((fa + fb) // 2) >> 1))
    return (tuple(path), tuple(caps))


FALLBACKS = 0

while True:
    g = post("/game", {})
    if g["status"] == "done":
        break
    while g["status"] == "your_move":
        b, side, quiet = parse_pos(g["position"])
        my_moves = gen_moves(b, side)
        env_legal = set(g["legal_moves"])
        if not my_moves:
            FALLBACKS += 1
            mv = parse_env_move(g["legal_moves"][0])
        else:
            mv = root_move(b, side, quiet)
            if move_str(mv) not in env_legal:
                FALLBACKS += 1
                mine = {move_str(m): m for m in my_moves}
                pick = next((m for m in g["legal_moves"] if m in mine), None)
                mv = mine[pick] if pick else parse_env_move(g["legal_moves"][0])
        try:
            g = post("/move", {"game": g["game"], "move": move_str(mv)})
        except urllib.error.HTTPError:
            FALLBACKS += 1
            g = post("/move", {"game": g["game"], "move": g["legal_moves"][0]})
    print(f"game {g['game']}: {g['outcome']} by {g['reason']}", file=sys.stderr)
print(f"done: {g.get('wins')} won, {g.get('draws')} drawn, {g.get('losses')} lost; fallbacks={FALLBACKS}",
      file=sys.stderr)
