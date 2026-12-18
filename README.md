# Frog Quadratics

A pygame adventure for practicing quadratics in vertex form, y = a(x - h)² + k.

## Layout
- `src/main.py` – the whole game (levels, questions and story are configured near the top).
- `src/assets/images/` – still pictures, level backgrounds and in-level animations (frog jump/swim/climb, fish, turtle, plant, net, pike).
- `src/assets/transition_images/` – the story scenes between rounds (tornado, capture, box escape, car ride, lake jump, sailboard ride).
- `src/assets/sounds/` – music and sound effects.

### Animations
Every animation is a set of numbered files: `name_01.jpg`, `name_02.jpg`, … (`name_1.jpg` also works).
Add or remove frames and the game counts them automatically — nothing in the code needs changing.
Story parts keep their total length (the sailboard ride, lake jump and box escape spread their time over the images);
car-ride clips play each image for a set time, so extra images make a clip longer.
The frog's jump (`frog_frame_N`) is shared out in order: first 30% crouch, next 20% push-off, one flying pose, the rest landing.
Optional bonus artwork: `fly.png` and `water_bug.png` (or numbered `fly_1.png`, `fly_2.png` … to animate).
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

## Teacher / developer shortcuts
Set `DEV_MODE = True` in `main.py` (keep it `False` for the student build). Then:
- `]` – next stage (round or story scene), `[` – previous stage
- `\` – list of all 21 stages; click one to go straight there (Esc closes)
- `C` (or F5) – collision view in any round: red = bump shapes, green = landing surfaces and goals, blue = Frogo, plus each object's name and position and the mouse position in pixels
- older keys still work: Shift+3 Round 8, Shift+4 pike quiz, Shift+5 sailboard ride, Shift+6 Round 9.
