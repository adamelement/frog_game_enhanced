"""Draw every collision outline over the level art: python tools/collision_view.py src/main.py OUTDIR [ids]"""
import os, sys, importlib.util
os.environ['SDL_VIDEODRIVER']='dummy'; os.environ['SDL_AUDIODRIVER']='dummy'
spec=importlib.util.spec_from_file_location('game_main', sys.argv[1]); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
import pygame
out=sys.argv[2]; ids=sys.argv[3].split(',') if len(sys.argv)>3 else None
for i,e in enumerate(m.GAME_SEQUENCE):
    if e['type']!='level' or (ids and e['id'] not in ids): continue
    g=m.Game(); g.enter_sequence(i,preview=True); g.level_fade=0; g.message_until=0; g.grid_on=False
    surf=pygame.Surface((m.W,m.H)); g.draw(surf)
    for ob in g.obstacles:
        polys=ob.spec.get('polygons') or ([ob.spec['polygon']] if ob.spec.get('polygon') else [])
        for p in polys: pygame.draw.lines(surf,(255,40,40),True,p,2)
        if not polys:
            mask=m.images.mask(ob.frame_image(),(ob.w,ob.h)) if ob.spec.get('collision')=='mask' else None
            if mask:
                for pt in mask.outline(): surf.set_at((ob.rect.x+pt[0],ob.rect.y+pt[1]),(255,40,40))
            else: pygame.draw.rect(surf,(255,40,40),ob.rect,2)
        if ob.spec.get('landing'):
            l,r,y=ob.spec['landing']; pygame.draw.line(surf,(40,255,90),(l,y),(r,y),3)
    pygame.draw.circle(surf,(255,255,0),(round(g.frog_x),round(g.frog_y)),5)
    pygame.image.save(surf, os.path.join(out, f'col_{e["id"]}.png'))
