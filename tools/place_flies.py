"""Find a bonus-fly spot for each level, at whole-number graph coordinates.

A spot qualifies when the parabola with its vertex at the fly and passing
through Frogo's start is a valid first jump that actually reaches the fly in
the real game. Among those, prefer jumps that also land without a bump, a
vertex that differs from the pre-filled first jump, and a moderate a.
Usage: python tools/place_flies.py src/main.py [--verify]
"""
import os, sys, importlib.util
os.environ['SDL_VIDEODRIVER'] = 'dummy'; os.environ['SDL_AUDIODRIVER'] = 'dummy'
spec = importlib.util.spec_from_file_location('game_main', sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
VERIFY = '--verify' in sys.argv

def busy(g):
    return g.jumping or g.recovering or g.landing_animation > 0 or getattr(g, 'lily_climb', 0) > 0

def trial(idx, lid, h, k):
    g = m.Game(); g.enter_sequence(idx, preview=True); g.level_fade = 0
    default = tuple(float(b.value) for b in g.inputs)
    x0, y0 = g.world_x(g.frog_x), g.world_y(g.frog_y)
    if abs(x0 - h) < 4: return None  # not right next to Frogo: keep the fly a real target
    a = (y0 - k) / (x0 - h) ** 2
    m.BONUS_FLIES[lid] = (h, k)
    for b, v in zip(g.inputs, (a, h, k)): b.value = f'{v:.6f}'
    g.plot(silent=True); g.launch()
    if not g.jumping: return None
    for _ in range(60 * 20):
        g.update(1/60)
        if g.sequence_index != idx or g.mode != 'level' or not busy(g) or g.trap: break
    if not g.fly_caught: return None
    return dict(a=a, bumps=g.mistakes, default=default, done=g.sequence_index != idx or g.mode != 'level')

found = {}
for idx, entry in enumerate(m.GAME_SEQUENCE):
    if entry['type'] != 'level': continue
    lid = entry['id']
    if VERIFY:
        if lid in m.BONUS_FLIES:
            h, k = m.BONUS_FLIES[lid]
            r = trial(idx, lid, h, k)
            print(f'{lid:15s} fly ({h:g}, {k:g}):', 'OK' if r else 'NOT REACHABLE', r and f"a={r['a']:.3f} bumps={r['bumps']}")
        continue
    best = None
    for h in range(-15, 16):
        for k in range(-9, 9):
            px, py = m.world_to_screen(h, k)
            if py < 95 or py > m.H - 40 or px < 60 or px > m.W - 60: continue
            if px > 800 and py < 130: continue  # keep clear of the equation panel
            r = trial(idx, lid, h, k)
            if r is None: continue
            da, dh, dk = r['default']
            novelty = abs(h - dh) + abs(k - dk)
            score = (r['bumps'] == 0) * 10 + r['done'] * 3 + min(novelty, 6) + (0.03 <= abs(r['a']) <= 1.5) * 2
            if best is None or score > best[0]:
                best = (score, h, k, r)
    m.BONUS_FLIES.pop(lid, None)
    if best:
        found[lid] = (best[1], best[2])
        print(f"{lid:15s} fly at ({best[1]}, {best[2]})  a={best[3]['a']:.3f} bumps={best[3]['bumps']} finishes={best[3]['done']}")
    else:
        print(f'{lid:15s} no reachable fly spot')
if not VERIFY:
    print('BONUS_FLIES =', found)
