"""Play the whole game headlessly, start to ending, using the real update loop.
Cutscenes run in full; quizzes are answered; levels are solved by random valid jumps."""
import os, sys, random, importlib.util
os.environ['SDL_VIDEODRIVER']='dummy'; os.environ['SDL_AUDIODRIVER']='dummy'
OUT=sys.argv[2] if len(sys.argv)>2 else 'ending.png'
spec=importlib.util.spec_from_file_location('fz', os.path.join(os.path.dirname(__file__),'fuzz.py'))
sys.argv=[sys.argv[0], sys.argv[1] if len(sys.argv)>1 else 'src/main.py', '0']
fz=importlib.util.module_from_spec(spec); spec.loader.exec_module(fz); m=fz.m
import pygame
rng=random.Random(11); g=m.Game(); surf=pygame.Surface((m.W,m.H))
last=None; launches=0
for frame in range(60*60*40):
    if g.mode=='ending': break
    if (g.mode,g.sequence_index)!=last:
        last=(g.mode,g.sequence_index); launches=0
        print(f'{frame/60:7.1f}s  entry {g.sequence_index:2d} {g.mode:12s} {m.GAME_SEQUENCE[g.sequence_index].get("id","")}')
    if g.mode=='instructions': g.advance()
    elif g.mode=='scene' and m.GAME_SEQUENCE[g.sequence_index].get('id')=='lake_arrival' and frame%60==0: g.lake_arrival.start_jump()
    elif g.mode=='box':
        b=g.box
        if b.stage in ('choice','box_fail'): b.start_questions()
        elif b.stage=='question': b.answer=b.questions[b.q_index]['answer']; b.submit_answer()
        elif b.stage=='escaped': g.advance()
        elif b.stage=='feedback': b.feedback_until=0
    elif g.mode=='pike' and g.pike.phase=='quiz':
        g.pike.choose(g.pike.order.index(g.pike.current()[2]))
    elif g.mode=='level' and g.level_fade<=0 and not fz.busy(g):
        if g.trap: g.trap_answer=g.trap['answer']; g.submit_trap()
        elif launches>=150: print('   could not finish level, restarting'); g.restart_level(); launches=0
        else:
            launches+=1
            if not fz.try_launch(g,rng): print('   NO VALID LAUNCH', g.frog_x, g.frog_y); break
    g.update(1/60); g.audio.update(g)
    if frame%20==0: g.draw(surf)
print('final mode', g.mode, 'stars', g.total_stars(), 'rounds recorded', len(g.round_results))
g.draw(surf); pygame.image.save(surf, OUT)
