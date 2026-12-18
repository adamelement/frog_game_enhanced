"""Count how many jumps land on the car roof in the outdoor round, from several spots."""
import os, sys, importlib.util, itertools
os.environ['SDL_VIDEODRIVER']='dummy'; os.environ['SDL_AUDIODRIVER']='dummy'
spec=importlib.util.spec_from_file_location('game_main', sys.argv[1]); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
idx=next(i for i,e in enumerate(m.GAME_SEQUENCE) if e.get('id')=='outdoor_escape')
def busy(g): return g.jumping or g.recovering or g.landing_animation>0
stats={}
for start_x in (480, 600, 640):
    land=crash=other=0
    for a in (-0.1,-0.15,-0.2,-0.3,-0.45,-0.7,-1.0):
        for dh in [i*0.25 for i in range(2,60)]:
            g=m.Game(); g.enter_sequence(idx,preview=True); g.level_fade=0
            g.frog_x=float(start_x)
            x0,y0=g.world_x(g.frog_x),g.world_y(g.frog_y); h=x0+dh; k=y0-a*(x0-h)**2
            for b,v in zip(g.inputs,(a,h,k)): b.value=f'{v:.4f}'
            g.plot(silent=True); g.launch()
            if not g.jumping: continue
            for _ in range(60*10):
                g.update(1/60)
                if not busy(g): break
            name=getattr(g.landed_on,'spec',{}).get('name')
            if name=='blue_car': land+=1
            elif g.mistakes: crash+=1
            else: other+=1
    stats[start_x]=(land,crash,other)
print({k:f'roof {v[0]}, bumps {v[1]}, other {v[2]}' for k,v in stats.items()})
