"""Headless fuzz tester: plays each level with random valid quadratics and
reports exceptions and stuck states (Frogo cannot move or never settles)."""
import os, sys, random, math, importlib.util, traceback, collections
os.environ['SDL_VIDEODRIVER'] = 'dummy'; os.environ['SDL_AUDIODRIVER'] = 'dummy'
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), '..', 'src', 'main.py')
EPISODES = int(sys.argv[2]) if len(sys.argv) > 2 else 6
ONLY = sys.argv[3].split(',') if len(sys.argv) > 3 else None
spec = importlib.util.spec_from_file_location('game_main', SRC)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import pygame
DT = 1/60
surf = pygame.Surface((m.W, m.H))

def busy(g):
    return g.jumping or g.recovering or g.landing_animation > 0 or getattr(g, 'lily_climb', 0) > 0

def random_equation(g, rng):
    x0, y0 = g.world_x(g.frog_x), g.world_y(g.frog_y)
    mode = g.level['mode']
    sign = {'negative': -1, 'positive': 1}.get(mode, rng.choice((-1, 1)))
    h = x0 + rng.uniform(0.4, 16) * (1 if rng.random() < .9 else -1)
    k = y0 - sign * rng.uniform(0.5, 12)
    if abs(x0 - h) < 1e-3: return None
    a = (y0 - k) / (x0 - h) ** 2
    if not 0.002 <= abs(a) <= 50: return None
    return a, h, k

def try_launch(g, rng, tries=300):
    for _ in range(tries):
        eq = random_equation(g, rng)
        if eq is None: continue
        for box, v in zip(g.inputs, eq): box.value = f'{v:.4f}'
        g.plot(silent=True)
        g.plot(silent=True, validate_launch=True)
        if g.curve_valid:
            g.launch()
            if g.jumping or g.lily_climb > 0 if g.level.get('lily') else g.jumping:
                return True
    return False

def run_level(idx, entry, seed):
    rng = random.Random(seed)
    g = m.Game(); g.enter_sequence(idx, preview=True); g.level_fade = 0
    issues = []
    launches = 0
    for step in range(60 * 240):  # 4 minutes of game time max
        if g.mode not in ('level', 'level_complete', 'stairs_descent', 'window_escape'):
            return 'completed', launches, issues
        if g.sequence_index != idx:
            return 'completed', launches, issues
        if g.mode == 'level' and getattr(g, 'trap', None):
            g.trap_answer = g.trap['answer']; g.submit_trap()
        if g.mode == 'level' and not busy(g) and not getattr(g, 'trap', None):
            if launches >= 40:
                return 'gave_up', launches, issues
            if not try_launch(g, rng):
                issues.append(f'NO VALID LAUNCH from ({g.frog_x:.0f},{g.frog_y:.0f}) landed_on={getattr(g.landed_on,"spec",{}).get("name")} msg={g.jump_reason!r}')
                return 'stuck', launches, issues
            launches += 1
            busy_time = 0
        g.update(DT)
        if busy(g):
            busy_time = locals().get('busy_time', 0) + DT
            if busy_time > 25:
                issues.append(f'BUSY >25s jumping={g.jumping} recovering={g.recovering} pos=({g.frog_x:.0f},{g.frog_y:.0f})')
                return 'stuck', launches, issues
        if g.mode == 'level' and not busy(g) and not (-80 < g.frog_x < m.W + 80 and -80 < g.frog_y < m.H + 80):
            issues.append(f'OFFSCREEN at rest ({g.frog_x:.0f},{g.frog_y:.0f})')
            return 'stuck', launches, issues
        if step % 30 == 0:
            g.draw(surf)
    return 'timeout', launches, issues

results = collections.defaultdict(list)
for idx, entry in enumerate(m.GAME_SEQUENCE):
    if entry['type'] != 'level': continue
    if ONLY and entry['id'] not in ONLY: continue
    for ep in range(EPISODES):
        try:
            out = run_level(idx, entry, ep * 7919 + idx)
        except Exception:
            out = ('EXCEPTION', 0, [traceback.format_exc(limit=4)])
        results[entry['id']].append(out)
for lid, outs in results.items():
    summary = collections.Counter(o[0] for o in outs)
    print(f'{lid:16s} {dict(summary)}  launches={[o[1] for o in outs]}')
    for o in outs:
        for issue in o[2][:2]:
            print('    ', issue.strip().replace('\n', '\n     '))
