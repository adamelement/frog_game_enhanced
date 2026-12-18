# Frog Quadratics

A pygame adventure for practicing quadratics in vertex form, y = a(x - h)² + k.

## Layout
- `src/main.py` – the whole game (levels, questions and story are configured near the top).
- `src/assets/` – images and sounds.
- `tools/` – headless test helpers (they need `pip install pygame numpy`):
  - `fuzz.py` – plays every level with random valid jumps and reports crashes or a stuck Frogo.
  - `playthrough.py` – plays the whole game start to finish.
  - `place_flies.py` – finds and verifies the bonus-fly spots (`--verify` re-checks `BONUS_FLIES`).
  - `make_sounds.py` – regenerates the synthesized star and fly sounds.

## Run
    pip install pygame
    python src/main.py

## Build for the browser
    pip install pygbag
    python -m pygbag --build src

Set `DEV_MODE = True` in `main.py` to enable the round-skipping shortcuts (F5–F11, Shift+3..6).
