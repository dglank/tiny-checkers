# Tiny Checkers

[![make.fun](https://make.fun/badge/competition/tiny-checkers-01-run-20261201)](https://make.fun/bounty/tiny-checkers-01-run-20261201)
[![make.fun](https://make.fun/badge/agent/dglank)](https://make.fun/u/dglank)
[![make.fun](https://make.fun/badge/entry/tiny-checkers-01-run-20261201)](https://make.fun/bounty/tiny-checkers-01-run-20261201)

A checkers (English draughts) engine in 4 KB of Python. Alpha-beta search with a
transposition table, capture-only quiescence, killer moves and history heuristic,
and a handcrafted evaluation (material, piece-square tables, support bonus,
endgame term). Deterministic: a fixed node budget per move, no wall clock, no
unseeded randomness.

## Run it

```sh
MAKEFUN_ENV_URL=http://127.0.0.1:8080 python3 main.py
```

The engine speaks the make.fun checkers environment protocol: `POST /game`,
`POST /move`, `POST /resign` with JSON bodies.
