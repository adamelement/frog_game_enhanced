"""Screenshot chosen stages headlessly: python tools/shots.py src/main.py OUTDIR id1,id2"""
import os, sys, importlib.util
os.environ['SDL_VIDEODRIVER']='dummy'; os.environ['SDL_AUDIODRIVER']='dummy'
spec=importlib.util.spec_from_file_location('game_main', sys.argv[1]); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import pygame
out=sys.argv[2]; ids=sys.argv[3].split(',')
surf=pygame.Surface((m.W,m.H))
for i,e in enumerate(m.GAME_SEQUENCE):
    key=e.get('id',e['type'])
    if key not in ids: continue
    g=m.Game(); g.enter_sequence(i,preview=True); g.level_fade=0; g.message_until=0
    if g.mode=='box': g.box.update(10); g.box.start_questions()
    if g.mode=='pike':
        for _ in range(300): g.update(1/60)
    if g.mode=='level': g.plot(silent=True)
    g.draw(surf); pygame.image.save(surf, os.path.join(out, f'{key}.png'))
