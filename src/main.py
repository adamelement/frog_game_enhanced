"""FROG QUADRATICS - single-file, configurable Pygame prototype.

Run locally: pip install pygame; python main.py
Browser: python -m pygbag .
Artwork is OPTIONAL. assets/ has three folders: images/ (stills, backgrounds and
in-level animations), transition_images/ (story scenes between rounds) and
sounds/. Animations are numbered files - name_01.png, name_02.png ... (any
number of images, with or without the leading zero); add or delete frames and
the game counts them automatically.
All scene/level/question content is editable near the top of this file.

Controls: mouse to edit boxes and buttons; TAB changes box; ENTER plots;
J launches; G toggles grid; R restarts round; ESC opens/closes menu;
SPACE skips a cutscene. The plot must pass through the frog's current
position; this is checked on ENTER. Quadratic coordinates are world units.
"""
import asyncio
import math
import os
import random
import re
import sys
from dataclasses import dataclass

import pygame

# =========================== EDITABLE CONFIGURATION ==========================
W, H = 1100, 660
DEV_MODE = False  # True enables teacher/developer shortcuts: ] next stage, [ previous stage,
                  # \ stage list (click any round or scene), C collision view, plus F6-F11 and Shift+3..6
FPS = 60
SIMULATED_GRAVITY = 25.0  # World units/s^2, downward for jumps and upward for controlled dives.
GROUND_Y = 515
SCALE = H // 20  # 33 pixels per unit; visible y range -10 to +10.
ORIGIN_X, ORIGIN_Y = W // 2, H // 2  # (0, 0) centered in the graph area
START_X = 105
EXIT_X = W - 5
ASSET_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets')
# Artwork and audio live in these sub-folders of assets/ (any nested folder also works):
#   images/            still pictures, level backgrounds and in-level animations
#   transition_images/ the story scenes played between rounds
#   sounds/            music and sound effects
ASSET_FOLDERS = ('images', 'transition_images', 'sounds')
IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.webp', '.bmp')
LEGACY_PREFIXES = (
    ('fish_idle_', 'water_fish_idle_'),
    ('net_sway_', 'water_net_sway_'),
    ('plant_idle_', 'water_plant_idle_'),
    ('turtle_idle_exact_', 'water_turtle_relaxed_'),
    ('turtle_idle_exact_', 'turtle_relaxed_'),
    ('lake_jump_', 'lake_jump_exact_'),
)
_asset_index = None
_frame_cache = {}


def asset_index():
    """Map every file name under assets/ (all folders) to its full path."""
    global _asset_index
    if _asset_index is None:
        exact, lower = {}, {}
        for root, dirs, files in os.walk(ASSET_DIR):
            dirs.sort()
            for name in sorted(files):
                path = os.path.join(root, name)
                exact.setdefault(name, path)
                lower.setdefault(name.lower(), path)
        _asset_index = (exact, lower)
    return _asset_index


def asset_path(filename):
    """Find a file in any assets/ folder; accepts earlier package names too."""
    alternatives = [filename]
    for original, legacy in LEGACY_PREFIXES:
        if filename.startswith(original):
            alternatives.append(legacy + filename[len(original):])
    if filename == 'silver_hull.png':
        alternatives.append('a_clean_isolated_png_style_cutout_of_a_small_motor.png')
    exact, lower = asset_index()
    for name in alternatives:
        if name in exact:
            return exact[name]
    for name in alternatives:
        if name.lower() in lower:
            return lower[name.lower()]
    # A picture saved with another ending (park_pond.jpg instead of park_pond.png) still counts.
    stem, ext = os.path.splitext(filename)
    if ext.lower() in IMAGE_EXTENSIONS:
        for other in IMAGE_EXTENSIONS:
            if (stem + other).lower() in lower:
                return lower[(stem + other).lower()]
    return os.path.join(ASSET_DIR, 'images', filename)


def frame_names(prefix):
    """All numbered images of one animation, in number order.

    'frog_swim' finds frog_swim_01.png, frog_swim_2.png, frog_swim_10.jpg ...
    Add or delete numbered files and every animation adjusts automatically."""
    if prefix not in _frame_cache:
        prefixes = [prefix] + [legacy + prefix[len(original):] for original, legacy in LEGACY_PREFIXES
                               if (prefix + '_').startswith(original)]
        found = {}
        exact, _ = asset_index()
        for option in prefixes:
            pattern = re.compile(re.escape(option) + r'[_ -]?(\d+)(\.[a-z]+)$', re.IGNORECASE)
            for name in exact:
                match = pattern.match(name)
                if match and match.group(2).lower() in IMAGE_EXTENSIONS:
                    found.setdefault(int(match.group(1)), name)
            if found:
                break
        _frame_cache[prefix] = [found[number] for number in sorted(found)]
    return _frame_cache[prefix]


def frame_count(prefix, default=1):
    return len(frame_names(prefix)) or default


def frame_name(prefix, number):
    """The number-th image (1 = first) of an animation, wrapping around."""
    names = frame_names(prefix)
    if not names:
        return f'{prefix}_{number:02d}.png'
    return names[(number - 1) % len(names)]


def cycle_frame(prefix, milliseconds_per_frame, offset=0):
    """Name of the image to show now for a looping animation."""
    return frame_name(prefix, 1 + (pygame.time.get_ticks() // milliseconds_per_frame + offset))


def spread_durations(base, count):
    """Per-image timings for `count` images that keep the shape and total of `base`."""
    if count <= 0:
        return []
    if count == len(base):
        return list(base)
    picked = [base[min(len(base) - 1, i * len(base) // count)] for i in range(count)]
    scale = sum(base) / max(1e-9, sum(picked))
    return [t * scale for t in picked]

INK = (27, 48, 68)
BLUE = (34, 113, 183)
GREEN = (43, 147, 101)
RED = (192, 66, 64)

# Level artwork uses screen pixels; the graph has (0,0) at ORIGIN_X,ORIGIN_Y.
# ALL mathematical trajectories use world units and the SAME x/y SCALE.
# Obstacles use their bottom-left (x, bottom) pixel position and pixel size.
# If a named image is absent, a colored placeholder is drawn instead.
LEVELS = {
    'practice': dict(title='Free Practice', theme='practice', mode='both',
        background=None, obstacles=[], intro='Plot a quadratic and practice jumping. R resets Frogo.'),
    'park_1': dict(title='Park: First Steps', theme='park', mode='negative',
        background='park_background.png', obstacles=[
            dict(name='fallen_log', image='fallen_log.png', x=375, bottom=GROUND_Y, w=180, h=76, collision='mask', landable=True),
            dict(name='rock', image='rock.png', x=755, bottom=GROUND_Y, w=180, h=106, collision='mask', landable=False)],
        intro='Enter a negative a-value to jump OVER obstacles.'),
    'park_2': dict(title='Park: Playground', theme='park', mode='negative',
        background='tire_swing_background.png', obstacles=[],
        ground_y=610, tire_gate=dict(x=742, top=195, bottom=455, left=570, right=950, far=825),
        intro='Choose a quadratic that takes Frogo through the tire.'),
    'bedroom_escape': dict(title='Bedroom: Reach the Stairs', theme='city', mode='negative',
        background='bedroom_escape.png', start_x=290, goal=(835, 325, 1060, 450), obstacles=[
            dict(name='shoes', image=None, embedded=True, x=406, bottom=540, w=287, h=103,
                 collision='polygon', landable=False,
                 polygon=[(407,533),(409,514),(416,502),(429,494),(446,484),(460,470),
                          (475,460),(482,449),(494,439),(507,439),(520,447),(533,446),
                          (545,443),(552,451),(554,457),(565,449),(575,450),(585,441),
                          (599,439),(610,445),(620,459),(635,469),(649,484),(669,493),
                          (683,502),(690,514),(691,524),(681,529),(652,533),(610,533),
                          (575,528),(555,524),(535,532),(493,537),(450,538),(422,536)])],
        intro='Jump over the shoes and descend into the open doorway.'),
    'kitchen': dict(title='Kitchen: Open Window', theme='city', mode='negative',
        background='kitchen_escape.png', start_x=180, ground_y=610,
        window_goal=(950, 55, 1060, 195), obstacles=[
            dict(name='stool', image=None, embedded=True, x=485, bottom=580, w=199, h=212,
                 collision='polygon', landable=True, landing=(519,645,370),
                 polygons=[[(505,395),(508,386),(521,377),(546,371),(582,368),
                            (619,371),(645,378),(658,388),(661,398),(655,407),
                            (655,418),(641,424),(525,424),(509,419),(509,407)],
                           [(521,421),(539,424),(506,559),(486,559)],
                           [(565,423),(589,424),(587,578),(562,580)],
                           [(627,423),(647,421),(682,561),(660,564)],
                           [(602,424),(615,424),(615,542),(602,545)],
                           [(514,495),(566,505),(566,519),(511,509)],
                           [(586,505),(655,493),(659,507),(586,520)],
                           [(536,484),(602,477),(602,490),(532,498)]]),
            dict(name='counter', image=None, embedded=True, x=684, bottom=610, w=416, h=380,
                 collision='polygon', landable=True, landing=(696,1100,230),
                 polygon=[(684,235),(1100,228),(1100,530),(696,510),(696,250),(684,250)])],
        intro='Land on the stool and counter, then jump through the window.'),
    'outdoor_escape': dict(title='Outside: Reach the Car', theme='city', mode='negative',
        background='outdoor_escape.jpg', start_x=65, ground_y=552, outdoor=True,
        obstacles=[
            dict(name='bicycle', image=None, embedded=True, x=148, bottom=557, w=285, h=199,
                 collision='polygon', polygon=[(150,500),(166,450),(225,429),(225,390),(275,390),(311,359),(343,363),(360,425),(405,438),(430,478),(430,550),(150,550)]),
            dict(name='hydrant', image=None, embedded=True, x=690, bottom=554, w=97, h=166,
                 collision='polygon', polygon=[(690,452),(705,445),(705,425),(715,405),(735,388),(747,388),(762,405),(772,425),(772,445),(786,452),(786,475),(773,480),(773,538),(779,554),(700,554),(700,538),(708,530),(708,480),(690,475)]),
            dict(name='blue_car', image=None, embedded=True, x=795, bottom=600, w=305, h=309,
                 collision='polygon', landable=True, landing=(885,1100,293), landing_margin=4,
                 # The landing surface follows the roof and the upper part of the
                 # rear window, so Frogo has more room to land on the car.
                 landing_profile=[(850,365),(900,325),(950,298),(963,293),(1100,293)],
                 polygon=[(795,439),(805,391),(850,365),(900,325),(950,298),(963,293),(1100,293),(1100,600),(795,540)]),
            dict(name='lower_branch', image=None, embedded=True, x=410, bottom=252, w=600, h=252,
                 collision='polygon', polygon=[(410,158),(455,126),(510,108),(570,101),(630,91),(690,89),(740,96),(790,113),(840,137),(890,158),(940,182),(975,204),(970,211),(930,190),(880,171),(830,151),(780,128),(735,112),(690,108),(635,113),(580,130),(525,145),(470,174),(430,220),(410,245)])],
        intro='Clear the bicycle and hydrant, stay below the branch, then jump off the car roof with a vertex higher than 5.'),
    'city_1': dict(title='City: Escape Route', theme='city', mode='negative',
        background='city_street.png', obstacles=[
            dict(name='crate', image='crate.png', x=490, bottom=GROUND_Y, w=110, h=88, collision='rect', landable=False)],
        intro='Find a path through the city.'),
    'traffic': dict(title='Traffic: Cross Safely', theme='city', mode='negative',
        background='traffic_road.png', obstacles=[
            dict(name='car_left', image='car_blue.png', x=450, bottom=GROUND_Y, w=145, h=65,
                 collision='mask', landable=False, speed=-48, wrap=True, vehicle=True),
            dict(name='car_right', image='car_red.png', x=785, bottom=GROUND_Y, w=145, h=65,
                 collision='mask', landable=False, speed=38, wrap=True, vehicle=True)],
        intro='Two-way traffic! Jump over the cars. Timing matters.'),
    'lake_1': dict(title='Lake: School of Fish', theme='water', mode='positive', underwater=True,
        background='underwater_no_rocks_01.jpg', bg_prefix='underwater_no_rocks', start_x=85, ground_y=140,
        obstacles=[dict(name='fish', image=f'fish_idle_{direction}_01.png', animation=f'fish_idle_{direction}', frame_ms=350,
            x=x, bottom=y, w=w, h=round(w*.40), collision='mask')
            for x,y,w,direction in [(x,y,w,'left') for x,y,w in [(220,205,72),(280,255,85),(350,285,95),(390,220,76),(440,315,100),(485,260,82),(530,195,65),(550,335,95),(610,285,85),(650,235,75),(680,325,92),(735,270,80),(780,215,72),(805,285,85),(865,230,72),(915,185,65),(330,175,62),(700,175,65)]]],
        intro='Dive below the school with one wide positive parabola.'),
    'lake_2': dict(title='Lake: Under the Boat', theme='water', mode='positive', underwater=True,
        background='underwater_background_01.jpg', bg_prefix='underwater_background', start_x=85, ground_y=140,
        obstacles=[dict(name='silver_hull', image='motorboat.png', x=180, bottom=330, w=720, h=360, collision='mask', bob=2),
            dict(name='right_rock', image=None, embedded=True, x=720, bottom=610, w=265, h=145, collision='polygon', polygon=[(720,575),(735,530),(760,500),(800,480),(850,465),(900,470),(945,490),(975,525),(985,585),(950,610),(755,610)])],
        intro='Use a wide dive under the hull, then rise above the rock.'),
    'lake_3': dict(title='Lake: Tight Passages', theme='water', mode='positive', underwater=True,
        background='underwater_no_rocks_01.jpg', bg_prefix='underwater_no_rocks', start_x=85, ground_y=140,
        obstacles=[dict(name='turtle', image='turtle_idle_exact_01.png', animation='turtle_idle_exact', frame_ms=650, x=190, bottom=285, w=250, h=125, collision='mask'),
            dict(name='plant', image='plant_idle_01.png', animation='plant_idle', frame_ms=450, x=463, bottom=H, w=140, h=426, collision='mask', floor_anchored=True),
            dict(name='net', image='net_sway_01.png', animation='net_sway', frame_ms=500, x=660.5, bottom=325, w=130, h=355, collision='mask'),
            dict(name='fish', image='fish_idle_right_01.png', animation='fish_idle_right', frame_ms=350, x=1001.5, bottom=213.25, w=75, h=34, collision='mask'),
            dict(name='fish', image='fish_idle_right_01.png', animation='fish_idle_right', frame_ms=350, x=962, bottom=179, w=75, h=34, collision='mask'),
            dict(name='fish', image='fish_idle_right_01.png', animation='fish_idle_right', frame_ms=350, x=1038, bottom=179, w=75, h=34, collision='mask'),
            dict(name='fish', image='fish_idle_left_01.png', animation='fish_idle_left', frame_ms=350, x=665.5, bottom=365, w=78, h=35, collision='mask'),
            dict(name='fish', image='fish_idle_left_01.png', animation='fish_idle_left', frame_ms=350, x=712.5, bottom=388, w=80, h=36, collision='mask')],
        decorations=[dict(name='northern_pike', image='northern_pike.png', x=955, bottom=H+90, w=330, h=110)],
        intro='Dive under the turtle and net. Rise above the plants.'),
    'sailboard': dict(title='Lake: Reach the Sailboard', theme='water', mode='both', underwater=True,
        background='underwater_no_rocks_01.jpg', bg_prefix='underwater_no_rocks', start_x=680, ground_y=300,
        obstacles=[dict(name='sailboard', embedded=True, image='', x=735, bottom=48, w=365, h=48, collision='polygon', polygon=[(735,0),(1100,0),(1100,48),(805,48),(770,44),(747,31)])], sail_goal=True, intro='Frogo kicked the pike away! Plot a steep parabola up to the sailboard before it returns.'),
    'round9': dict(title='Lake: Jump over the sail', theme='lake', mode='negative',
        background='round9_sailboard_01.jpg', bg_prefix='round9_sailboard', start_x=550, ground_y=430,
        airborne_exit=True, obstacles=[
            dict(name='foot_strap', embedded=True, image='', x=620, bottom=420, w=115, h=43, collision='polygon',
                 polygon=[(620,420),(633,402),(650,386),(673,377),(695,378),(714,390),(735,420)]),
            dict(name='boom', embedded=True, image='', x=742, bottom=535, w=331, h=245, collision='polygon',
                 polygon=[(742,430),(760,390),(784,350),(815,320),(849,300),(884,290),(916,292),(950,307),(981,334),(1012,375),(1040,425),(1073,535),(742,535)])],
        intro='Jump over both arches and fly off the right edge without landing in the water.'),
    'lily_1': dict(title='Lake: Lily Pad Escape', theme='water', mode='both', underwater=True,
        lily=True, background='lilypad_obstacles_01.jpg', bg_prefix='lilypad_obstacles', start_x=35, ground_y=380,
        swim_surface_y=320, lily_rest_y=267, first_pad=(484,684), final_pad=(882,1080),
        intro_text='Dive under the swimmer, surface onto the middle lily pad, then jump to the last pad.',
        obstacles=[
            dict(name='man', embedded=True, image='', x=75, bottom=570, w=405, h=260, collision='polygon',
                 polygon=[(75,310),(210,310),(335,310),(480,310),(480,329),(335,340),(333,380),(398,429),(399,456),(340,488),(354,540),(342,565),(311,540),(300,475),(260,435),(237,470),(211,530),(181,570),(160,552),(174,475),(185,414),(215,365),(205,329),(75,329)]),
            dict(name='school', embedded=True, image='', x=525, bottom=535, w=430, h=200, collision='polygon',
                 polygon=[(600,350),(785,335),(900,350),(940,385),(955,445),(865,485),(850,535),(735,535),(650,510),(570,480),(525,445),(540,390)])],
        intro=''),
    'lily_2': dict(title='Lake: Toward Shore', theme='water', mode='both', underwater=False,
        lily=True, shore=True, intro_text='Dive under the sailboat, then jump high over the reeds toward shore.',
        background='lilypad_sailboat_01.jpg', bg_prefix='lilypad_sailboat', start_x=150, ground_y=330,
        obstacles=[
            dict(name='hull', embedded=True, image='', x=275, bottom=540, w=455, h=540, collision='polygon', polygon=[(365,0),(640,0),(707,225),(730,290),(702,355),(665,415),(610,470),(500,540),(405,490),(330,435),(290,365),(275,290),(285,220)]),
            dict(name='reeds', embedded=True, image='', x=900, bottom=660, w=200, h=550, collision='polygon', polygon=[(900,660),(900,325),(925,215),(950,145),(985,110),(1100,105),(1100,660)])],
        intro=''),
    'forest_1': dict(title='Forest: Almost Home', theme='forest', mode='both',
        background='forest_background.png', obstacles=[
            dict(name='rock', image='rock.png', x=520, bottom=GROUND_Y, w=125, h=92, collision='mask', landable=False)],
        intro='You may now use either positive or negative quadratics.'),
}

# Convertible cinematic: seconds per image; repetitions replay the same files.
CAR_MUSIC = 'car_music.ogg'
AIRBORNE_WIND = 'airborne_wind.ogg'
CAR_AUDIO_FADE = 0.18
CAR_FADE_OUT = 1.2
CAR_FADE_IN = 1.0
CAR_ANIMATIONS = [
    dict(prefix='convertible_drive', frame_duration=0.12, repetitions=5, audio='car', transition='cut'),
    dict(prefix='frog_gliding_trees', frame_duration=0.14, repetitions=4, audio='wind', transition='cut'),
    dict(prefix='convertible_drive', frame_duration=0.12, repetitions=5, audio='car', transition='cut'),
    dict(prefix='frog_gliding_foliage', frame_duration=0.18, repetitions=3, audio='wind', transition='cut'),
    dict(prefix='convertible_drive', frame_duration=0.12, repetitions=5, audio='car', transition='cut'),
    dict(prefix='frog_leaps_toward_car', frame_duration=0.16, repetitions=1, audio='crossfade', transition='cut'),
    dict(prefix='driver_glances', frame_duration=0.22, repetitions=2, audio='car', transition='cut'),
    dict(prefix='frog_talking', frame_duration=2.84/18, repetitions=3, audio='car', transition='cut'),
    dict(prefix='driver_puts_on_sunglasses', frame_duration=0.24, repetitions=1, audio='car', transition='cut'),
    dict(prefix='frogo_and_driver_sunglasses', frame_duration=0.16, repetitions=5, audio='car', transition='cut'),
    dict(prefix='car_no_frog', frame_duration=0.22, repetitions=1, audio='car', transition='cut'),
]

def clip_frames(clip):
    # The number of images is counted from the numbered files in assets/.
    return frame_count(clip['prefix'])

def clip_duration(clip):
    return clip_frames(clip) * clip['frame_duration'] * clip['repetitions'] + clip.get('hold', 0)

# Each entry is a playable level, a story cutscene, or the special box challenge.
# Add, delete or reorder entries here without changing the main game loop.
GAME_SEQUENCE = [
    dict(type='scene', id='tornado_intro'),
    dict(type='instructions'),
    dict(type='level', id='park_1'),
    dict(type='level', id='park_2'),
    dict(type='scene', id='child_capture'),
    dict(type='box'),
    dict(type='level', id='bedroom_escape'),
    dict(type='level', id='kitchen'),
    dict(type='level', id='outdoor_escape'),
    dict(type='scene', id='convertible_ride'),
    dict(type='scene', id='lake_arrival'),
    dict(type='level', id='lake_1'),
    dict(type='level', id='lake_2'),
    dict(type='level', id='lake_3'),
    dict(type='pike', id='pike_encounter'),
    dict(type='level', id='sailboard'),
    dict(type='scene', id='sailboard_ride'),
    dict(type='level', id='round9'),
    dict(type='level', id='lily_1'),
    dict(type='level', id='lily_2'),
    dict(type='ending'),
]

# Story scenes are timelines. Each beat uses a background and named sprites.
# Motion, rotation and alpha are controlled by the reusable scene renderer.
# More elaborate scenes can later be registered as dedicated Python functions.
# Each part keeps its total length however many numbered images it has.
SAILBOARD_PARTS = (
    # (image prefix, seconds per image as designed for the original images, repeats, caption)
    ('frogo_sailboard_climb', (.4, .4, .4, 1.2), 1, ''),
    ('frogo_sailboard_rear_cruise', (.18,)*8, 4, 'The wind suddenly picked up, and Frogo gets a fast ride closer to home.'),
    ('frogo_sailboard_fall', (.35, .35, .5, .5, .2, .2, .15, .15, .2, .2, .6, .6), 1, ''),
)
SAILBOARD_FRAMES = [(prefix, i, t, caption)
                    for prefix, timing, repeats, caption in SAILBOARD_PARTS
                    for _ in range(repeats)
                    for i, t in enumerate(spread_durations(timing, frame_count(prefix)), 1)]
SCENES = {
 'sailboard_ride': dict(title='A Windy Ride', skippable=True, duration=sum(f[2] for f in SAILBOARD_FRAMES)),
 'convertible_ride': dict(title='A Surprise Ride', skippable=True, cinematic=True),
 'lake_arrival': dict(title='Underwater Adventure', skippable=False),
 'tornado_intro': dict(title='A Stormy Beginning', skippable=True, duration=23.0),
 'child_capture': dict(title='An Unexpected Visitor', skippable=False, beats=[
     dict(seconds=6.55, capture=True, caption='A child spotted Frogo!')]),
 'truck_ride': dict(title='A Surprise Ride', skippable=True, beats=[
     dict(seconds=2.2, background='traffic_road.png', caption='A truck pulled up beside Frogo!', frog=(680, 430), actor='delivery_truck.png', actor_at=(1100, 380), actor_to=(600, 380)),
     dict(seconds=3.5, background='truck_interior.png', caption='Frogo enjoyed the ride with a cool driver!', frog=(700, 320), actor='driver_sunglasses.png', actor_at=(320, 290)),
     dict(seconds=1.7, background='lake_background.png', caption='A new adventure was waiting...')]),
 'windsurfer': dict(title='A Friendly Greeting', skippable=True, beats=[
     dict(seconds=3.6, background='lake_background.png', caption='"Great job, Frogo!" called the windsurfer.', frog=(730, 455), actor='windsurfer.png', actor_at=(340, 360))]),
 'homecoming': dict(title='Home at Last', skippable=True, beats=[
     dict(seconds=2.5, background='forest_background.png', caption='Frogo recognized the path home...', frog=(250, 435), frog_to=(690, 435)),
     dict(seconds=3.0, background='home_pond.png', caption='At last, Frogo was home!', frog=(190, 430), frog_to=(600, 430))]),
}

# Add your own questions here. Answers can be numeric or multiple-choice.
QUESTIONS = [
 dict(prompt='For y = -2(x - 3)^2 + 5, what is h?', answer='3', hint='Vertex form is y = a(x - h)^2 + k.'),
 dict(prompt='For y = 0.5(x + 4)^2 - 1, what is k?', answer='-1', hint='k is the vertical coordinate of the vertex.'),
 dict(prompt='Does y = -3(x - 2)^2 + 6 open up or down?', answer='down', hint='Look at the sign of a.'),
 dict(prompt='What is the x-coordinate of the vertex of y = (x - 7)^2 + 2?', answer='7', hint='The vertex is (h, k).'),
 dict(prompt='What is the y-coordinate of the vertex of y = -(x + 1)^2 + 8?', answer='8', hint='The constant outside the square is k.'),
 dict(prompt='For y = 2(x - 3)^2 + 4, what is a?', answer='2', hint='a multiplies the squared bracket.'),
 dict(prompt='Is y = -0.25(x - 2)^2 + 1 wider or narrower than y = -2(x - 2)^2 + 1?', answer='wider', hint='Smaller absolute a means wider.'),
 dict(prompt='What is y when x = 4 for y = -(x - 2)^2 + 5?', answer='1', hint='Substitute x = 4 and evaluate the squared bracket first.'),
 dict(prompt='What is the axis of symmetry of y = (x - 6)^2 + 2? Enter x=...', answer='x=6', hint='The axis passes through the vertex.'),
 dict(prompt='For y = -2(x - 1)^2 + 3, what is y when x = 1?', answer='3', hint='The squared part becomes zero.'),
]
UNDERWATER_QUESTIONS = [
 dict(prompt='To dive deeper, should k be 5 or -5?', answer='-5', hint='A lower k places the vertex deeper underwater.'),
 dict(prompt='For a narrow dive rather than a gradual dive, should a be higher or lower?', answer='higher', hint='A larger positive a makes the parabola narrower.'),
]
BOX_QUESTION_COUNT = 10  # questions per attempt
BOX_BANK_QUESTIONS = 4   # how many come from QUESTIONS; the rest are generated fresh
BOX_PASS_SCORE = 8       # this many correct always opens the lid (no luck involved)


def _num(v):
    return f'{v:g}'


def vertex_equation(a, h, k):
    """Write y = a(x - h)² + k the way a textbook would: (x + 4), - 1, no 1·."""
    lead = '' if a == 1 else '-' if a == -1 else _num(a)
    inner = 'x' if h == 0 else f'x - {_num(h)}' if h > 0 else f'x + {_num(-h)}'
    tail = '' if k == 0 else f' + {_num(k)}' if k > 0 else f' - {_num(-k)}'
    return f'y = {lead}({inner})²{tail}'


def generated_question(rng=random):
    """A fresh vertex-form question, so retries are new questions, not memory tests."""
    a = rng.choice((-3, -2, -1, -0.5, 0.5, 1, 2, 3))
    h = rng.choice([v for v in range(-6, 7) if v != 0])
    k = rng.choice([v for v in range(-8, 9) if v != 0])
    eq = vertex_equation(a, h, k)
    kind = rng.choice(('h', 'k', 'vertex', 'direction', 'axis', 'extreme', 'evaluate', 'width'))
    if kind == 'h':
        return dict(prompt=f'For {eq}, what is h?', answer=_num(h),
                    hint='Vertex form is y = a(x - h)² + k, so (x + 4) means h = -4.')
    if kind == 'k':
        return dict(prompt=f'For {eq}, what is k?', answer=_num(k),
                    hint='k is the number added at the end; it is the vertex height.')
    if kind == 'vertex':
        return dict(prompt=f'What is the vertex of {eq}? Enter (h, k).', answer=f'({_num(h)},{_num(k)})',
                    hint='The vertex is (h, k). Watch the sign inside the bracket.')
    if kind == 'direction':
        return dict(prompt=f'Does {eq} open up or down?', answer='up' if a > 0 else 'down',
                    hint='Positive a opens up; negative a opens down.')
    if kind == 'axis':
        return dict(prompt=f'What is the axis of symmetry of {eq}?', answer=f'x={_num(h)}',
                    hint='The axis of symmetry is the vertical line x = h through the vertex.')
    if kind == 'extreme':
        word = 'minimum' if a > 0 else 'maximum'
        return dict(prompt=f'What is the {word} value of {eq}?', answer=_num(k),
                    hint=f'The {word} is the height of the vertex: k.')
    if kind == 'evaluate':
        x = h + rng.choice((-2, -1, 1, 2))
        return dict(prompt=f'For {eq}, what is y when x = {_num(x)}?', answer=_num(a*(x-h)**2 + k),
                    hint='Work inside the bracket first, square it, multiply by a, then add k.')
    other = rng.choice([v for v in (0.25, 0.5, 2, 3, 4) if v != abs(a)])
    answer = 'wider' if abs(a) < other else 'narrower'
    return dict(prompt=f'Is {eq} wider or narrower than y = {_num(other)}(x - {_num(h)})²?', answer=answer,
                hint='The smaller |a| is, the wider the parabola.')
# Box struggle (looped) and escape: numbered images frogo_struggle_N and frogo_escape_N.
# Each list keeps its total length however many images there are.
BEDROOM_POSES = tuple(zip(frame_names('frogo_struggle') or ['frogo_struggle_01.png'],
                          spread_durations((.85, 1.05), frame_count('frogo_struggle'))))
BEDROOM_CYCLE = sum(t for _, t in BEDROOM_POSES)
BEDROOM_ATTEMPTS = 3
ESCAPE_POSES = tuple(zip(frame_names('frogo_escape') or ['frogo_escape_01.png'],
                         spread_durations((.8, .9, 1.2), frame_count('frogo_escape'))))
ESCAPE_DURATION = sum(t for _, t in ESCAPE_POSES)


def bedroom_pose(elapsed, poses, loop=False):
    if loop:
        elapsed %= sum(t for _, t in poses)
    for pose, hold in poses:
        if elapsed < hold:
            return pose
        elapsed -= hold
    return poses[-1][0]


# ======================= PURE MATHEMATICAL GEOMETRY ========================
def quadratic_y(a, h, k, x):
    return a * (x - h)**2 + k


def horizontal_velocity(a, gravity=SIMULATED_GRAVITY):
    """Constant horizontal speed for a parabola with acceleration |gravity|.

    With x(t)=x0+vx*t and y(t)=a*(x(t)-h)^2+k,
    the vertical acceleration is 2*a*vx**2. For an ordinary jump
    this equals -gravity; for a controlled dive it equals +gravity.
    """
    if not math.isfinite(a) or abs(a) < 1e-9 or gravity <= 0:
        raise ValueError('Nonzero finite curvature and positive gravity required')
    return math.sqrt(gravity / (2.0 * abs(a)))


def right_intersection(a, h, k, y):
    """Rightmost intersection with a horizontal surface, or None."""
    if abs(a) < 1e-12:
        return None
    square = (y-k)/a
    if square < -1e-9:
        return None
    return h + math.sqrt(max(0.0, square))


def screen_to_world(px, py, origin_x=ORIGIN_X, origin_y=ORIGIN_Y, scale=SCALE):
    return ((px-origin_x)/scale, (origin_y-py)/scale)


def world_to_screen(x, y, origin_x=ORIGIN_X, origin_y=ORIGIN_Y, scale=SCALE):
    return (origin_x+x*scale, origin_y-y*scale)

# ================================ GAME ENGINE ================================
pygame.init()
pygame.display.set_caption('Frog Quadratics - Editable Prototype')
screen = pygame.display.set_mode((W, H), 0 if sys.platform == 'emscripten' else pygame.RESIZABLE)
clock = pygame.time.Clock()
FONT = pygame.font.SysFont('arial', 22)
SMALL = pygame.font.SysFont('arial', 17)
INPUT_FONT = pygame.font.SysFont('arial', 17)
CONTROL_FONT = pygame.font.SysFont('arial', 17)
EQUATION_FONT = pygame.font.SysFont('arial', 20)
ACTION_FONT = pygame.font.SysFont('arial', 16)
BIG = pygame.font.SysFont('arial', 40, bold=True)
MED = pygame.font.SysFont('arial', 28, bold=True)


SKIP_SCENE_BUTTON = pygame.Rect(W-145, H-67, 120, 40)
TRAP_SUBMIT_BUTTON = pygame.Rect(665, 500, 135, 42)
RESUME_BUTTON = pygame.Rect(210, 493, 220, 58)
MENU_RESTART_BUTTON = pygame.Rect(440, 493, 220, 58)
HELP_BUTTON = pygame.Rect(670, 493, 220, 58)
QUIZ_RESTART_BUTTON = pygame.Rect(420, 588, 260, 42)
QUIZ_CONTINUE_BUTTON = pygame.Rect(405, 582, 290, 48)
QUIZ_SUBMIT_BUTTON = pygame.Rect(655, 440, 150, 44)
PLAY_AGAIN_BUTTON = pygame.Rect(420, 590, 260, 48)
RESULTS_BUTTON = pygame.Rect(720, 590, 240, 48)


def txt(surface, message, x, y, font=FONT, color=INK, center=False):
    image = font.render(str(message), True, color)
    surface.blit(image, image.get_rect(center=(x, y)) if center else (x, y))


def scene_text(surface, message, x, y, font=FONT):
    # White lettering with a narrow dark outline, no caption panel.
    image = font.render(str(message), True, (255,255,255))
    shadow = font.render(str(message), True, (15,22,30))
    rect = image.get_rect(center=(x,y))
    for dx, dy in ((-2,0),(2,0),(0,-2),(0,2),(-1,-1),(1,1),(-1,1),(1,-1)):
        surface.blit(shadow, rect.move(dx,dy))
    surface.blit(image, rect)


def tire_crossing(gate, x0, y0, x1, y1):
    # Perspective projection: the visible opening is a portal, not a wall.
    # Use a stable feet anchor, not the changing rotated sprite rectangle.
    if not x0 < gate['x'] <= x1:
        return None
    t = (gate['x']-x0)/(x1-x0)
    feet = y0 + t*(y1-y0)
    return gate['top'] <= feet-30 and feet <= gate['bottom']


def rounded(surface, rect, color, radius=12, outline=None):
    pygame.draw.rect(surface, color, rect, border_radius=radius)
    if outline:
        pygame.draw.rect(surface, outline, rect, 2, border_radius=radius)


def button(surface, rect, label, enabled=True, font=None):
    rounded(surface, rect, BLUE if enabled else (150, 164, 172), 10)
    txt(surface, label, rect.centerx, rect.centery, font or SMALL, (255, 255, 255), True)


# =========================== TORNADO INTRO ===================================
INTRO_HOPS = 5.0
INTRO_APPROACH = 7.0
TORNADO_APPROACH_TIME = INTRO_APPROACH
INTRO_SWIRL = 4.0
INTRO_LAND = 7.0
INTRO_HOP_POINTS = ((350, 625), (555, 625), (785, 642))


def tornado_approach(seconds):
    p = max(0.0, min(1.0, seconds / TORNADO_APPROACH_TIME))
    return p * p * (3.0 - 2.0 * p)


def tornado_position(seconds):
    depth = tornado_approach(seconds)
    drift = math.sin(math.tau * seconds / 5.8)
    return 884 - 81 * depth + (12 + 22 * depth) * drift, 326 + 295 * depth


class RotatingFunnel:
    """Pre-rendered rotation, avoiding NumPy in the browser."""
    def __init__(self, sprite):
        self.size = sprite.get_size()
        self.frames = [sprite]
        path = asset_path('tornado_rotation.png')
        if os.path.isfile(path):
            sheet = pygame.image.load(path).convert_alpha()
            w, h = sheet.get_width() // 8, sheet.get_height() // 6
            self.frames = [sheet.subsurface((i % 8 * w, i // 8 * h, w, h))
                           for i in range(48)]
            self.size = (w, h)

    def frame(self, seconds):
        return self.frames[int(seconds * 0.68 * len(self.frames)) % len(self.frames)]


class TornadoIntro:
    def __init__(self):
        self.background = pygame.transform.smoothscale(pygame.image.load(asset_path('forest_pond.png')).convert(), (W, H))
        original = pygame.image.load(asset_path('tornado.png')).convert_alpha()
        height = 320
        width = max(1, round(original.get_width() * height / original.get_height()))
        self.funnel = RotatingFunnel(pygame.transform.smoothscale(original, (width, height)))
        self.water, self.storm, self.spray = [pygame.Surface((W, H), pygame.SRCALPHA) for _ in range(3)]
        self.blackout = pygame.Surface((W, H))
        self.blackout.fill((0, 0, 0))
        rng = random.Random(8)
        self.droplets = [(rng.random(), rng.uniform(-1, 1), rng.uniform(0.5, 1.0)) for _ in range(32)]

    def draw_funnel(self, sprite, x, y, seconds, depth):
        width, height = sprite.get_size()
        crown_rows = round(height * 0.34)
        crown_height = round(height * (0.34 + 0.18 * depth))
        crown = sprite.subsurface((0, 0, width, crown_rows))
        stem = sprite.subsurface((0, crown_rows, width, height - crown_rows))
        parts = (pygame.transform.smoothscale(crown, (width, crown_height)),
                 pygame.transform.smoothscale(stem, (width, height - crown_height)))
        top = round(y - height)
        left = x - width * 0.496
        row_offset = 0
        for part in parts:
            for row in range(0, part.get_height(), 4):
                fraction = (row_offset + row) / height
                sway = (8 + 20 * depth) * math.sin(math.tau * (0.39 * seconds - fraction))
                sway *= math.sin(math.tau * fraction / 2) ** 2
                band_height = min(4, part.get_height() - row)
                band = part.subsurface((0, row, width, band_height))
                crown_weight = max(0.0, 1.0 - fraction / 0.52) ** 2
                band_width = round(width * (1.0 + 0.20 * crown_weight))
                if band_width > width:
                    band = pygame.transform.smoothscale(band, (band_width, band_height))
                band_left = left + sway - 0.496 * (band_width - width)
                self.storm.blit(band, (round(band_left), top + row_offset + row))
            row_offset += part.get_height()

    def draw_water(self, seconds):
        current_ring = int(seconds / 0.23)
        for ring in range(max(0, current_ring - 7), current_ring + 1):
            born = ring * 0.23
            age = seconds - born
            if born < 0.85 or age >= 1.55:
                continue
            x, y = tornado_position(born)
            radius = (9 + 37 * age) * y / 490
            alpha = round(155 * (1 - age / 1.55))
            bounds = pygame.Rect(round(x - radius), round(y - radius * 0.23), round(radius * 2), max(3, round(radius * 0.46)))
            pygame.draw.ellipse(self.water, (185, 224, 216, alpha), bounds, 1)

    def draw_spray(self, x, y, height, seconds):
        for index, (phase, spread, lift) in enumerate(self.droplets):
            age = (seconds * (0.9 + lift * 0.6) + phase) % 1.0
            angle = math.tau * (phase + 1.35 * seconds)
            distance = height * (0.017 + 0.10 * age)
            px = x + (0.72 * math.cos(angle) + 0.28 * spread) * distance
            py = y + 0.20 * math.sin(angle) * distance
            py -= height * 0.18 * lift * age * (1 - age)
            alpha = round(180 * math.sin(age * math.tau / 2))
            pygame.draw.circle(self.spray, (211, 233, 221, alpha), (round(px), round(py)), 2 if height > 330 and index % 3 == 0 else 1)

    def draw_approach(self, surface, elapsed):
        x, y = tornado_position(elapsed)
        depth = tornado_approach(elapsed)
        cloud_top = 105 - 255 * depth ** 0.78
        height = round(y - cloud_top)
        visibility = min(1.0, elapsed / 1.15)
        surface.blit(self.background, (0, 0))
        for layer in (self.water, self.storm, self.spray):
            layer.fill((0, 0, 0, 0))
            layer.set_alpha(round(255 * visibility))
        self.draw_water(elapsed)
        width = max(1, round(self.funnel.size[0] * height / self.funnel.size[1] * (0.83 + 0.49 * depth)))
        sprite = pygame.transform.smoothscale(self.funnel.frame(elapsed), (width, height))
        self.draw_funnel(sprite, x, y, elapsed, depth)
        if elapsed >= 0.85:
            self.draw_spray(x, y, height, elapsed)
        for layer in (self.water, self.storm, self.spray):
            surface.blit(layer, (0, 0))
    def draw(self, surface, elapsed):
        # Coordinates are feet positions in the 1100 x 660 logical canvas.
        def grounded(pose, x, y):
            sprite = frog_base(pose, 1.35)
            surface.blit(sprite, sprite.get_rect(midbottom=(round(x), round(y))))

        def caption(message):
            scene_text(surface, message, W//2, 54)

        if elapsed < INTRO_HOPS:
            surface.blit(self.background, (0, 0))
            # Two ballistic hops, each with preparation and landing frames.
            hop = min(1, int(elapsed / 2.5))
            t = elapsed - hop * 2.5
            x0, y0 = INTRO_HOP_POINTS[hop]
            x1, y1 = INTRO_HOP_POINTS[hop+1]
            if t < 0.33:
                grounded(jump_pose('crouch', t/0.33), x0, y0)
            elif t < 0.47:
                grounded(jump_pose('push', (t-0.33)/0.14), x0, y0)
            elif t < 1.67:
                u = (t-0.47)/1.2
                x = x0 + (x1-x0)*u
                y = y0 + (y1-y0)*u - 4*135*u*(1-u)
                angle = math.degrees(math.atan2(540*(1-2*u)-(y1-y0), x1-x0))
                frog_sprite(surface, x, y-22, angle, jump_pose('air'), 1.35)
            else:
                grounded(jump_pose('land', (t-1.67)/0.32), x1, y1)
            caption('Frogo was enjoying a peaceful day, hopping around his home.')
        elif elapsed < INTRO_HOPS + INTRO_APPROACH:
            t = elapsed - INTRO_HOPS
            self.draw_approach(surface, t)
            grounded('rest', *INTRO_HOP_POINTS[-1])
            caption('But Frogo was unaware of the approaching tornado...')
        elif elapsed < INTRO_HOPS + INTRO_APPROACH + INTRO_SWIRL:
            t = elapsed - INTRO_HOPS - INTRO_APPROACH
            u = t / INTRO_SWIRL
            # Continue the same animated pond and funnel without a scene cut.
            storm_time = INTRO_APPROACH + t
            self.draw_approach(surface, storm_time)
            cx, cy = tornado_position(storm_time)
            start_x, start_y = INTRO_HOP_POINTS[-1]
            theta = math.tau * (1.2*t + 0.22*t*t)
            pull = min(1.0, t / 0.45)
            pull = pull * pull * (3 - 2 * pull)
            radius = 18 + 125*u
            x = (1-pull)*start_x + pull*(cx + radius*math.sin(theta))
            y = (1-pull)*(start_y-22) + pull*(cy-22-420*u + 0.22*radius*math.cos(theta))
            frog_sprite(surface, x, y, -720*t, jump_pose('air'), 1.35)
            caption('Before he could escape, Frogo was swept into the powerful tornado!')
        else:
            t = elapsed - INTRO_HOPS - INTRO_APPROACH - INTRO_SWIRL
            name = 'park_background.png'
            background(surface, name)
            # Accelerating fall, then absorb the impact and recover.
            fall = 1.15
            if t < fall:
                u = t/fall
                frog_sprite(surface, 240-135*u, -40+535*u*u, -540*u, jump_pose('air'), 1.35)
            else:
                grounded(jump_pose('land', (t-fall)/0.32), 105, GROUND_Y)
            caption('When the storm finally passed, Frogo found himself far from home.')


class Images:
    def __init__(self):
        self.cache = {}
        self.mask_cache = {}
        self.visible_bottom_cache = {}
        self.frog_bases = {}
        self.frog_rotations = {}
        self.background_cache = {}

    def load(self, filename, size):
        key = (filename, tuple(map(int, size)))
        if key not in self.cache:
            path = asset_path(filename)
            if os.path.isfile(path):
                try:
                    source = pygame.image.load(path).convert_alpha()
                    self.cache[key] = pygame.transform.smoothscale(source, key[1])
                except pygame.error:
                    self.cache[key] = None
            else:
                self.cache[key] = None
        return self.cache[key]

    def visible_bottom(self, filename, size):
        key = (filename, size)
        if key not in self.visible_bottom_cache:
            sprite = self.load(filename, size)
            bounds = sprite.get_bounding_rect() if sprite is not None else None
            self.visible_bottom_cache[key] = bounds.bottom if bounds else size[1]
        return self.visible_bottom_cache[key]

    def mask(self, filename, size):
        key = (filename, tuple(map(int, size)))
        if key not in self.mask_cache:
            src = self.load(filename, size)
            self.mask_cache[key] = pygame.mask.from_surface(src) if src else None
        return self.mask_cache[key]

images = Images()


def _paint_background(surface, filename, theme='park'):
    image = images.load(filename, (W, H))
    if image:
        surface.blit(image, (0, 0))
        return
    sky = {'park': (191, 225, 240), 'city': (204, 219, 235),
           'water': (163, 215, 239), 'forest': (192, 229, 199)}.get(theme, (194, 225, 236))
    surface.fill(sky)
    if theme == 'city':
        for i in range(0, W, 135):
            pygame.draw.rect(surface, (154, 172, 187), (i + 15, 170 + (i % 3)*30, 100, 350))
            for j in range(3):
                pygame.draw.rect(surface, (241, 236, 169), (i + 38 + j*22, 245, 12, 18))
    else:
        for i in range(60, W, 170):
            pygame.draw.rect(surface, (111, 94, 66), (i, 325, 22, 195))
            pygame.draw.circle(surface, (70, 157, 98), (i + 10, 325), 68)
    if theme == 'water':
        pygame.draw.rect(surface, (71, 165, 207), (0, GROUND_Y, W, H-GROUND_Y))
        pygame.draw.line(surface, (232, 251, 255), (0, GROUND_Y), (W, GROUND_Y), 4)
    else:
        pygame.draw.rect(surface, (118, 172, 110), (0, GROUND_Y, W, H-GROUND_Y))
        pygame.draw.line(surface, (80, 130, 77), (0, GROUND_Y), (W, GROUND_Y), 4)
    txt(surface, 'PLACEHOLDER: ' + filename, 16, H-32, SMALL, (40, 76, 86))


def background(surface, filename, theme='park'):
    key = (filename, theme)
    if key not in images.background_cache:
        layer = pygame.Surface((W, H)).convert()
        _paint_background(layer, filename, theme)
        images.background_cache[key] = layer
    surface.blit(images.background_cache[key], (0, 0))


def jump_frame_number(phase, progress=0.0):
    """Pick a frog_frame_N image for one part of a jump.

    The numbered frog_frame images are shared out in order: the first 30% are the
    crouch, the next 20% the push-off, the next one is the flying pose and the
    rest are the landing (10 images: 1-3 crouch, 4-5 push, 6 air, 7-10 land)."""
    n = frame_count('frog_frame', 10)
    crouch_end = max(1, round(.3 * n))
    push_end = max(crouch_end, round(.5 * n))
    air = min(n, push_end + 1)
    first, last = {'crouch': (1, crouch_end), 'push': (min(n, crouch_end + 1), push_end),
                   'air': (air, air), 'land': (min(n, air + 1), n)}[phase]
    last = max(first, last)
    progress = max(0.0, min(0.999, progress))
    return min(last, first + int(progress * (last - first + 1)))


def jump_pose(phase, progress=0.0):
    return f'frame_{jump_frame_number(phase, progress)}'


def swim_pose(step):
    """Swimming stroke image `step`, looping over however many frog_swim_N exist."""
    return f'water_{1 + step % frame_count("frog_swim")}'


def climb_pose(progress):
    """Climbing image for progress 0..1 over however many frog_climb_N exist."""
    n = frame_count('frog_climb')
    return f'climb_{min(n, 1 + int(max(0.0, progress) * n))}'


def frog_base(pose='rest', scale=1):
    """Return a cached transparent sprite, including when no PNG is supplied."""
    scale *= 1.3875 if pose.startswith('water_') or pose == 'swim' else 1.1385 if pose.startswith('climb_') else 1.15
    filename = {'rest':'frog_rest.png', 'jump':'frog_jump.png',
                'tumble':'frog_tumble.png', 'swim':'frog_swim.png',
                'dizzy':'frog_dizzy.png', 'crouch':'frog_crouch.png',
                'push_off':'frog_push_off.png', 'reach':'frog_reach.png', 'land':'frog_land.png'}.get(pose, 'frog_rest.png')
    if pose.startswith('climb_'):
        filename = frame_name('frog_climb', int(pose[6:]))
    if pose.startswith('water_'):
        filename = 'frog_swim_idle.png' if pose == 'water_idle' else frame_name('frog_swim', int(pose[6:]))
    size = (round(50*scale), round(42*scale))
    key = (pose, size)
    if key not in images.frog_bases:
        pic = None
        frame = (int(pose[6:]) if pose.startswith('frame_')
                 else jump_frame_number('land', 1.0) if pose == 'rest'
                 else jump_frame_number('air') if pose == 'jump' else None)
        if frame is not None:
            path = asset_path(frame_name('frog_frame', frame))
            if os.path.isfile(path):
                source = pygame.image.load(path).convert_alpha()
                factor = 0.15 * scale
                pic = pygame.transform.smoothscale(source, (max(1, round(source.get_width()*factor)), max(1, round(source.get_height()*factor))))
        if pic is None and (pose.startswith('water_') or pose.startswith('climb_')):
            path = asset_path(filename)
            if os.path.isfile(path):
                source = pygame.image.load(path).convert_alpha()
                factor = min(size[0]/source.get_width(), size[1]/source.get_height())
                scaled = pygame.transform.smoothscale(source, (max(1, round(source.get_width()*factor)), max(1, round(source.get_height()*factor))))
                pic = pygame.Surface(size, pygame.SRCALPHA)
                pic.blit(scaled, scaled.get_rect(center=pic.get_rect().center))
        if pic is None:
            pic = images.load(filename, size)
        if pic is None and pose.startswith('water_'):
            pic = frog_base('swim', scale/1.3875)
        if pic is None and pose in ('crouch', 'push_off', 'reach', 'land'):
            pic = frog_base('jump' if pose in ('push_off', 'reach') else 'rest', scale/1.15)
        if pic is None:
            pic = pygame.Surface(size, pygame.SRCALPHA)
            sw, sh = size
            pygame.draw.ellipse(pic, (55, 172, 84), (3, sh//3, sw-6, sh//2))
            pygame.draw.circle(pic, (57, 181, 87), (int(sw*.75), int(sh*.35)), max(4, sw//5))
            pygame.draw.circle(pic, (255, 255, 255), (int(sw*.8), int(sh*.28)), max(2, sw//13))
            pygame.draw.circle(pic, (25, 39, 30), (int(sw*.83), int(sh*.28)), max(1, sw//24))
            if pose in ('jump', 'swim'):
                pygame.draw.line(pic, (25, 120, 59), (int(sw*.30), int(sh*.67)), (2, sh-2), 5)
            else:
                pygame.draw.line(pic, (25, 120, 59), (int(sw*.28), int(sh*.72)), (int(sw*.14), sh-3), 5)
        images.frog_bases[key] = pic
    return images.frog_bases[key]


def frog_render(pose='rest', angle=0, scale=1):
    """Rotated visual and collision mask are derived from the same cached pixels."""
    base = frog_base(pose, scale)
    degrees = int(round(angle/5)*5) % 360
    key = (pose, base.get_size(), degrees)
    if key not in images.frog_rotations:
        sprite = pygame.transform.rotate(base, degrees) if degrees else base
        images.frog_rotations[key] = (sprite, pygame.mask.from_surface(sprite))
    return images.frog_rotations[key]


def frog_sprite(surface, x, y, angle=0, pose='rest', scale=1):
    sprite, _ = frog_render(pose, angle, scale)
    surface.blit(sprite, sprite.get_rect(center=(round(x), round(y))))


def scene_actor(surface, filename, xy, size=(160, 175)):
    pic = images.load(filename, size)
    if pic:
        surface.blit(pic, pic.get_rect(center=(int(xy[0]), int(xy[1]))))
    else:
        r = pygame.Rect(0, 0, *size)
        r.center = (int(xy[0]), int(xy[1]))
        rounded(surface, r, (240, 200, 110), 15, INK)
        txt(surface, filename.replace('.png',''), r.centerx, r.centery, SMALL, INK, True)


def interpolate(p, q, t):
    return (p[0] + (q[0]-p[0])*t, p[1] + (q[1]-p[1])*t)


@dataclass
class Obstacle:
    spec: dict
    x: float
    y: float
    w: int
    h: int

    @classmethod
    def from_spec(cls, spec):
        return cls(spec, float(spec['x']), float(spec['bottom'] - spec['h']), int(spec['w']), int(spec['h']))

    @property
    def rect(self):
        y = self.y
        if self.spec.get('floor_anchored'):
            y += self.h - images.visible_bottom(self.frame_image(), (self.w, self.h))
        return pygame.Rect(round(self.x), round(y), self.w, self.h)

    def update(self, dt):
        if self.spec.get('bob'):
            self.y = self.spec['bottom'] - self.h + self.spec['bob']*math.sin(pygame.time.get_ticks()*2*math.pi/5000)
        speed = self.spec.get('speed', 0)
        self.x += speed * dt
        if self.spec.get('wrap'):
            if speed < 0 and self.x + self.w < -20:
                self.x = W + 20
            elif speed > 0 and self.x > W + 20:
                self.x = -self.w - 20

    def frame_image(self):
        prefix = self.spec.get('animation')
        if prefix:
            return cycle_frame(prefix, self.spec['frame_ms'], int(self.x)//70)
        return self.spec['image']

    def draw(self, surface):
        if self.spec.get('embedded'):
            return
        pic = images.load(self.frame_image(), (self.w, self.h))
        if pic:
            surface.blit(pic, self.rect)
        else:
            c = (225, 112, 90) if self.spec.get('vehicle') else (143, 106, 77)
            rounded(surface, self.rect, c, min(12, self.h//4), INK)
            if self.spec.get('vehicle'):
                for offset in (25, self.w-25):
                    pygame.draw.circle(surface, (32, 41, 48), (int(self.x+offset), int(self.y+self.h)), 12)
            txt(surface, self.spec['name'].replace('_',' '), self.x+8, self.y+7, SMALL, (255,255,255))

    def collides(self, frog_rect, frog_mask):
        r = self.rect
        if not r.colliderect(frog_rect):
            return False
        if self.spec.get('collision') == 'polygon':
            if not hasattr(self, '_polygon_mask'):
                layer = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
                for polygon in self.spec.get('polygons', [self.spec.get('polygon', [])]):
                    pygame.draw.polygon(layer, (255,255,255,255),
                        [(x-r.left,y-r.top) for x,y in polygon])
                self._polygon_mask = pygame.mask.from_surface(layer)
            return self._polygon_mask.overlap(frog_mask, (frog_rect.left-r.left, frog_rect.top-r.top)) is not None
        if self.spec.get('collision') == 'rect':
            return True
        obstacle_mask = images.mask(self.frame_image(), (self.w, self.h))
        if obstacle_mask is None:
            # Placeholder geometry is rectangular; real PNGs use alpha masks.
            return True
        return obstacle_mask.overlap(frog_mask, (frog_rect.left-r.left, frog_rect.top-r.top)) is not None


# Round 5: a jump from the car roof must have its vertex above this height (k > 5).
ROOF_MIN_VERTEX_K = 5

# Maximum distance from the feet or visible body center to the launch branch.
LAUNCH_TOLERANCE_UNITS = 0.70

def launch_point(a, h, k, x, y, ground_y, body_offset):
    """Find a nearby point on the forward launch branch, in graph units.

    Sample at subpixel intervals horizontally and also check the exact
    surface intersection, which matters for very steep curves.
    """
    radius = LAUNCH_TOLERANCE_UNITS
    left, right = x-radius, min(x+radius, h-0.001)
    if right < left:
        return None
    count = max(1, math.ceil((right-left)*SCALE*4))
    candidates = [left+(right-left)*i/count for i in range(count+1)]
    for height in (y, ground_y, y+body_offset):
        root = right_intersection(a,h,k,height)
        if root is not None and left <= 2*h-root <= right:
            candidates.append(2*h-root)
    best = None
    for px in candidates:
        py = quadratic_y(a,h,k,px)
        # Do not align below the ground for a jump, or above the water for a dive.
        if (a < 0 and py < ground_y-1e-7) or (a > 0 and py > ground_y+1e-7):
            continue
        # Distance to the vertical segment from feet to body center.
        low, high = sorted((y,y+body_offset))
        dy = max(low-py, py-high, 0.0)
        distance = math.hypot(px-x,dy)
        if distance <= radius:
            # Prefer the feet when equally close to the body.
            score = distance + 0.15*math.hypot(px-x,py-y)
            if best is None or score < best[0]:
                best = (score,px,py)
    return None if best is None else best[1:]

HOLD_DELAY = 0.40
HOLD_INTERVAL = 0.09  # about 11 adjustments per second after the delay
HOLD_MAX_REPEATS = 30  # one long press never runs away: at most 30 extra steps


def step_size(label, value):
    """How far one +/- press moves a value.

    h and k move by 0.1 (1 is too coarse for fine aiming, 0.01 is tedious).
    a scales with its own size, because for wide parabolas (|a| near 0.03)
    even 0.1 is a huge change, while steep parabolas need bigger steps.
    """
    if label != 'a':
        return 0.1
    size = abs(value)
    if size < 0.1:
        return 0.005
    if size < 0.5:
        return 0.01
    if size < 2:
        return 0.05
    return 0.1


def format_value(value):
    """Show at most three decimals and drop trailing zeros (0.035, 1.5, -4)."""
    text = f'{value:.3f}'.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text

class InputBox:
    def __init__(self, x, y, label, value):
        self.rect = pygame.Rect(x, y, 47, 24)
        self.label = label
        self.value = value
        self.active = False

    def arrow_rects(self):
        return (pygame.Rect(self.rect.left, self.rect.bottom + 2, 20, 16),
                pygame.Rect(self.rect.right - 20, self.rect.bottom + 2, 20, 16))

    def draw(self, surface):
        rounded(surface, self.rect, (255,255,255), 6, BLUE if self.active else (154,170,181))
        # Align the visible digit ink, and draw a mathematical minus at mid-height.
        value = self.value.replace('-', '−')
        glyphs = [INPUT_FONT.render(ch, True, INK) for ch in value]
        digit = INPUT_FONT.render('0', True, INK).get_bounding_rect()
        top = self.rect.centery - digit.centery
        x = self.rect.centerx - sum(g.get_width() for g in glyphs) // 2
        for ch, glyph in zip(value, glyphs):
            if ch == '−':
                ink = glyph.get_bounding_rect()
                surface.blit(glyph, (x, self.rect.centery - 1 - ink.centery))
            else:
                surface.blit(glyph, (x, top))
            x += glyph.get_width()
        up, down = self.arrow_rects()
        for rect, glyph in ((up, '+'), (down, '-')):
            rounded(surface, rect, (218,232,244), 4, (117,145,171))
            txt(surface, glyph, rect.centerx, rect.centery, CONTROL_FONT, INK, True)

    def step(self, direction):
        try:
            value = float(self.value)
        except ValueError:
            value = 0.0
        # Step from the size on the side we are moving toward, so stepping
        # down from 0.1 uses the finer 0.005 step, not 0.01.
        size = step_size(self.label, value + direction * 1e-9)
        if direction < 0:
            size = step_size(self.label, value - size)
        # Snap to the step grid; integer thousandths avoid 0.30000000004.
        units = round(size * 1000)
        value = (round(value * 1000 / units) + direction) * units / 1000
        if self.label == 'a' and abs(value) < 1e-9:
            value = direction * units / 1000  # skip a = 0, which is not a parabola
        self.value = format_value(value)

    def key(self, event):
        if event.key == pygame.K_BACKSPACE:
            self.value = self.value[:-1]
        elif event.unicode in '0123456789.-' and len(self.value) < 10:
            self.value += event.unicode


from math import cos, pi, sin, tau

GROUND = 477


def capture_ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def capture_sprite(name, height):
    image = pygame.image.load(asset_path(name)).convert_alpha()
    image = image.subsurface(image.get_bounding_rect(min_alpha=100))
    width = round(height * image.get_width() / image.get_height())
    return pygame.transform.smoothscale(image, (width, height))


class CaptureScene:
    duration = 6.55

    def __init__(self, size):
        self.background = pygame.transform.smoothscale(
            pygame.image.load(asset_path("park_pond.png")).convert(), size
        )
        self.boy = capture_sprite("boy.png", 332)
        self.frog = capture_sprite("frogo.png", 34)
        self.foreground = pygame.Surface(size, pygame.SRCALPHA)
        self.shadows = pygame.Surface(size, pygame.SRCALPHA)
        self.fade = pygame.Surface(size)

    def draw(self, screen, t):
        screen.blit(self.background, (0, 0))
        self.foreground.fill((0, 0, 0, 0))
        self.shadows.fill((0, 0, 0, 0))

        creep = capture_ease((t - 0.65) / 2.27)
        strike = capture_ease((t - 2.96) / 0.59)
        bob = 4 * abs(sin(tau * 2.1 * t)) * sin(pi * creep)
        bx = 1145 - 425 * creep - 15 * strike
        boy_rect = self.boy.get_rect(midbottom=(round(bx), round(GROUND - bob)))
        grip = pygame.Vector2(boy_rect.left + 14, boy_rect.top + 165)

        # Keep the opening down as the rim descends over the frog.
        hoop = grip + pygame.Vector2(-135 - 25 * strike, -19)
        hoop.y += (GROUND - hoop.y) * strike
        radius, rim_depth, dome_height = 55, 11, 67
        rim = pygame.Rect(0, 0, radius * 2, rim_depth * 2)
        rim.center = round(hoop.x), round(hoop.y)

        # Frogo makes a short hop and lands before the rim closes around him.
        hop = capture_ease((t - 2.72) / 0.76)
        # Keep the frog in place after contact, with a small startled recoil.
        fx = 513 - 65 * hop
        fy = GROUND - 25 * 4 * hop * (1 - hop)
        recoil = capture_ease((t - 3.55) / 0.21) - capture_ease((t - 3.77) / 0.36)
        fx -= 10 * recoil

        pygame.draw.ellipse(self.shadows, (31, 27, 22, 78),
                            (round(bx) - 102, GROUND - 5, 203, 19))
        pygame.draw.ellipse(self.shadows, (30, 25, 19, 82),
                            (round(fx) - 27, GROUND - 3, 54, 10))
        pygame.draw.ellipse(self.shadows, (38, 30, 22, round(85 * strike)),
                            (rim.left, GROUND - 7, rim.width, 18))
        screen.blit(self.shadows, (0, 0))

        # The mesh arches above the opening, leaving a pocket around Frogo.
        outline = [(hoop.x + radius * cos(a * pi / 24),
                    hoop.y - dome_height * sin(a * pi / 24))
                   for a in range(25)]
        pygame.draw.polygon(self.foreground, (49, 60, 43, 130), outline)
        screen.blit(self.foreground, (0, 0))
        self.foreground.fill((0, 0, 0, 0))

        near_edge = pygame.Vector2(rim.right, rim.centery)
        handle_end = grip + (grip - near_edge).normalize() * 48
        pygame.draw.line(screen, (65, 46, 32), near_edge, handle_end, 9)
        pygame.draw.line(screen, (139, 107, 70), near_edge, handle_end, 4)
        screen.blit(self.boy, boy_rect)
        screen.blit(self.frog, self.frog.get_rect(midbottom=(round(fx), round(fy))))

        # The near-side threads cross in front of Frogo only when enclosed.
        for column in range(-5, 6):
            u = column / 5
            points = [(hoop.x + u * radius * cos(angle),
                       hoop.y + rim_depth * (1 - u * u) * cos(angle)
                       - dome_height * sin(angle))
                      for angle in (step * pi / 24 for step in range(13))]
            pygame.draw.aalines(self.foreground, (226, 218, 177, 205), False, points)
        for row in range(1, 7):
            angle = row * pi / 16
            points = [(hoop.x + radius * u * cos(angle),
                       hoop.y + rim_depth * (1 - u * u) * cos(angle)
                       - dome_height * sin(angle))
                      for u in (column / 10 for column in range(-10, 11))]
            pygame.draw.aalines(self.foreground, (208, 199, 158, 180), False, points)
        pygame.draw.aalines(self.foreground, (157, 151, 116, 225), False, outline)
        pygame.draw.ellipse(self.foreground, (43, 47, 42, 255), rim, 5)
        pygame.draw.ellipse(self.foreground, (168, 162, 115, 255), rim.inflate(-3, -3), 2)
        screen.blit(self.foreground, (0, 0))

        darkness = max(1 - capture_ease(t / 0.65), capture_ease((t - 6.0) / 0.55))
        if darkness > 0:
            self.fade.set_alpha(round(255 * darkness))
            screen.blit(self.fade, (0, 0))


# Optional audio: files may be added independently in assets/.
AUDIO_FILES = {
    'car': ('car_music', 'Get Down On It', 'Kool & The Gang - Get Down On It'),
    'wind': ('airborne_wind', 'mixkit-wind-in-the-top-of-the-mountain-1267'),
    'birds': ('forest_and_bird_sound',),
    'storm': ('tornado_roar',),
    'capture_music': ('cinematic_horror', 'mixkit-cinematic-horror-trailer-long-sweep-561',),
    'snore': ('soft_snore', 'mixkit-sleep-soft-snore-1911(1)', 'sleep_soft_snore', 'mixkit-sleep-soft-snore-1911'),
    'water': ('deepwater_bubbles', 'mixkit-deep-water-bubbles-1321', 'mixkit-underwater-transmitter-hum-2135'),
    'sea': ('windy_sea_loop', 'mixkit-windy-sea-loop-1200'),
    'heartbeat': ('horror_heartbeat', 'mixkit-cinematic-horror-heartbeat-transition-489(1)', 'cinematic_horror_heartbeat', 'mixkit-cinematic-horror-heartbeat-transition-489'),
    'park': ('park_music', 'carefree', 'mixkit-festive-melody-audio-2985'),
    'sneaky': ('sneaky_music', 'sneaky_snitch', 'sneaky_adventure'),
    'underwater': ('underwater_music', 'underwater_theme_ii', 'aquaria'),
    'chase': ('frenzied_swimming', 'pike_chase_music'),
    'ride': ('sailboard_background', 'sailboard_music', 'carefree'),
    'ending': ('ending_music', 'funky_victory_loop', 'mixkit-festive-melody-audio-2985'),
    'jump': ('frogo_jump', 'frogo_jump(2)', 'frogo_jump',), 'landing': ('fogo_landing', 'frogo_landing(2)', 'frogo_landing',),
    'crash': ('frogo_crash', 'frogo_crash(2)', 'frogo_crash',), 'whoosh': ('woosh', 'frogo_whoosh(2)', 'frogo_whoosh', 'mixkit-transition-windy-swoosh-1474'),
    'swim': ('underwater_swim', 'frogo_underwater_swim(2)', 'frogo_underwater_swim',), 'splash': ('frogo_after_car_water_jump', 'frogo_after_car_scene_jump_water', 'frogo_splash',),
    'man_splash': ('jump_in_to_water', 'mixkit-jump-into-the-water-1180', 'man_splash',), 'gasp': ('male_astonished_gasp', 'mixkit-male-astonished-gasp-966', 'man_gasp',),
    'correct': ('correct_notification', 'mixkit-correct-positive-notification-957', 'correct_answer',), 'incorrect': ('wrong_notification', 'mixkit-wrong-electricity-buzz-955', 'incorrect_answer',),
    'complete': ('round_complete',), 'kick': ('martial_art_fast_hit', 'mixkit-martial-arts-fast-punch-2047', 'pike_kick',),
    'lake': ('natural_ambience_with_flowing_water_and_birds_in_the_background', 'mixkit-natural-ambience-with-flowing-water-and-birds-61', 'lake_ambience', 'forest_and_bird_sound'),
    'small_splash': ('frogo_small_splash', 'sea_water_splash', 'mixkit-sea-water-splash-1198'),
    'large_splash': ('sea_water_splash', 'mixkit-sea-water-splash-1198',),
    'bubble': ('water_bubbles', 'mixkit-water-bubble-1317',),
    'star': ('star_chime',), 'fly': ('fly_catch',),
    'glass': ('glass_tap',), 'lid': ('plastic_lid',), 'net': ('net_rustle',),
}

def audio_sound(key):
    if not pygame.mixer.get_init():
        return None
    # The long lake ambience filename is truncated in Explorer; match its prefix.
    if key == 'lake':
        exact, _ = asset_index()
        for name in sorted(exact):
            if name.lower().startswith('natural_ambience_with_flowing_water_and_birds_in_the_backgroun') and name.lower().endswith('.ogg'):
                try:
                    return pygame.mixer.Sound(exact[name])
                except (OSError, pygame.error, ValueError):
                    pass
    for stem in AUDIO_FILES.get(key, (key,)):
        for suffix in ('', '(1)'):
            for ext in ('.ogg', '.wav', '.mp3', '.m4a'):
                path = asset_path(stem + suffix + ext)
                if os.path.isfile(path):
                    try:
                        return pygame.mixer.Sound(path)
                    except (OSError, pygame.error, ValueError) as exc:
                        print('Optional audio unavailable:', path, exc)
    return None

class GameAudio:
    def __init__(self):
        self.cache = {}
        self.active = [None, None, None]
        self.water_next_ms = 0
        self.paused = False
        self.channels = []
        if pygame.mixer.get_init():
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(5)
            self.channels = [pygame.mixer.Channel(i) for i in range(3)]

    def sound(self, key):
        if key not in self.cache:
            self.cache[key] = audio_sound(key)
        return self.cache[key]

    def effect(self, key, volume=.55):
        sound = self.sound(key)
        if sound is not None:
            channel = sound.play()
            if channel is not None:
                channel.set_volume(volume)

    def loop(self, index, key, volume):
        if not self.channels or self.active[index] == key:
            return
        channel = self.channels[index]
        channel.stop()
        self.active[index] = key
        sound = self.sound(key) if key else None
        if sound is not None:
            channel.play(sound, loops=-1, fade_ms=250)
            channel.set_volume(volume)
            if self.paused:
                channel.pause()

    def update(self, game):
        paused = game.menu or game.mode == 'instructions_overlay'
        if paused != self.paused:
            self.paused = paused
            for channel in self.channels:
                (channel.pause if paused else channel.unpause)()
        if paused:
            return
        entry = GAME_SEQUENCE[game.sequence_index] if game.sequence_index < len(GAME_SEQUENCE) else {}
        scene = entry.get('id')
        music = ambience = movement = None
        if game.mode == 'ending':
            music, ambience = 'ending', 'birds'
        elif scene == 'tornado_intro':
            ambience = ('birds' if game.scene_elapsed < INTRO_HOPS or
                        game.scene_elapsed >= INTRO_HOPS + INTRO_APPROACH + INTRO_SWIRL else 'storm')
        elif scene in ('park_1', 'park_2') or game.mode == 'instructions':
            music, ambience = 'park', 'birds'
        elif scene == 'child_capture':
            music = 'capture_music'
        elif game.mode == 'box' or scene == 'bedroom_escape':
            ambience = 'snore'
        elif scene in ('kitchen', 'outdoor_escape'):
            music = 'sneaky'
        elif scene == 'lake_arrival':
            ambience = 'lake'
        elif scene == 'pike_encounter':
            if game.pike.phase == 'quiz':
                ambience = 'heartbeat'
            elif game.pike.phase == 'chase':
                music = 'chase'
            else:
                ambience = 'water'
        elif scene == 'sailboard_ride':
            ambience = 'sea'
            music = 'ride'
        elif scene == 'round9':
            music, ambience = 'ride', 'sea'
        elif scene in ('lake_1', 'lake_2', 'lake_3', 'sailboard', 'lily_1', 'lily_2'):
            music, ambience = 'underwater', 'water'
            if game.mode == 'level' and game.jumping and (game.level.get('underwater') or (game.level.get('shore') and game.lily_pad == 1)):
                movement = 'swim'
        self.loop(0, music, .65 if music == 'capture_music' else .30)
        if scene == 'sailboard_ride' and self.channels:
            fall_start = sum(f[2] for f in SAILBOARD_FRAMES if f[0] != 'frogo_sailboard_fall')
            # Duck the existing music without restarting it, just before the gasp.
            duck = max(0.0, min(1.0, (game.scene_elapsed - fall_start) / .35))
            self.channels[0].set_volume(.30 - .12 * duck)
        elif scene == 'round9' and self.channels:
            self.channels[0].set_volume(.09)
        if ambience == 'water' and self.channels:
            channel = self.channels[1]
            now = pygame.time.get_ticks()
            if self.active[1] != 'water':
                channel.stop()
                self.active[1] = 'water'
                self.water_next_ms = now
            if not channel.get_busy() and now >= self.water_next_ms:
                sound = self.sound('water')
                if sound is not None:
                    channel.play(sound, loops=0, fade_ms=250)
                    channel.set_volume(.03)
                    self.water_next_ms = now + int(sound.get_length() * 1000) + 15000
                else:
                    self.water_next_ms = now + 15000
        else:
            self.loop(1, ambience, .25)
        if ambience == 'storm' and self.channels:
            progress = max(0.0, min(1.0, (game.scene_elapsed - INTRO_HOPS) / INTRO_APPROACH))
            self.channels[1].set_volume(.12 + .73 * progress)
        self.loop(2, movement, .45)

class ConvertibleScene:
    """Nonblocking JPEG timeline; audio channels keep running across cuts."""
    def __init__(self):
        self.duration = sum(map(clip_duration, CAR_ANIMATIONS))
        self.frames = {}
        self.channels = {}
        self.sounds = {}
        self.volumes = {'car': 1.0, 'wind': 0.0}
        self.paused = False
        self.black = pygame.Surface((W, H))
        self.black.fill((0, 0, 0))
        self.mode = 'car'
        for mode, number in [('car', 3), ('wind', 4)]:
            sound = audio_sound(mode)
            if sound is not None:
                channel = pygame.mixer.Channel(number)
                channel.play(sound, loops=-1)
                channel.set_volume(self.volumes[mode])
                if mode != self.mode:
                    channel.pause()
                self.channels[mode] = channel
                self.sounds[mode] = sound

    def locate(self, elapsed):
        for clip in CAR_ANIMATIONS:
            duration = clip_duration(clip)
            if elapsed < duration:
                return clip, max(0, elapsed)
            elapsed -= duration
        clip = CAR_ANIMATIONS[-1]
        return clip, clip_duration(clip) - 0.000001

    def pause(self, paused):
        if paused != self.paused:
            self.paused = paused
            for channel in self.channels.values():
                try:
                    (channel.pause if paused or self.mode != 'crossfade' and channel != self.channels.get(self.mode) else channel.unpause)()
                except pygame.error:
                    pass

    def stop(self):
        for channel in self.channels.values():
            try:
                channel.stop()
            except pygame.error:
                pass
        self.channels.clear()
        self.sounds.clear()
        self.frames.clear()

    def update(self, elapsed, dt):
        clip, local = self.locate(elapsed)
        mode = clip['audio']
        if mode != self.mode:
            self.mode = mode
            for name, channel in self.channels.items():
                if mode == 'crossfade' or name == mode:
                    if not self.paused:
                        channel.unpause()
                else:
                    channel.pause()
        if mode == 'crossfade':
            # Both tracks advance during the approach; the song clock includes it.
            progress = min(1.0, max(0.0, local / clip_duration(clip)))
            targets = {'car': .8 * progress, 'wind': .65 * (1-progress)}
            for name, channel in self.channels.items():
                self.volumes[name] = targets[name]
                channel.set_volume(targets[name])
            return
        remaining = clip_duration(clip) - local
        fade = min(1.0, max(0.0, 1-(elapsed-self.duration)/CAR_FADE_OUT))
        next_clip, _ = self.locate(elapsed + remaining + .00001)
        if next_clip['audio'] not in (mode, 'crossfade'):
            fade = min(fade, remaining/CAR_AUDIO_FADE)
        for name, channel in self.channels.items():
            target = fade * (.8 if name == 'car' else .65) if name == mode else 0.0
            current = self.volumes[name]
            step = dt / max(.001, CAR_AUDIO_FADE)
            current += max(-step, min(step, target-current))
            self.volumes[name] = current
            channel.set_volume(current)

    def draw(self, surface, elapsed):
        clip, local = self.locate(elapsed)
        count = clip_frames(clip)
        index = min(int(local / clip['frame_duration']), count * clip['repetitions'] - 1) % count + 1
        filename = frame_name(clip['prefix'], index)
        if filename not in self.frames:
            try:
                source = pygame.image.load(asset_path(filename)).convert()
                # Cover the logical canvas without stretching or letterboxing.
                # Center-crop the excess before scaling to avoid large surfaces.
                sw, sh = source.get_size()
                if sw * H > sh * W:
                    crop_w = max(1, round(sh * W / H))
                    source = source.subsurface(((sw - crop_w)//2, 0, crop_w, sh))
                elif sw * H < sh * W:
                    crop_h = max(1, round(sw * H / W))
                    source = source.subsurface((0, (sh - crop_h)//2, sw, crop_h))
                self.frames[filename] = pygame.transform.smoothscale(source, (W, H))
            except (OSError, pygame.error, ValueError):
                self.frames[filename] = None
        surface.fill((0, 0, 0))
        frame = self.frames[filename]
        if frame is not None:
            surface.blit(frame, frame.get_rect(center=(W//2, H//2)))
        else:
            scene_text(surface, 'Missing: '+filename, W//2, H//2, SMALL)
        alpha = max(0.0, min(1.0, (elapsed-self.duration)/CAR_FADE_OUT))
        if alpha:
            self.black.set_alpha(round(255*alpha))
            surface.blit(self.black, (0, 0))
        if elapsed < self.duration:
            button(surface, SKIP_SCENE_BUTTON, 'Skip scene')


LAKE_IDLE_FRAME_TIME = 0.45
LAKE_JUMP_FRAME_TIMES = (0.18, 0.16, 0.18, 0.22, 0.35, 0.55)
LAKE_JUMP_BUTTON = pygame.Rect(W//2-65, H-65, 130, 42)


class LakeArrival:
    def __init__(self):
        self.jump_elapsed = None
        self.frames = {}
        self.jump_times = spread_durations(LAKE_JUMP_FRAME_TIMES, frame_count('lake_jump'))
        for prefix in ('lake_idle_exact', 'lake_jump'):
            for name in frame_names(prefix):
                try:
                    source = pygame.image.load(asset_path(name)).convert()
                    sw, sh = source.get_size()
                    cw, ch = min(sw, round(sh*W/H)), min(sh, round(sw*H/W))
                    source = source.subsurface(((sw-cw)//2, (sh-ch)//2, cw, ch))
                    self.frames[name] = pygame.transform.smoothscale(source, (W,H))
                except (OSError, pygame.error, ValueError):
                    self.frames[name] = None

    def start_jump(self):
        if self.jump_elapsed is None:
            self.jump_elapsed = 0.0

    def update(self, dt):
        if self.jump_elapsed is None:
            return False
        self.jump_elapsed += dt
        return self.jump_elapsed >= sum(self.jump_times)

    def draw(self, surface, elapsed):
        if self.jump_elapsed is None:
            name = frame_name('lake_idle_exact', int(elapsed / LAKE_IDLE_FRAME_TIME) + 1)
        else:
            remaining = self.jump_elapsed
            index = len(self.jump_times)
            for i, duration in enumerate(self.jump_times, 1):
                if remaining < duration:
                    index = i
                    break
                remaining -= duration
            name = frame_name('lake_jump', index)
        surface.fill((0,0,0))
        frame = self.frames.get(name)
        if frame is not None:
            surface.blit(frame, (0,0))
        else:
            scene_text(surface, 'Missing: '+name, W//2, H//2, SMALL)
        if self.jump_elapsed is None:
            scene_text(surface, 'Press J or click Jump to start your underwater adventure', W//2, H-88, FONT)
            button(surface, LAKE_JUMP_BUTTON, 'Jump')


def normalize_answer(value):
    text = str(value).strip().lower().replace(' ', '').replace('−', '-').replace('–', '-')
    # Accept "x = 6" for "6" (and the reverse), and "k = 2" for "2".
    for prefix in ('x=', 'y=', 'h=', 'k=', 'a='):
        if text.startswith(prefix):
            text = text[len(prefix):]
    return text.strip('.')


ANSWER_WORDS = {
    'up': ('up', 'upward', 'upwards', 'opensup', 'u'),
    'down': ('down', 'downward', 'downwards', 'opensdown', 'd'),
    'wider': ('wider', 'wide', 'widen', 'broader'),
    'narrower': ('narrower', 'narrow', 'thinner', 'skinnier', 'steeper'),
    'higher': ('higher', 'larger', 'greater', 'bigger', 'highervalue', 'more', 'increase'),
    'lower': ('lower', 'smaller', 'less', 'decrease'),
}


def parse_number(text):
    text = text.strip('()')
    if '/' in text:
        top, bottom = text.split('/', 1)
        return float(top) / float(bottom)
    return float(text)


def answers_match(response, answer, synonyms=()):
    response = normalize_answer(response)
    answer = normalize_answer(answer)
    if not response:
        return False
    if response == answer or any(response == normalize_answer(word) for word in synonyms):
        return True
    if response in ANSWER_WORDS.get(answer, ()):
        return True
    # Pairs such as a vertex: "(3,-5)" matches "3,-5" and "(3, -5.0)".
    if ',' in answer:
        want, got = answer.strip('()').split(','), response.strip('()').split(',')
        if len(want) != len(got):
            return False
        try:
            return all(abs(parse_number(w) - parse_number(g)) < 1e-6 for w, g in zip(want, got))
        except (ValueError, ZeroDivisionError):
            return False
    try:
        return abs(parse_number(response) - parse_number(answer)) < 1e-6
    except (ValueError, ZeroDivisionError):
        return False


class BoxChallenge:
    def __init__(self):
        self.stage = 'intro'
        self.elapsed = 0.0
        self.last_score = 0

    def update(self, dt):
        if self.stage in ('intro', 'attempt', 'success'):
            self.elapsed += dt
            if self.stage == 'intro' and self.elapsed >= BEDROOM_ATTEMPTS * BEDROOM_CYCLE:
                self.stage = 'choice'
            elif self.stage == 'attempt' and self.elapsed >= 2 * BEDROOM_CYCLE:
                self.stage = 'success' if self.escaped else 'box_fail'
                self.elapsed = 0.0
            elif self.stage == 'success' and self.elapsed >= ESCAPE_DURATION:
                self.stage = 'escaped'
        elif self.stage == 'feedback':
            if pygame.time.get_ticks() >= self.feedback_until:
                if self.retry_pending:
                    self.retry_pending = False
                    self.answer = ''
                    self.stage = 'question'
                    return
                self.q_index += 1
                self.wrong_count = 0
                self.hint = ''
                if self.q_index >= len(self.questions):
                    self.last_score = self.correct
                    self.try_box()
                else:
                    self.answer = ''
                    self.stage = 'question'

    def start_questions(self):
        bank = min(len(QUESTIONS), BOX_BANK_QUESTIONS, BOX_QUESTION_COUNT)
        self.questions = [dict(q, prompt=q['prompt'].replace('^2', '²')) for q in random.sample(QUESTIONS, bank)]
        seen = {q['prompt'] for q in self.questions}
        while len(self.questions) < BOX_QUESTION_COUNT:
            q = generated_question()
            if q['prompt'] not in seen:
                seen.add(q['prompt'])
                self.questions.append(q)
        random.shuffle(self.questions)
        self.q_index = 0
        self.correct = 0
        self.answer = ''
        self.wrong_count = 0
        self.retry_pending = False
        self.hint = ''
        self.feedback = ''
        self.stage = 'question'

    def submit_answer(self):
        if self.stage != 'question':
            return
        if not self.answer.strip():
            return
        q = self.questions[self.q_index]
        self.retry_pending = False
        if answers_match(self.answer, q['answer']):
            self.audio.effect("correct")
            self.correct += 1
            self.feedback = 'Correct! Frogo grows stronger.'
            delay = 1100
        else:
            self.audio.effect("incorrect")
            self.wrong_count += 1
            self.hint = 'Hint: ' + q.get('hint', 'Review vertex form.')
            self.retry_pending = self.wrong_count == 1
            self.feedback = ('Not quite. You have one more try.' if self.retry_pending
                                 else f'Incorrect. The correct answer is {q["answer"]}.')
            delay = 4500
        self.stage = 'feedback'
        self.feedback_until = pygame.time.get_ticks() + delay

    def try_box(self):
        self.escaped = self.last_score >= BOX_PASS_SCORE
        self.elapsed = 0.0
        self.stage = 'attempt'

    def draw(self, surface):
        stage = self.stage
        pose = BEDROOM_POSES[0][0]
        if stage in ('intro', 'attempt'):
            pose = bedroom_pose(self.elapsed, BEDROOM_POSES, loop=True)
        elif stage == 'success':
            pose = bedroom_pose(self.elapsed, ESCAPE_POSES)
        elif stage == 'escaped':
            pose = ESCAPE_POSES[-1][0]
        filename = pose
        art = images.load(filename, (W, H))
        if art is not None:
            surface.blit(art, (0, 0))
        else:
            background(surface, 'child_room.png', 'city')
            txt(surface, f'Missing artwork: assets/{filename}', W//2, 35, SMALL, RED, True)
        if stage in ('question', 'feedback'):
            # Keep the upper part of the bedroom visible during the quiz.
            q = self.questions[self.q_index]
            scene_text(surface, f'Question {self.q_index+1} of {len(self.questions)}   |   Correct: {self.correct}', W//2, 369)
            # Strength meter: fills toward the pass mark, so progress is visible.
            meter = pygame.Rect(W//2 - 180, 312, 360, 20)
            pygame.draw.rect(surface, (40, 52, 66), meter, border_radius=8)
            fill = meter.copy()
            fill.width = round(meter.width * min(1, self.correct / BOX_PASS_SCORE))
            if fill.width:
                pygame.draw.rect(surface, GREEN if self.correct >= BOX_PASS_SCORE else (233, 170, 52), fill, border_radius=8)
            pygame.draw.rect(surface, (230, 236, 240), meter, 2, border_radius=8)
            scene_text(surface, f'Strength {min(self.correct, BOX_PASS_SCORE)} / {BOX_PASS_SCORE}', W//2, 296, SMALL)
            scene_text(surface, q['prompt'], W//2, 410, SMALL)
            rounded(surface, pygame.Rect(280, 439, 360, 46), (255,255,255), 8, BLUE)
            txt(surface, self.answer, 295, 449, FONT)
            button(surface, QUIZ_SUBMIT_BUTTON, 'Submit (Enter)')
            if stage == 'feedback':
                scene_text(surface, self.feedback + '   (Enter: continue)', W//2, 512, SMALL)
            elif self.wrong_count:
                scene_text(surface, 'Final attempt', W//2, 512, SMALL)
            if self.hint:
                scene_text(surface, self.hint, W//2, 548, SMALL)
            button(surface, QUIZ_RESTART_BUTTON, 'Restart Questions')
            return
        if stage == 'intro':
            scene_text(surface, 'Frogo tries to escape, but he is not strong enough.', W//2, 570, FONT)
        elif stage == 'choice':
            scene_text(surface, f'Answer at least {BOX_PASS_SCORE} of {BOX_QUESTION_COUNT} questions correctly to give Frogo the strength to escape!', W//2, 550, SMALL)
            button(surface, QUIZ_CONTINUE_BUTTON, 'Start challenge')
        elif stage == 'attempt':
            scene_text(surface, f'Score: {self.last_score}/{BOX_QUESTION_COUNT}. Frogo tries to lift the lid again...', W//2, 570, FONT)
        elif stage == 'box_fail':
            scene_text(surface, f'Score: {self.last_score}/{BOX_QUESTION_COUNT}. Frogo needs {BOX_PASS_SCORE} to escape. Try again with new questions!', W//2, 550, SMALL)
            button(surface, QUIZ_CONTINUE_BUTTON, 'Retry challenge')
        elif stage == 'success':
            scene_text(surface, 'Frogo is strong enough! The lid is opening!', W//2, 570, FONT)
        elif stage == 'escaped':
            scene_text(surface, 'Frogo is free!', W//2, 550, MED)
            button(surface, QUIZ_CONTINUE_BUTTON, 'Continue adventure')

    def click(self, pos):
        if self.stage in ('question', 'feedback') and QUIZ_RESTART_BUTTON.collidepoint(pos):
            self.start_questions()
        elif self.stage in ('choice', 'box_fail') and QUIZ_CONTINUE_BUTTON.collidepoint(pos):
            self.start_questions()
        elif self.stage == 'question' and QUIZ_SUBMIT_BUTTON.collidepoint(pos):
            self.submit_answer()
        elif self.stage == 'escaped' and QUIZ_CONTINUE_BUTTON.collidepoint(pos):
            return True
        return False

    def key(self, event):
        if self.stage == 'feedback' and event.key in (pygame.K_RETURN, pygame.K_SPACE):
            # Skip the rest of the pause (but not in the first moment, so a
            # double-press on Submit does not skip the hint unread).
            self.feedback_until = min(self.feedback_until, max(pygame.time.get_ticks(), self.feedback_until - 4000))
            return
        if self.stage == 'question':
            if event.key == pygame.K_RETURN:
                self.submit_answer()
            elif event.key == pygame.K_BACKSPACE:
                self.answer = self.answer[:-1]
            elif event.unicode.isprintable() and len(self.answer) < 45:
                self.answer += event.unicode


STAGE_TITLES = {
    'tornado_intro': 'Tornado intro (story)', 'instructions': 'How to play',
    'child_capture': 'Boy catches Frogo (story)', 'box': 'Box quiz: escape the box',
    'convertible_ride': 'Car ride (story)', 'lake_arrival': 'Jump into the lake (story)',
    'pike_encounter': 'Pike quiz', 'sailboard': 'Swim to the sailboard',
    'sailboard_ride': 'Sailboard ride and fall (story)', 'ending': 'Ending',
}


def stage_label(index):
    """Readable name for a GAME_SEQUENCE entry, used by the developer stage list."""
    entry = GAME_SEQUENCE[index]
    key = entry.get('id', entry['type'])
    if entry['type'] == 'level' and key != 'sailboard':
        number = sum(e['type'] == 'level' and e.get('id') != 'sailboard' for e in GAME_SEQUENCE[:index+1])
        return f'Round {number} ({key})'
    return STAGE_TITLES.get(key, key.replace('_', ' ').capitalize())


def stage_rects():
    rows = (len(GAME_SEQUENCE) + 1) // 2
    return [pygame.Rect(170 + (i // rows) * 385, 112 + (i % rows) * 44, 370, 38) for i in range(len(GAME_SEQUENCE))]


EARLY_PREVIEW_KEYS = {pygame.K_F6: 'outdoor_escape', pygame.K_F10: 'convertible_ride'}
PREVIEW_KEYS = {pygame.K_F7: 'kitchen', pygame.K_F8: 'bedroom_escape', pygame.K_F9: 'child_capture'}


PIKE_QUESTIONS = [
    # (prompt, choices, index of correct choice, hint). All in vertex form,
    # the topic students have just learned.
    ('Which equation has its vertex at (-1, 4)?', ('y = (x - 1)² + 4','y = (x + 1)² + 4','y = (x + 1)² - 4'), 1, 'The vertex is (h, k), and (x + 1) means h = -1.'),
    ('Which equation opens downward?', ('y = 3(x - 1)² + 2','y = (x + 2)² - 5','y = -2(x - 4)² + 4'), 2, 'A negative a opens downward.'),
    ('What is the vertex of y = 2(x - 3)² - 5?', ('(3, -5)','(-3, -5)','(3, 5)'), 0, 'Read h and k from vertex form.'),
    ('Which makes y = a(x - 2)² + 1 narrower?', ('a = 0.5','a = 4','a = 1'), 1, 'A larger absolute value of a makes it narrower.'),
    ('y = (x - 3)² + 2 moves UP 5. What is the new equation?', ('y = (x - 8)² + 2','y = (x - 3)² + 7','y = (x + 2)² + 2'), 1, 'Moving up or down changes k.'),
    ('What is the minimum of y = (x - 4)² - 7?', ('-7','4','7'), 0, 'The minimum is the y-coordinate of the vertex.'),
    ('Which parabola is the widest?', ('y = 3(x - 1)²','y = (x - 1)²','y = 0.2(x - 1)²'), 2, 'The smaller |a| is, the wider the parabola.'),
    ('What is the axis of symmetry for zeros -2 and 8?', ('x = 6','x = 5','x = 3'), 2, 'Find the midpoint of the two zeros.'),
]
PIKE_CHARGE_NEEDED = len(PIKE_QUESTIONS)


class PikeEncounter:
    """Answer correctly to charge Frogo's kick. A wrong answer brings that
    question back later (so guessing does not charge the bar). Choices are
    shuffled every time a question is shown. The pike stays where it is."""
    def __init__(self):
        self.phase = 'chase'
        self.t = 0.0
        self.index = 0  # number of charged answers (drives the progress bar)
        self.hint = ''
        self.closeness = 0
        self.queue = random.sample(range(len(PIKE_QUESTIONS)), len(PIKE_QUESTIONS))
        self.missed = set()
        self.buttons = [pygame.Rect(320, 420+i*49, 460, 42) for i in range(3)]
        self.shuffle_choices()

    def shuffle_choices(self):
        self.order = random.sample(range(3), 3)

    def current(self):
        return PIKE_QUESTIONS[self.queue[0]]

    def update(self, dt):
        if self.phase != 'quiz':
            self.t += dt
        if self.phase == 'chase' and self.t >= 3.2:
            self.phase, self.t = 'quiz', 3.2
        return self.phase == 'kick' and self.t >= 2.2

    def choose(self, i):
        if self.phase != 'quiz':
            return
        q = self.current()
        if self.order[i] != q[2]:
            self.audio.effect("incorrect")
            self.closeness = min(3, self.closeness + 1)
            self.hint = 'Not quite! ' + q[3]
            if self.queue[0] not in self.missed:
                self.missed.add(self.queue[0])
                self.queue.append(self.queue[0])  # ask it again later
            self.shuffle_choices()
            return
        self.audio.effect("correct")
        number = self.queue.pop(0)
        if number not in self.queue:  # a missed question charges only when re-asked
            self.index = min(PIKE_CHARGE_NEEDED, self.index + 1)
        self.hint = ''
        self.closeness = max(0, self.closeness - 1)
        self.shuffle_choices()
        if not self.queue:
            self.index = PIKE_CHARGE_NEEDED
            self.phase, self.t = 'kick', 0.0
            self.audio.effect('kick')

    def draw(self, surface):
        background(surface, cycle_frame('underwater_no_rocks', 400), 'water')
        t = min(1., self.t/3.2) if self.phase == 'chase' else 1.
        fx, fy = 320+360*t, 440-155*t
        if self.phase == 'kick':
            n = min(1., self.t/1.7)
            px, py = 385-850*n, 375+330*n
            frames = frame_count('pike_chase')
            frame = frames if self.t < .25 else max(1, frames//2)
        else:
            px, py = -160+545*t, 650-275*t
            frames = frame_count('pike_chase')
            frame = min(frames, 1+int(t*frames))
        size = (360, 180)
        pic = images.load(frame_name('pike_chase', frame), size)
        if pic is not None:
            surface.blit(pic, pic.get_rect(center=(round(px+90),round(py-40))))
        pose = 'water_idle' if self.phase == 'quiz' else swim_pose(int(self.t*12))
        if self.phase == 'kick' and self.t < .35:
            pose = swim_pose(3)
        frog_sprite(surface,fx,fy,pose=pose,scale=1.25)
        if self.phase == 'quiz':
            rounded(surface,pygame.Rect(215,20,670,100),(245,249,250),12)
            txt(surface,'Charge Frogo’s defensive power!',550,45,MED,INK,True)
            pygame.draw.rect(surface,(175,185,190),(305,78,490,22),border_radius=7)
            pygame.draw.rect(surface,GREEN,(305,78,round(490*self.index/PIKE_CHARGE_NEEDED),22),border_radius=7)
            txt(surface,f'{self.index} / {PIKE_CHARGE_NEEDED}',550,89,SMALL,INK,True)
            rounded(surface,pygame.Rect(190,365,720,255),(245,249,250),12)
            q = self.current()
            txt(surface,q[0],550,389,SMALL,INK,True)
            for i,rect in enumerate(self.buttons):
                button(surface,rect,f'{i+1}. {q[1][self.order[i]]}')
            if self.hint:
                txt(surface,self.hint,550,593,SMALL,RED if self.closeness else INK,True)
        elif self.phase == 'kick':
            scene_text(surface,'Power kick!',550,55,MED)
        else:
            scene_text(surface,'Watch out, Frogo!',550,55,MED)

# ============================ FLIES, STARS AND EFFECTS ============================
# Each bonus fly sits at whole-number graph coordinates. A jump whose VERTEX is
# the fly passes through it, so students learn "the vertex is the top (or the
# bottom) of the path". Every position below was checked by tools/place_flies.py:
# the parabola with that vertex through Frogo's start is a valid first jump and
# reaches the fly. Remove a level's entry to hide its fly.
BONUS_FLIES = {
    'park_1': (2, 2), 'park_2': (2, -1), 'bedroom_escape': (1, 7), 'kitchen': (6, 6),
    'outdoor_escape': (-8, 0), 'lake_1': (2, -8), 'lake_2': (-1, -8), 'lake_3': (-8, -8),
    'round9': (8, 3), 'lily_2': (-3, -8),
    # No fly on 'sailboard' or 'lily_1': every reachable spot there needed a bump
    # or swimming past the goal. Those rounds give the third star for no bumps.
}
FLY_RADIUS = 30  # pixels from Frogo's feet that count as a catch
# Stars per round: one for finishing, one for catching the fly, one for no bumps.
# Rounds without a fly give the fly star for free.
STAR_RULES_SECONDS = 20.0   # after the first round: the rules panel (Enter/Space/click continues)
STAR_SUMMARY_SECONDS = 1.6  # later rounds before a cutscene: a short look at the stars
STAR_TOAST_MS = 3000        # later rounds: small stars shown at the start of the next round


def star_points(cx, cy, outer, inner=None):
    inner = inner or outer * .45
    return [(cx + (outer if i % 2 == 0 else inner) * math.sin(i * math.pi / 5),
             cy - (outer if i % 2 == 0 else inner) * math.cos(i * math.pi / 5)) for i in range(10)]


def draw_star(surface, cx, cy, size, filled):
    points = star_points(cx, cy, size)
    if filled:
        pygame.draw.polygon(surface, (255, 206, 60), points)
        pygame.draw.polygon(surface, (166, 106, 20), points, 2)
    else:
        pygame.draw.polygon(surface, (90, 104, 118), points)
        pygame.draw.polygon(surface, (205, 214, 222), points, 2)


FLY_IMAGE = 'fly.png'                 # optional artwork; drawn in code if missing
WATER_BUG_IMAGE = 'water_bug'          # optional underwater art: water_bug.png or water_bug_1.png, _2 ...
FLY_IMAGE_SIZE = (36, 36)


def bonus_art(name):
    """Optional artwork for the bonus: one still image or numbered frames."""
    if frame_names(name[:-4] if name.endswith('.png') else name):
        return cycle_frame(name[:-4] if name.endswith('.png') else name, 90)
    still = name if name.endswith('.png') else name + '.png'
    return still if os.path.isfile(asset_path(still)) else None


def draw_water_bug(surface, x, y, t):
    """A little diving beetle paddling in place, trailing tiny bubbles."""
    stroke = math.sin(t * 9)
    leg = (35, 22, 14)
    # Oar-like back legs sweep back and forth; middle and front legs wiggle.
    for side in (-1, 1):
        for root_dx, length, phase, width in ((-7, 17, 0.0, 3), (0, 10, 1.6, 2), (7, 9, 3.1, 2)):
            swing = math.sin(t * 9 + phase)
            angle = math.radians(180 + 35 * side + 25 * swing) if root_dx < 0 else math.radians(90 * side + 20 * swing)
            ex = x + root_dx + length * math.cos(angle)
            ey = y + side * 4 + length * math.sin(angle) * (1 if root_dx < 0 else 0.6)
            pygame.draw.line(surface, leg, (round(x + root_dx), round(y + side * 4)), (round(ex), round(ey)), width)
    body = pygame.Rect(0, 0, 30, 19)
    body.center = (round(x), round(y))
    pygame.draw.ellipse(surface, (236, 214, 170), body)                                     # pale rim
    pygame.draw.ellipse(surface, (156, 70, 38), body.inflate(-5, -5))                         # shell
    pygame.draw.ellipse(surface, (30, 16, 10), body, 2)
    pygame.draw.line(surface, (60, 28, 14), (body.left + 6, body.centery), (body.right - 6, body.centery), 2)
    pygame.draw.ellipse(surface, (240, 170, 130), (body.left + 7, body.top + 4, 8, 4))       # shine
    head = (round(x + 15), round(y))
    pygame.draw.circle(surface, (30, 16, 10), head, 7)
    pygame.draw.circle(surface, (120, 56, 30), head, 5)
    for dy in (-3, 3):
        pygame.draw.circle(surface, (255, 255, 255), (head[0] + 3, head[1] + dy), 2)
        pygame.draw.circle(surface, (10, 10, 10), (head[0] + 4, head[1] + dy), 1)
    for i in range(3):
        rise = (t * 0.9 + i / 3) % 1
        bx = x - 10 + 4 * math.sin(t * 3 + i * 2)
        by = y - 10 - 30 * rise
        pygame.draw.circle(surface, (225, 245, 255), (round(bx), round(by)), max(1, round(3 - 2 * rise)), 1)


def draw_fly(surface, x, y, t, underwater=False):
    """The bonus to catch: a buzzing fly in the air, a water bug underwater.

    Optional artwork: assets/images/fly.png (or fly_1.png, fly_2.png ... to animate)
    and water_bug.png (or water_bug_1.png ...)."""
    bob = math.sin(t * 5) * 3
    y = y + bob
    glow = pygame.Surface((64, 64), pygame.SRCALPHA)
    pulse = 40 + 25 * (1 + math.sin(t * 4))
    colour = (200, 250, 255) if underwater else (255, 240, 120)
    pygame.draw.circle(glow, colour + (int(pulse),), (32, 32), 26)
    surface.blit(glow, (x - 32, y - 32))
    name = bonus_art(WATER_BUG_IMAGE if underwater else FLY_IMAGE)
    art = images.load(name, FLY_IMAGE_SIZE) if name else None
    if art is not None:
        surface.blit(art, art.get_rect(center=(round(x), round(y))))
        return
    if underwater:
        draw_water_bug(surface, x, y, t)
        return
    flap = abs(math.sin(t * 30))
    wing = pygame.Surface((40, 30), pygame.SRCALPHA)
    pygame.draw.ellipse(wing, (230, 245, 255, 170), (2, 14 - 12 * flap, 16, 12))
    pygame.draw.ellipse(wing, (230, 245, 255, 170), (20, 14 - 12 * flap, 16, 12))
    surface.blit(wing, (x - 20, y - 20))
    pygame.draw.ellipse(surface, (35, 38, 44), (x - 9, y - 6, 18, 12))
    pygame.draw.circle(surface, (170, 30, 30), (round(x + 8), round(y - 1)), 4)
    pygame.draw.circle(surface, (255, 255, 255), (round(x + 9), round(y - 2)), 1)


def segment_distance(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    t = 0 if length == 0 else max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / length))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def pretty_name(name):
    return {'blue_car': 'car', 'lower_branch': 'branch', 'silver_hull': 'boat',
            'foot_strap': 'foot strap', 'fallen_log': 'log'}.get(name, name.replace('_', ' '))


class Game:
    def __init__(self):
        self.running = True
        self.menu = False
        self.message = ''
        self.message_until = 0
        self.grid_on = True
        self.grid_layer = None
        self.level = None
        self.obstacles = []
        self.frog_x = float(START_X)
        self.frog_y = float(GROUND_Y)
        self.jump_x_offset = 0.0
        self.jump_start = START_X
        self.jump_elapsed = 0
        self.landing_animation = 0.0
        self.crouch_remaining = 0.0
        self.jump_duration = 1
        self.jump_vx = 0.0  # Constant horizontal velocity in graph units per second.
        self.jump_end_x = START_X
        self.jump_y_start = GROUND_Y
        self.parabola = None
        self.has_plotted = False
        self.curve_valid = False
        self.launch_plan = None
        self.last_curve = None
        self.curve_until = 0
        self.jumping = False
        self.recovering = False
        self.recovery_elapsed = 0
        self.recovery_start = (0,0)
        self.recovery_target = (0,0)
        self.recovery_type = 'back'
        self.recovery_duration = 1
        self.recovery_side = 'back'
        self.landed_on = None
        self.launch_platform = None
        self.scene_elapsed = 0
        self.convertible = None
        self.lake_arrival = None
        self.level_fade = 0.0
        self.tornado_intro = None
        self.capture_scene = None
        self.capture_error = None
        self.tornado_error = None
        self.box = None
        self.inputs = [InputBox(861, 14, 'a', '-0.25')]
        for fragment, label, value in (('(x −', 'h', '-4.46'), (')² +', 'k', '-2.00')):
            x = self.inputs[-1].rect.right + EQUATION_FONT.size(fragment)[0] + 4
            self.inputs.append(InputBox(x, 14, label, value))
        self.plot_btn = pygame.Rect(846, 62, 68, 21)
        self.jump_btn = pygame.Rect(924, 62, 65, 21)
        self.restart_btn = pygame.Rect(999, 62, 78, 21)
        self.menu_btn = pygame.Rect(1000, H-38, 88, 30)
        self.next_btn = pygame.Rect(435, 555, 230, 48)
        self.held_adjustment = None  # (input index, direction, source)
        self.held_elapsed = 0.0
        self.held_repeats = 0
        self.round_total = sum(entry['type'] == 'level' and entry.get('id') not in ('practice','sailboard') for entry in GAME_SEQUENCE)
        self.round_number = 0
        self.particles = []
        self.shake = 0.0
        self.round_results = {}
        self.star_toast = None
        self.level_id = None
        self.fly_caught = False
        self.fly_prev = None
        self.mistakes = 0
        self.jumps = 0
        self.failed_curve = None
        self.audio = GameAudio()
        self.enter_sequence(0)

    def notify(self, msg, seconds=3):
        self.message = msg
        self.message_until = pygame.time.get_ticks() + int(seconds*1000)

    def advance(self):
        self.enter_sequence(self.sequence_index + 1)

    # ------------------------------------------------------------ effects
    def burst(self, x, y, color, count=10, speed=140, gravity=420, life=.55, size=4, rise=False):
        for _ in range(count):
            angle = random.uniform(-math.pi, 0) if not rise else random.uniform(-2.4, -.7)
            v = random.uniform(.35, 1) * speed
            self.particles.append(dict(x=x, y=y, vx=math.cos(angle)*v, vy=math.sin(angle)*v,
                                       life=life, max=life, color=color, size=size,
                                       gravity=-60 if rise else gravity))

    def float_text(self, x, y, text):
        self.particles.append(dict(x=x, y=y, vx=0, vy=-45, life=1.4, max=1.4, text=text, gravity=0))

    def update_effects(self, dt):
        self.shake = max(0.0, self.shake - dt)
        alive = []
        for p in self.particles:
            p['life'] -= dt
            if p['life'] <= 0:
                continue
            p['vy'] += p['gravity'] * dt
            p['x'] += p['vx'] * dt
            p['y'] += p['vy'] * dt
            alive.append(p)
        self.particles = alive

    def draw_effects(self, surface):
        for p in self.particles:
            fade = max(0.0, p['life'] / p['max'])
            if 'text' in p:
                scene_text(surface, p['text'], round(p['x']), round(p['y']), FONT)
                continue
            r = max(1, round(p['size'] * (0.5 + fade)))
            dot = pygame.Surface((r*2+2, r*2+2), pygame.SRCALPHA)
            pygame.draw.circle(dot, (*p['color'], round(255*fade)), (r+1, r+1), r)
            surface.blit(dot, (round(p['x'])-r-1, round(p['y'])-r-1))

    def bump(self, obstacle, underwater=False):
        """Count a mistake, shake the screen, and explain the miss with numbers."""
        self.mistakes += 1
        if self.parabola is not None:
            a, h, k = self.parabola
            self.failed_curve = (a, h + self.jump_x_offset, k)
        self.shake = .22
        if underwater:
            self.burst(self.frog_x, self.frog_y-15, (200, 235, 255), 14, 110, 0, .8, 5, rise=True)
            return
        self.burst(self.frog_x, self.frog_y-15, (255, 240, 150), 12, 190, 300, .45, 4)
        spec = getattr(obstacle, 'spec', None) or {}
        if not spec.get('name') or self.parabola is None:
            return
        name = pretty_name(spec['name'])
        x = self.world_x(self.frog_x)
        if spec.get('vehicle'):
            self.notify(f'The {name} bumped Frogo! Time your jump for a gap in traffic.', 6)
        elif spec['name'] == 'lower_branch' and getattr(self, 'outdoor_roof_launch', False):
            self.notify(f'Frogo hit the branch near x = {x:.1f}. Keep k just above {ROOF_MIN_VERTEX_K:g} '
                        'and move the vertex further right (larger h) for a wider jump.', 8)
        elif spec['name'] == 'lower_branch':
            self.notify(f'Frogo hit the branch near x = {x:.1f}. Lower the vertex: try a smaller k.', 6)
        else:
            gap = self.world_y(obstacle.rect.top) - self.world_y(self.frog_y)
            if gap > .3:
                self.notify(f'Frogo hit the {name} near x = {x:.1f}, about {gap:.1f} units too low. '
                            'Try a higher vertex (larger k).', 7)
            else:
                self.notify(f'Frogo came down on the {name} near x = {x:.1f}. '
                            'Change h or a so he lands past it.', 7)

    def fly_pixels(self):
        fx, fy = BONUS_FLIES[self.level_id]
        return self.pixel_x(fx), self.pixel_y(fy)

    def check_fly(self):
        if self.level_id not in BONUS_FLIES or self.fly_caught:
            return
        here = (self.frog_x, self.frog_y)
        if not self.jumping:
            self.fly_prev = here
            return
        target = self.fly_pixels()
        if segment_distance(target, self.fly_prev or here, here) <= FLY_RADIUS:
            self.fly_caught = True
            self.audio.effect('fly', .7)
            underwater = bool(self.level.get('underwater') or self.level.get('lily'))
            self.burst(*target, (200, 245, 255) if underwater else (255, 225, 90), 18, 170, 120, .7, 4)
            self.float_text(target[0], target[1]-30, 'Got the water bug!' if underwater else 'Got the fly!')
        self.fly_prev = here

    def record_round(self):
        has_fly = self.level_id in BONUS_FLIES
        stars = 1 + bool(self.fly_caught or not has_fly) + (self.mistakes == 0)
        previous = self.round_results.get(self.level_id)
        result = dict(title=self.level.get('title', self.level_id), stars=stars, fly=self.fly_caught,
                      has_fly=has_fly, bumps=self.mistakes, jumps=self.jumps)
        if previous is None or stars >= previous['stars']:
            self.round_results[self.level_id] = result
        style = 'compact' if getattr(self, 'star_rules_shown', False) else 'rules'
        self.star_rules_shown = True
        self.star_toast = (result, pygame.time.get_ticks() + STAR_TOAST_MS, style)
        self.audio.effect('star', .6)

    def finish_summary(self):
        self.star_toast = None
        self.enter_sequence(self.summary_next)

    def total_stars(self):
        return sum(r['stars'] for r in self.round_results.values())

    def draw_star_toast(self, surface):
        if not self.star_toast or pygame.time.get_ticks() > self.star_toast[1]:
            return
        result, _, style = self.star_toast
        if style == 'compact':
            # Small and out of the way: just the stars this round earned.
            for i in range(3):
                draw_star(surface, W//2 - 34 + 34*i, 44, 14, i < result['stars'])
            scene_text(surface, f"+{result['stars']} star{'s' if result['stars'] != 1 else ''}", W//2, 74, SMALL)
            return
        panel = pygame.Rect(0, 0, 560, 300)
        panel.center = (W//2, 215)
        rounded(surface, panel, (248, 250, 252), 16, (166, 106, 20))
        txt(surface, 'Round complete!', W//2, panel.top + 28, MED, INK, True)
        for i in range(3):
            draw_star(surface, W//2 - 70 + 70*i, panel.top + 80, 26, i < result['stars'])
        txt(surface, 'Each round can earn 3 stars:', W//2, panel.top + 128, FONT, INK, True)
        lines = ('Completing the round earns a star.',
                 'Catching the fly (or water bug) earns an extra star - aim your vertex at it.',
                 'Finishing with no bumps earns an extra star.')
        for i, line in enumerate(lines):
            draw_star(surface, panel.left + 40, panel.top + 166 + i*28, 9, True)
            txt(surface, line, panel.left + 58, panel.top + 156 + i*28, SMALL, INK)
        txt(surface, 'Press Enter or click to continue', W//2, panel.bottom - 22, SMALL, BLUE, True)

    def preview(self, entry_id):
        index = next((i for i, entry in enumerate(GAME_SEQUENCE)
                      if entry.get('id') == entry_id), None)
        if index is not None:
            self.enter_sequence(index, preview=True)

    def enter_sequence(self, index, preview=False):
        if (not preview and self.level_id is not None and index == getattr(self, 'sequence_index', -1) + 1
                and self.mode in ('level', 'level_complete', 'stairs_descent', 'window_escape')):
            self.record_round()
            following = GAME_SEQUENCE[index] if index < len(GAME_SEQUENCE) else {'type': 'ending'}
            rules = self.star_toast[2] == 'rules'
            if rules or following['type'] != 'level':
                # Pause on the finished round: the first time to explain the
                # stars (until the player continues), otherwise briefly so the
                # stars are not drawn over a cutscene (car ride, capture, pike).
                self.mode = 'round_summary'
                self.summary_next = index
                self.summary_elapsed = 0.0
                self.summary_length = STAR_RULES_SECONDS if rules else STAR_SUMMARY_SECONDS
                self.jumping = self.recovering = False
                self.star_toast = (self.star_toast[0], pygame.time.get_ticks() + int(self.summary_length*1000), self.star_toast[2])
                self.message_until = 0
                return
        if index == 0:
            self.round_results = {}
        from_lake = self.lake_arrival is not None
        self.lake_arrival = None
        from_car = self.convertible is not None
        if from_car:
            self.convertible.stop()
            self.convertible = None
        self.held_adjustment = None
        self.level_fade = 0.0
        self.sequence_index = index
        if self.sequence_index >= len(GAME_SEQUENCE):
            self.mode = 'ending'
            return
        entry = GAME_SEQUENCE[self.sequence_index]
        self.mode = entry['type']
        self.menu = False
        if self.mode == 'level':
            self.round_number = sum(e['type'] == 'level' and e.get('id') != 'sailboard' for e in GAME_SEQUENCE[:self.sequence_index+1])
            self.load_level(entry['id'])
            if not preview and (from_car or from_lake):
                self.level_fade = CAR_FADE_IN
        elif self.mode == 'scene':
            self.scene_elapsed = 0
            if entry.get('id') == 'convertible_ride':
                self.convertible = ConvertibleScene()
            if entry.get('id') == 'lake_arrival':
                self.lake_arrival = LakeArrival()
            if entry.get('id') == 'child_capture':
                self.capture_scene = None
                self.capture_error = None
        elif self.mode == 'box':
            self.box = BoxChallenge()
            self.box.audio = self.audio
        elif self.mode == 'pike':
            self.pike = PikeEncounter()
            self.pike.audio = self.audio

    def load_level(self, level_id):
        self.level = dict(LEVELS[level_id])
        self.level_id = level_id
        self.fly_caught = False
        self.fly_prev = None
        self.mistakes = 0
        self.jumps = 0
        self.failed_curve = None
        self.particles = []
        self.grid_layer = None
        if level_id == 'practice':
            self.grid_on = True
        self.restart_level(notify=False)
        if self.level.get('underwater') or self.level.get('shore'):
            a = 0.035
        else:
            a = 0.06 if self.level['mode'] == 'positive' else -0.14
        self.set_default_equation(a, self.world_x(336.3) if level_id == 'park_1' else self.world_x(self.level.get('start_x', START_X) + 240))
        if level_id == 'lake_2':
            for box in self.inputs:
                box.value = '0'
        if self.level.get('airborne_exit'):
            self.set_default_equation(-0.06, self.world_x(900))
        self.notify(self.level.get('intro') or self.level.get('intro_text', ''), 12 if self.level.get('sail_goal') else 5)

    def set_default_equation(self, a, h):
        """Fill in a starting equation that gives a valid first jump.

        Prefer friendly numbers (h to the nearest 0.5, k to one decimal) and
        keep them only if the jump is still valid; otherwise use exact values.
        """
        x, y = self.world_x(self.level.get('start_x', START_X)), self.world_y(self.level.get('ground_y', GROUND_Y))
        a = round(a, 3)
        exact_h = round(h, 2)
        candidates = []
        for h_try in (round(h*2)/2, exact_h):
            k_try = y - a*(x-h_try)**2
            candidates.append((a, h_try, round(k_try, 1)))
            candidates.append((a, h_try, round(k_try, 2)))
        for values in candidates:
            for box, value in zip(self.inputs, values):
                box.value = format_value(value)
            if self.default_is_valid():
                return
        for box, value in zip(self.inputs, (a, exact_h, y - a*(x-exact_h)**2)):
            box.value = format_value(round(value, 3))

    def default_is_valid(self):
        saved = (self.parabola, self.has_plotted, self.curve_valid, self.launch_plan,
                 self.last_curve, self.message, self.message_until)
        self.plot(silent=True, validate_launch=True)
        valid = self.curve_valid
        (self.parabola, self.has_plotted, self.curve_valid, self.launch_plan,
         self.last_curve, self.message, self.message_until) = saved
        return valid

    def restart_level(self, notify=True):
        # Restart resets position and moving obstacles, but deliberately keeps input values.
        self.frog_x, self.frog_y = float(self.level.get('start_x', START_X)), float(self.level.get('ground_y', GROUND_Y))
        if self.level.get('lily'):
            self.level['underwater'] = not self.level.get('shore', False)
            self.level['mode'] = 'both'
            self.lily_pad = 1 if self.level.get('shore') else 0
            self.lily_climb = 0.0
            self.lily_diving = False
        self.sail_finishing = False
        self.obstacles = [Obstacle.from_spec(spec) for spec in self.level['obstacles']]
        self.decorations = [Obstacle.from_spec(spec) for spec in self.level.get('decorations', [])]
        self.jumping = self.recovering = False
        self.trap = None
        self.trap_answer = self.trap_hint = ""
        self.landing_animation = self.crouch_remaining = 0.0
        self.landed_on = None
        self.launch_platform = None
        self.tire_passed = False
        self.parabola = None
        self.has_plotted = False
        self.curve_valid = False
        self.launch_plan = None
        self.last_curve = None
        self.curve_until = 0
        if notify:
            self.notify('Round restarted. Adjust your quadratic and try again.')

    def world_x(self, px):
        return screen_to_world(px, ORIGIN_Y)[0]

    def world_y(self, py):
        return screen_to_world(ORIGIN_X, py)[1]

    def pixel_x(self, x):
        return world_to_screen(x, 0)[0]

    def pixel_y(self, y):
        return world_to_screen(0, y)[1]

    def equation_y(self, x):
        a, h, k = self.parabola
        return quadratic_y(a, h, k, x)

    def plot(self, silent=False, validate_launch=False):
        if self.jumping or self.recovering or self.landing_animation > 0:
            return
        self.curve_valid = False
        self.launch_plan = None
        self.last_curve = None
        def reject(reason):
            self.jump_reason = reason
            if not silent:
                self.notify(reason, 5)
        try:
            a, h, k = (float(box.value) for box in self.inputs)
        except ValueError:
            self.parabola = None
            return reject('Enter valid numbers for a, h and k.')
        if not all(math.isfinite(v) for v in (a,h,k)) or a == 0:
            self.parabola = None
            return reject('Use finite values and a nonzero a.')
        self.parabola = (a,h,k)
        self.has_plotted = True
        self.last_curve = None
        if not validate_launch:
            if not silent:
                self.notify('',0)
            return
        if max(abs(h),abs(k)) > 10000 or not 0.001 <= abs(a) <= 100:
            return reject('Adjust the vertex and use an a magnitude from 0.001 to 100 to move Frogo.')
        allowed = self.level['mode']
        if self.level['theme'] == 'practice' and a > 0:
            return reject('Positive parabola plotted. Use negative a to jump upward.')
        if allowed == 'negative' and a > 0:
            return reject('Use a negative a for an upward jump.')
        if allowed == 'positive' and a < 0:
            return reject('Use a positive a for a downward dive.')
        x0, y0 = self.world_x(self.frog_x), self.world_y(self.frog_y)
        if self.level.get('underwater'):
            # Find a nearby point on either branch, including the vertex.
            radius = LAUNCH_TOLERANCE_UNITS
            left, right = x0-radius, x0+radius
            count = max(1, math.ceil(2*radius*SCALE*8))
            candidates = [left+(right-left)*i/count for i in range(count+1)]
            candidates.append(x0)
            if left <= h <= right:
                candidates.append(h)
            root = right_intersection(a,h,k,y0)
            if root is not None:
                candidates.extend(x for x in (root,2*h-root) if left <= x <= right)
            def distance(x):
                return math.hypot(x-x0, quadratic_y(a,h,k,x)-y0)
            sx = min(candidates, key=distance)
            if distance(sx) > radius:
                return reject('Bring the parabola closer to the yellow dot.')
            leftward = self.level.get('title') == 'Lake: Under the Boat' and h < sx
            self.launch_plan = (sx, self.world_x(-100 if leftward else W+100), 0.0)
            self.curve_valid = True
            self.jump_reason = ''
            return
        if h <= x0 - LAUNCH_TOLERANCE_UNITS:
            return reject('Move the vertex to the right of Frogo.')
        ground = self.world_y(self.level.get('lily_rest_y', 330 if self.level.get('shore') else 332) if self.level.get('lily') else self.level.get('ground_y', GROUND_Y))
        # Match the frog's current height exactly; forgive horizontal error only.
        root = right_intersection(a,h,k,y0)
        sx = None if root is None else 2*h-root
        if sx is None or sx >= h:
            return reject('The launch branch must reach Frogo’s current height. Adjust k.')
        end = right_intersection(a,h,k,y0 if self.level.get('underwater') else ground)
        offset = x0-sx
        max_landing_x = W + (600 if self.level.get('tire_gate') else 400 if self.level.get('window_goal') else 600 if self.level.get('outdoor') and self.landed_on is not None and self.landed_on.spec.get('name') == 'blue_car' else 240)
        # Diagnose range/height first when the curve is visibly near Frogo.
        if abs(offset) > LAUNCH_TOLERANCE_UNITS:
            nearby = launch_point(a,h,k,x0,y0,ground,15/SCALE) is not None
            if nearby and end is not None and self.pixel_x(end) > max_landing_x:
                return reject('This jump is too far. Choose a narrower parabola.')
            if nearby and not -60 <= self.pixel_y(k) <= H+60:
                return reject('The vertex is too far above or below the screen.')
            if nearby:
                return reject('Curve is near Frogo, but its launch at his feet is too far horizontally.')
            return reject('Bring the launch branch closer to Frogo at his current height.')
        if end is None or end <= sx + 0.03 or self.pixel_x(end) <= self.frog_x + 1:
            return reject('The curve needs a landing point to the right of Frogo.')
        if self.level['theme'] == 'practice' and self.pixel_x(end) > W-35:
            return reject('Choose a landing point inside the grid, or press R to restart.')
        if self.pixel_x(end) > max_landing_x:
            return reject('The landing is too far beyond the screen. Move the vertex left.')
        if not -60 <= self.pixel_y(k) <= H+60:
            return reject('The vertex is too far above or below the screen.')
        if (self.level.get('outdoor') and self.landed_on is not None
                and self.landed_on.spec.get('name') == 'blue_car'):
            if k <= ROOF_MIN_VERTEX_K:
                return reject(f'From the car roof, jump high: the vertex must be higher than {ROOF_MIN_VERTEX_K:g} (k > {ROOF_MIN_VERTEX_K:g}).')
            if self.pixel_x(end) < W+20:
                return reject('Jump far enough to leave the right edge of the screen.')
        self.launch_plan = (sx, end, 0.0)
        self.curve_valid = True
        self.jump_reason = ''
        if not silent:
            self.notify('',0)

    def launch(self):
        if self.level.get('lily') and self.lily_climb > 0:
            return
        if self.level.get('underwater') and self.jumping:
            if self.swim_clear(self.frog_x,self.frog_y,12):
                self.swim_stop()
                self.notify('Plot a new parabola from here.',3)
            return
        if self.jumping or self.recovering or self.landing_animation > 0:
            self.notify('Wait until Frogo finishes moving.', 2)
            return
        if not self.has_plotted:
            self.notify('Press Enter to plot your quadratic first.')
            return
        # Revalidate current inputs and position, including after live edits.
        self.plot(silent=True, validate_launch=True)
        if not self.curve_valid:
            self.notify(self.jump_reason, 5)
            return
        a,h,k = self.parabola
        sx,end,self.jump_x_offset = self.launch_plan
        if self.level.get('window_goal'):
            self.kitchen_safe_launch = (self.frog_x, self.frog_y)
            self.kitchen_safe_platform = self.landed_on
            if self.landed_on is not None:
                left, right, _ = self.landing_surface(self.landed_on, self.frog_x)
                if not left+12 <= self.pixel_x(sx) <= right-12:
                    self.notify('Bring the launch branch closer to Frogo on the platform.', 4)
                    return
        if self.level.get('outdoor'):
            self.outdoor_safe_launch = (self.frog_x, self.frog_y)
            self.outdoor_safe_platform = self.landed_on
            if self.landed_on is not None and self.landed_on.spec.get('name') == 'blue_car':
                left, right, _ = self.landing_surface(self.landed_on, self.frog_x)
                if not left <= self.pixel_x(sx) < right:
                    self.notify('Bring the launch branch closer to Frogo on the roof.', 4)
                    return
        # Align to the entered curve, rather than translating the equation.
        self.frog_x = self.pixel_x(sx)
        if self.level.get('underwater'):
            self.frog_y = self.pixel_y(quadratic_y(a,h,k,sx))
        if self.level.get('shore') and self.lily_pad == 1 and a > 0:
            self.level['underwater'] = True
            self.lily_diving = True
            self.audio.effect('small_splash')
        self.jump_start = self.frog_x
        self.jump_y_start = self.frog_y
        if self.level.get('underwater'):
            self.swim_history = [(self.frog_x, self.frog_y)]
            self.swim_clears_screen = False
        self.jump_end_x = (W if self.level.get('underwater') and self.level.get('title') not in ('Lake: Under the Boat', 'Lake: Tight Passages') else self.pixel_x(end+self.jump_x_offset))
        self.jump_vx = horizontal_velocity(a, 9.8 if self.level['theme'] == 'water' else SIMULATED_GRAVITY)
        if self.level.get('underwater') and end < sx:
            self.jump_vx = -self.jump_vx
        self.jump_duration = abs((end-sx)/self.jump_vx)
        self.jump_elapsed = 0
        self.landing_animation = 0.0
        self.jumping = True
        self.jumps += 1
        self.sail_finishing = False
        self.failed_curve = None
        self.fly_prev = (self.frog_x, self.frog_y)
        if self.level.get('underwater'):
            self.swim_clears_screen = self.predict_swim_exit()
        self.crouch_remaining = 0.0 if self.level.get('underwater') else 0.47
        if not self.level.get("underwater") and not (self.level.get("shore") and self.lily_pad == 1):
            self.audio.effect("jump")
        self.launch_platform = self.landed_on
        self.outdoor_roof_launch = bool(self.level.get('outdoor') and self.landed_on is not None and self.landed_on.spec.get('name') == 'blue_car')
        self.landed_on = None

    def frog_visual(self):
        """One pose and angle for both drawing and collision detection."""
        if self.level.get('lily') and self.lily_climb > 0:
            return climb_pose(1-self.lily_climb/.8), 0
        if self.level.get('shore') and self.lily_diving and self.jumping and self.frog_x-self.jump_start < 65:
            return climb_pose(1-max(0,self.frog_x-self.jump_start)/65), 0
        if self.level.get('underwater'):
            if self.mode == 'level_complete':
                return swim_pose(pygame.time.get_ticks()//110), 0
            if self.trap:
                return 'water_idle', 0
            if self.recovering:
                return swim_pose(pygame.time.get_ticks()//110), 0
            if not self.jumping:
                return 'water_idle', 0

        if self.recovering:
            if self.recovery_type == 'tiny':
                return 'rest', 0
            direction = -1 if self.recovery_side == 'forward' else 1
            return 'tumble', direction*720*self.recovery_elapsed/self.recovery_duration
        if not self.jumping:
            if self.landing_animation > 0:
                return jump_pose('land', (0.32-self.landing_animation)/0.32), 0
            return 'rest', 0
        if self.crouch_remaining > 0:
            elapsed = 0.47-self.crouch_remaining
            return (jump_pose('crouch', elapsed/0.33) if elapsed < 0.33
                    else jump_pose('push', (elapsed-0.33)/0.14)), 0
        a, h, _ = self.parabola
        vx = self.jump_vx
        vy = 2*a*(self.world_x(self.frog_x)-self.jump_x_offset-h)*vx
        angle = math.degrees(math.atan2(vy, vx))
        if self.level.get('underwater'):
            return swim_pose(pygame.time.get_ticks()//110), angle
        return jump_pose('air'), angle

    def frog_collision(self):
        pose, angle = self.frog_visual()
        sprite, mask = frog_render(pose, angle)
        if pose == 'rest' or pose.startswith('climb_') or (pose.startswith('frame_') and pose != jump_pose('air')):
            rect = sprite.get_rect(midbottom=(round(self.frog_x), round(self.frog_y)))
        else:
            rect = sprite.get_rect(center=(round(self.frog_x), round(self.frog_y-15)))
        return rect, mask

    def frog_rect(self):
        return self.frog_collision()[0]

    def start_recovery(self, obstacle, vehicle=False, contact_x=None):
        self.audio.effect("crash")
        self.bump(obstacle)
        self.jumping = False
        previous_platform = self.launch_platform
        self.launch_platform = None
        self.recovering = True
        self.recovery_elapsed = 0
        self.recovery_start = (self.frog_x, self.frog_y)
        self.recovery_side = 'back'
        above_ground = max(0, self.level.get('ground_y', GROUND_Y)-self.frog_y)
        if vehicle:
            self.recovery_type = 'car'
            self.recovery_duration = 1.2
            target_x = self.jump_start
        else:
            # Collision side is determined by the frog's APPROACH and first contact,
            # not by whether its center crossed the obstacle midpoint.
            far = contact_x is not None and contact_x >= obstacle.rect.right - 14
            # A far-side collision is possible when the frog is descending past
            # the obstacle's right edge. Only allow forward recovery to safe ground.
            target_x = obstacle.rect.right + 35
            forward_safe = (far and target_x < EXIT_X and
                all(not other.rect.collidepoint(round(target_x), self.level.get('ground_y', GROUND_Y)-4)
                    for other in self.obstacles if other is not obstacle))
            if forward_safe:
                self.recovery_side = 'forward'
            else:
                target_x = max(self.jump_start, obstacle.rect.left - 35)
            if above_ground < 8:
                self.recovery_type = 'tiny'
                self.recovery_duration = .18
            elif above_ground < 65:
                self.recovery_type = 'low'
                self.recovery_duration = .45
            elif above_ground < 145:
                self.recovery_type = 'medium'
                self.recovery_duration = .70
            else:
                self.recovery_type = 'high'
                self.recovery_duration = .95
        self.recovery_target = (target_x, float(self.level.get('ground_y', GROUND_Y)))
        if self.level.get('outdoor'):
            self.recovery_target = self.outdoor_safe_launch
            self.recovery_side = 'back'
            self.landed_on = self.outdoor_safe_platform
        if self.level.get('window_goal'):
            self.recovery_target = self.kitchen_safe_launch
            self.recovery_side = 'back'
            self.landed_on = self.kitchen_safe_platform
        self.last_curve = self.parabola
        self.curve_until = pygame.time.get_ticks()+2400

    def landing_surface(self, ob, x):
        left, right, top = ob.spec.get('landing', (ob.rect.left, ob.rect.right, ob.rect.top))
        profile = ob.spec.get('landing_profile')
        if profile:
            # Height of the surface directly under x, interpolated along the outline.
            for (x0, y0), (x1, y1) in zip(profile, profile[1:]):
                if x0 <= x <= x1:
                    return left, right, y0 + (y1-y0)*(x-x0)/max(1e-6, x1-x0)
            return left, right, profile[0][1] if x < profile[0][0] else profile[-1][1]
        # Only the log needs a curved landing surface; preserve other platforms.
        if ob.spec.get('name') == 'fallen_log':
            r = ob.rect
            mask = images.mask(ob.frame_image(), (ob.w, ob.h))
            col = round(x) - r.left
            if mask is not None and 0 <= col < ob.w:
                for row in range(ob.h):
                    if mask.get_at((col, row)):
                        return left, right, r.top + row
                return left, right, float('inf')
        return left, right, top

    def can_land_on(self, ob, prev_feet, new_feet, old_x, new_x):
        if not ob.spec.get('landable') or ob.spec.get('vehicle'):
            return False
        if new_feet <= prev_feet:  # rising, never land
            return False
        left, right, top = self.landing_surface(ob, new_x)
        if prev_feet > top+2 or new_feet < top-2:
            return False
        # Feet cross top surface while horizontally over the safe portion.
        t = max(0., min(1., (top-prev_feet)/max(1e-6, new_feet-prev_feet)))
        x_at_top = old_x + (new_x-old_x)*t
        margin = ob.spec.get('landing_margin', 12)
        return left+margin <= x_at_top <= right-margin

    def recover_from_tire(self, gate, contact_x):
        ground = float(self.level.get('ground_y', GROUND_Y))
        forward = self.tire_passed and contact_x >= gate['far']
        contact = Obstacle({}, gate['left'], 85, gate['right']-gate['left'], 480)
        self.start_recovery(contact)
        self.recovery_side = 'forward' if forward else 'back'
        self.recovery_target = (gate['right']+35 if forward else
                                min(self.jump_start, gate['left']-35), ground)
        if not forward:
            self.tire_passed = False
        self.notify('Frogo hit the tire. Try another jump.')

    def finish_landing(self, on_obstacle=None):
        gate = self.level.get('tire_gate')
        if gate and gate['left'] <= self.frog_x <= gate['right'] and self.frog_y < self.level.get('ground_y', GROUND_Y)-2:
            self.recover_from_tire(gate, self.frog_x)
            return
        self.jumping = False
        if self.level["theme"] != "water":
            self.audio.effect("landing")
        self.landing_animation = 0.32 if self.level['theme'] != 'water' else 0.0
        if self.level['theme'] != 'water':
            self.burst(self.frog_x, self.frog_y, (196, 172, 128), 10, 120, 380, .45, 3)
        self.launch_platform = None
        self.landed_on = on_obstacle
        self.remember_trajectory()
        if self.level['theme'] == 'practice':
            if self.frog_x >= 1015:
                self.restart_level(notify=False)
                self.notify('Nice jump! Frogo is back at the start.')
            else:
                self.notify('Good landing! Plot another quadratic.')
            return
        if self.level.get('outdoor'):
            if on_obstacle is not None:
                self.notify(f'On the roof! Now jump far and high: the vertex must be higher than {ROOF_MIN_VERTEX_K:g}. Try h = 16, k = 6.', 9)
            else:
                self.notify('Keep going toward the car roof.')
            return
        if self.level.get('window_goal'):
            if self.frog_x >= W-25:
                self.restart_level(notify=False)
                self.notify('Aim through the open window before leaving the screen.')
            else:
                self.notify('Plot another jump toward the open window.')
            return
        if self.level.get('goal'):
            if self.frog_x >= 1015:
                self.restart_level(notify=False)
                self.notify('Aim into the stairway entrance.')
            else:
                self.notify('Plot another jump toward the stairs.')
            return
        if self.frog_x >= EXIT_X and self.level.get('tire_gate') and not self.tire_passed:
            self.restart_level(notify=False)
            self.notify('Pass through the tire before finishing the round.')
        elif self.frog_x >= EXIT_X and on_obstacle is None:
            self.notify('Round complete!', 1)
            self.mode = 'level_complete'
            self.complete_elapsed = 0
        elif on_obstacle is not None:
            self.notify('Landed on the obstacle! Plot a new quadratic.')
        elif any(0 <= ob.rect.left-self.frog_x < 80 for ob in self.obstacles):
            self.notify('Try another jump, or press R to restart.', 4)
        else:
            self.notify('Good landing! Plot another quadratic.')

    def swim_body(self, x, y, angle=0):
        # Stable head/torso hitbox, independent of kicking legs.
        key = int(round(angle/5)*5) % 360
        if not hasattr(self, '_swim_body_masks'):
            self._swim_body_masks = {}
        if key not in self._swim_body_masks:
            body = pygame.Surface((69,58), pygame.SRCALPHA)
            pygame.draw.ellipse(body, (255,255,255,255), (24,17,42,26))
            body = pygame.transform.rotate(body, key)
            self._swim_body_masks[key] = pygame.mask.from_surface(body)
        mask = self._swim_body_masks[key]
        rect = pygame.Rect((0,0),mask.get_size())
        rect.center = (round(x),round(y-15))
        return rect,mask

    def swim_hazard(self, ob, rect, mask):
        if ob.spec['name'] != 'fish':
            return ob.collides(rect,mask)
        r = ob.rect
        if not r.colliderect(rect):
            return False
        fish = images.mask(ob.frame_image(), (ob.w,ob.h))
        if fish is None:
            return ob.collides(rect,mask)
        return fish.overlap_area(mask,(rect.x-r.x,rect.y-r.y)) >= max(1,round(mask.count()*.12))

    def swim_panel_blocked(self, x, y, moving_rect=None):
        if self.level.get('sail_goal') or (self.level.get('title') == 'Lake: Under the Boat'
                                           and getattr(self, 'swim_clears_screen', False)):
            # Sailboard round: the panel is not a physical obstacle (it used to
            # trap Frogo just below the board). Round 7: Frogo stays below the
            # panel, as in round 6, unless this swim carries him off the
            # screen; then he may pass behind it on his way out.
            return False
        panel = pygame.Rect(819, 5, 274, 88).inflate(8, 8)
        idle, _ = frog_render('water_idle', 0)
        resting = idle.get_rect(center=(round(x), round(y-15)))
        return panel.colliderect(resting) or (moving_rect is not None and panel.colliderect(moving_rect))

    def keep_swimmer_visible(self):
        if self.level.get('title') == 'Lake: Tight Passages':
            idle, _ = frog_render('water_idle', 0)
            self.frog_y = max(self.frog_y, 8 + 15 + math.ceil(idle.get_height()/2))
        if self.swim_panel_blocked(self.frog_x, self.frog_y):
            idle, _ = frog_render('water_idle', 0)
            self.frog_y = 93 + 8 + 15 + math.ceil(idle.get_height()/2)

    def swim_clear(self, x, y, margin=0):
        rect, mask = self.swim_body(x,y)
        if (self.level.get('lily') and y < self.level.get('swim_surface_y', 385 if self.level.get('shore') else 400)) or rect.top < 8 or y > self.pixel_y(-9.9999) or self.swim_panel_blocked(x,y):
            return False
        if margin:
            # Test clearance around the idle sprite, not merely its center.
            return all(not self.swim_hazard(ob,rect.move(dx,dy),mask)
                       for ob in self.obstacles for dx,dy in ((0,0),(margin,0),(-margin,0),(0,margin),(0,-margin)))
        return not any(self.swim_hazard(ob,rect,mask) for ob in self.obstacles)

    def remember_trajectory(self):
        a, h, k = self.parabola
        self.last_curve = (a, h + self.jump_x_offset, k)
        self.curve_until = pygame.time.get_ticks() + 2400
        self.parabola = None
        self.has_plotted = self.curve_valid = False
        self.launch_plan = None

    def predict_swim_exit(self):
        """True when the swim just launched leaves the screen sideways before it
        would be stopped at the top or bottom edge (obstacles not considered)."""
        step = 2 if self.jump_vx > 0 else -2
        idle, _ = frog_render('water_idle', 0)
        # The swimming sprite tilts along the path, so allow for its diagonal.
        half = math.hypot(*idle.get_size()) / 2
        x = self.frog_x
        for _ in range(2000):
            x += step
            y = self.pixel_y(self.equation_y(self.world_x(x) - self.jump_x_offset))
            if y < 0 or y > self.pixel_y(-9.9999):
                return False
            if (step > 0 and x - half >= W) or (step < 0 and x + half <= 0):
                return True
            if (step > 0 and x >= self.jump_end_x) or (step < 0 and x <= self.jump_end_x):
                return False
        return False

    def swim_stop(self):
        self.swim_clears_screen = False
        self.jumping = False
        self.keep_swimmer_visible()
        self.remember_trajectory()

    def swim_knockback(self):
        self.audio.effect("crash")
        self.bump(None, underwater=True)
        contact = (self.frog_x,self.frog_y)
        history = list(reversed(self.swim_history))
        candidates = [p for p in history if math.dist(p,contact) >= 85]
        candidates += [(contact[0]-d,contact[1]+dy) for d in range(85, W, 5)
                       for dy in (0, -15, 15, -30, 30) if contact[0]-d >= 35]
        target = next((p for p in candidates if self.swim_clear(*p,24)), None)
        if target is None:
            target = next((p for p in history if self.swim_clear(*p)),
                          (self.level['start_x'],self.level['ground_y']))
        self.swim_stop()
        self.recovering = True
        self.recovery_elapsed = 0
        self.recovery_duration = .25
        self.recovery_type = 'swim'
        self.recovery_start = contact
        self.recovery_target = target
        self.notify('Adjust your parabola and swim again.', 3)

    def trap_overlap(self, ob, rect, mask):
        # Use the occupied envelope of the mesh/leaves, not individual thin strands.
        # Fill gaps between visible pixels on each row of the actual PNG.
        r = ob.rect
        if not r.colliderect(rect):
            return 0.0
        name = ob.frame_image()
        if not hasattr(ob, '_trap_masks'):
            ob._trap_masks = {}
        if name not in ob._trap_masks:
            source = images.mask(name, (ob.w, ob.h))
            if source is None:
                return 0.0
            envelope = pygame.Mask((ob.w, ob.h))
            for y in range(ob.h):
                xs = [x for x in range(ob.w) if source.get_at((x,y))]
                if xs:
                    envelope.draw(pygame.Mask((xs[-1]-xs[0]+1,1), fill=True), (xs[0],y))
            ob._trap_masks[name] = envelope
        return ob._trap_masks[name].overlap_area(mask,(rect.x-r.x,rect.y-r.y))/max(1,mask.count())

    def submit_trap(self):
        q = self.trap
        synonyms = ('larger', 'greater', 'bigger', 'higher value') if q['answer'] == 'higher' else ()
        if not answers_match(self.trap_answer, q['answer'], synonyms):
            self.audio.effect('incorrect')
            self.trap_hint = 'Try again. '+q['hint']
            self.trap_answer = ''
            return
        self.audio.effect("correct")
        x,y = self.frog_x,self.frog_y
        # Prefer a clear horizontal position before the obstacle, with room to launch.
        candidates = [(x-d,y) for d in range(120, W, 5) if x-d>=35]
        candidates += [(x-d,y) for d in range(115, 44, -5) if x-d>=35]
        candidates += [(x+d,y) for d in range(45,W,5) if x+d<W-65]
        target = next((p for p in candidates if self.swim_clear(*p,24)), None)
        if target is None:
            target = next((p for p in reversed(self.swim_history) if self.swim_clear(*p,24)), (self.level['start_x'],self.level['ground_y']))
        self.trap = None
        self.recovering = True
        self.recovery_type = 'swim'
        self.recovery_elapsed = 0
        self.recovery_duration = max(.65, math.dist((x,y),target)/160)
        self.recovery_start = (x,y)
        self.recovery_target = target
        self.notify('Correct! Swim free, then plot a new parabola.',3)

    def update_swim(self, dt):
        if self.trap:
            return
        for ob in self.obstacles:
            ob.update(dt)
        if self.recovering:
            self.recovery_elapsed += dt
            t = min(1.,self.recovery_elapsed/self.recovery_duration)
            self.frog_x,self.frog_y = (a+(b-a)*t for a,b in zip(self.recovery_start,self.recovery_target))
            if t >= 1:
                self.recovering = False
                self.keep_swimmer_visible()
                if not self.swim_clear(self.frog_x,self.frog_y):
                    self.frog_x,self.frog_y = next(((x,y) for x,y in reversed(self.swim_history) if self.swim_clear(x,y,24)), (self.level['start_x'],self.level['ground_y']))
            return
        if not self.jumping:
            self.keep_swimmer_visible()
            return
        self.jump_elapsed += dt
        proposed = self.jump_start+SCALE*self.jump_vx*self.jump_elapsed
        free_exit = self.level.get('title') in ('Lake: Under the Boat', 'Lake: Tight Passages')
        end = max(self.jump_end_x, proposed) if self.jump_vx < 0 else min(self.jump_end_x if free_exit else EXIT_X, self.jump_end_x, proposed)
        traps = [ob for ob in self.obstacles if ob.spec['name'] in ('plant', 'net')]
        hazards = [ob for ob in self.obstacles if ob.spec['name'] not in ('plant', 'net')]
        old = self.frog_x
        count = max(1,math.ceil(abs(end-old)/2))
        for i in range(1,count+1):
            x = old+(end-old)*i/count
            y = self.pixel_y(self.equation_y(self.world_x(x)-self.jump_x_offset))
            self.frog_x,self.frog_y = x,y
            if getattr(self, 'sail_finishing', False):
                # Goal reached: keep swimming up the curve to the top of the
                # screen (under the sailboard) before the cutscene starts.
                if y <= 0 or x >= W + 40:
                    self.sail_finishing = False
                    self.swim_stop()
                    self.advance()
                    return
                continue
            rect,mask = self.frog_collision()
            if any(self.trap_overlap(ob,rect,mask) >= .75 for ob in traps):
                self.swim_stop()
                self.trap = dict(random.choice(UNDERWATER_QUESTIONS))
                self.mistakes += 1
                self.trap_answer = self.trap_hint = ''
                self.message_until = 0
                return
            _, angle = self.frog_visual()
            body_rect, body_mask = self.swim_body(x,y,angle)
            surface_y = self.level.get('swim_surface_y', 385 if self.level.get('shore') else 400)
            pad_left,pad_right = self.level.get('first_pad', (716,888) if self.level.get('shore') else (440,650))
            rising = 2*self.parabola[0]*(self.world_x(x)-self.parabola[1]) > 0
            if self.level.get('lily') and any(ob.collides(rect,mask) if ob.spec['name'] == 'hull' else self.swim_hazard(ob,body_rect,body_mask) for ob in hazards):
                self.swim_knockback()
                return
            if self.level.get('lily') and y <= surface_y and (not self.level.get('shore') or rising):
                self.swim_stop()
                if pad_left-12 <= x <= pad_right+12:
                    self.audio.effect('bubble', .35)
                    self.lily_climb = .8
                    self.lily_climb_start = (x, y)
                    self.lily_climb_target_x = max(pad_left+46,min(pad_right-30,x+12))
                    self.lily_diving = False
                else:
                    self.frog_y = surface_y
                    self.notify('Swim toward the middle lily pad.',3)
                return
            if self.level.get('sail_goal') and 705 <= x <= 805 and y <= 100 and 2*self.parabola[0]*(self.world_x(x)-self.parabola[1]) > 0:
                self.sail_finishing = True
                continue
            if self.level.get('sail_goal') and x > 835:
                # Swimming only moves right, so the goal is now unreachable:
                # send Frogo back automatically instead of leaving him stuck.
                self.swim_stop()
                self.restart_level(notify=False)
                self.notify('Frogo passed the front of the sailboard. Back to the start: aim steeper!',5)
                return
            if self.swim_panel_blocked(x,y,rect):
                self.frog_x,self.frog_y = self.swim_history[-1]
                self.swim_stop()
                self.notify('Plot another parabola from here.',3)
                return
            # Round 8 must keep both the swimming and resting sprite below the top edge.
            if self.level.get('title') == 'Lake: Tight Passages':
                idle, _ = frog_render('water_idle', 0)
                above_screen = min(rect.top, idle.get_rect(center=(round(x), round(y-15))).top) < 8
            else:
                above_screen = y < 0 if free_exit else rect.top < 8
            if above_screen or y > self.pixel_y(-9.9999):
                self.frog_x,self.frog_y = self.swim_history[-1]
                self.swim_stop()
                self.notify('Aim upward at the front of the sailboard (arrow). Press R if you passed it.' if self.level.get('sail_goal') else 'Plot another parabola to keep swimming.',3)
                return
            if any(ob.collides(rect,mask) if ob.spec['name'] in ('hull','sailboard') else self.swim_hazard(ob,body_rect,body_mask) for ob in hazards):
                self.swim_knockback()
                return
            self.swim_history.append((x,y))
            if x >= EXIT_X and self.level.get('lily'):
                # Swimming only moves right, so the pad can no longer be reached.
                self.swim_stop()
                self.restart_level(notify=False)
                self.notify('Frogo swam past the lily pad. Back to the start: surface sooner!',5)
                return
            if free_exit and ((self.jump_vx < 0 and rect.right <= 0) or (self.jump_vx > 0 and rect.left >= W)):
                self.swim_stop()
                self.advance()
                return
            if not free_exit and x >= EXIT_X and not self.level.get('sail_goal'):
                self.swim_stop()
                self.mode = 'level_complete'
                self.complete_elapsed = 0
                self.notify('Round complete!',1)
                return
        if getattr(self, 'sail_finishing', False) and (end >= EXIT_X or end >= self.jump_end_x-0.01):
            self.sail_finishing = False
            self.swim_stop()
            self.advance()
            return
        if self.level.get('sail_goal') and end >= EXIT_X:
            self.swim_stop()
            self.restart_level(notify=False)
            self.notify('Frogo passed the sailboard. Back to the start: aim upward at the arrow!',5)
            return
        if (end <= self.jump_end_x+0.01 if self.jump_vx < 0 else end >= self.jump_end_x-0.01):
            if not self.swim_clear(self.frog_x,self.frog_y):
                self.swim_knockback()
                return
            self.swim_stop()
            self.notify('Plot another parabola to keep swimming.',3)

    def update_lily_jump(self, dt):
        for ob in self.obstacles:
            ob.update(dt)
        if self.recovering:
            self.recovery_elapsed += dt
            t = min(1., self.recovery_elapsed/self.recovery_duration)
            smooth = t*t*(3-2*t)
            self.frog_x,self.frog_y = (a+(b-a)*smooth for a,b in zip(self.recovery_start,self.recovery_target))
            if self.recovery_type == 'tumble':
                self.frog_y -= 18*math.sin(math.pi*t)
            if t >= 1:
                self.recovering = False
            return
        if not self.jumping:
            return
        self.crouch_remaining = max(0.,self.crouch_remaining-dt)
        if self.crouch_remaining > 0:
            return
        self.jump_elapsed += dt
        x = min(self.jump_end_x, self.jump_start+SCALE*self.jump_vx*self.jump_elapsed)
        y = self.pixel_y(self.equation_y(self.world_x(x)))
        old_x,old_y = self.frog_x,self.frog_y
        self.frog_x,self.frog_y = x,y
        if self.level.get('shore'):
            count = max(1, math.ceil(abs(x-old_x)/2))
            for i in range(1,count+1):
                self.frog_x = old_x+(x-old_x)*i/count
                self.frog_y = self.pixel_y(self.equation_y(self.world_x(self.frog_x)))
                rect,mask = self.frog_collision()
                if any(ob.collides(rect,mask) for ob in self.obstacles):
                    self.jumping = False
                    self.remember_trajectory()
                    self.recovering = True
                    self.recovery_type = 'tumble'
                    self.bump(None)
                    self.recovery_side = 'back'
                    self.recovery_elapsed = 0.
                    self.recovery_duration = .65
                    self.recovery_start = (self.frog_x,self.frog_y)
                    self.recovery_target = (self.level['start_x'] if self.lily_pad == 1 else self.lily_climb_target_x,330)
                    self.notify('Try a dive beneath the sailboat.' if self.lily_pad == 1 else 'Clear the cattails with a higher jump.',3)
                    return
            if self.lily_pad == 1:
                if x >= self.jump_end_x-.01 or x >= W:
                    self.jumping = False
                    self.remember_trajectory()
                    self.frog_x,self.frog_y = self.level['start_x'],330
                return
            if x >= W and y < 330:
                self.jumping = False
                self.remember_trajectory()
                self.mode = 'level_complete'
                self.complete_elapsed = 0
                self.notify('Round complete!',1.2)
            elif y >= 330 and y > old_y or x >= self.jump_end_x-.01:
                self.jumping = False
                self.remember_trajectory()
                self.frog_x,self.frog_y = self.lily_climb_target_x,330
                self.notify('Jump farther to leave the screen airborne.',3)
            return
        rest_y = self.level.get('lily_rest_y', 332)
        pad_left, pad_right = self.level.get('final_pad', (908,1092))
        if y >= rest_y and y > old_y:
            cross = old_x+(x-old_x)*max(0.,min(1.,(rest_y-old_y)/(y-old_y)))
            self.jumping = False
            self.remember_trajectory()
            if pad_left-12 <= cross <= pad_right+12:
                self.frog_x,self.frog_y = max(pad_left+46,min(pad_right-30,cross+12)),rest_y
                self.lily_pad = 3
                self.mode = 'level_complete'
                self.complete_elapsed = 0
                self.notify('Round complete!',1.2)
            else:
                self.frog_x,self.frog_y = self.lily_climb_target_x,rest_y
                self.notify('Aim for the next lily pad.',3)
        elif x >= self.jump_end_x-.01:
            self.jumping = False
            self.remember_trajectory()
            self.frog_x,self.frog_y = self.lily_climb_target_x,rest_y
            self.notify('Aim for the next lily pad.',3)

    def update_level(self, dt):
        if self.level.get('lily'):
            if self.lily_climb > 0:
                self.lily_climb = max(0., self.lily_climb-dt)
                t = 1-self.lily_climb/.8
                x,y = self.lily_climb_start
                target_x,target_y = (790,330) if self.level.get('shore') else (550,self.level.get('lily_rest_y',332))
                target_x = self.lily_climb_target_x
                self.frog_x = x+(target_x-x)*t
                self.frog_y = y+(target_y-y)*t
                if self.lily_climb == 0:
                    self.level['underwater'] = False
                    self.level['mode'] = 'negative'
                    self.lily_pad = 2
                    self.notify('',0)
                return
            if self.lily_pad == 2 or (self.level.get('shore') and self.lily_pad == 1 and not self.level.get('underwater')):
                self.update_lily_jump(dt)
                return
        if self.level.get('underwater'):
            self.update_swim(dt)
            return
        self.landing_animation = max(0.0, self.landing_animation-dt)
        for ob in self.obstacles:
            ob.update(dt)
        if self.recovering:
            self.recovery_elapsed += dt
            t = min(1., self.recovery_elapsed/self.recovery_duration)
            smooth = t*t*(3-2*t)
            self.frog_x = self.recovery_start[0]*(1-smooth)+self.recovery_target[0]*smooth
            lift = 0 if self.recovery_type == 'tiny' else (50 if self.recovery_type == 'car' else 18)
            self.frog_y = (self.recovery_start[1]*(1-smooth)+
                           self.recovery_target[1]*smooth-lift*math.sin(math.pi*t))
            if t >= 1:
                self.recovering = False
                self.parabola = None
                self.curve_valid = False
                if pygame.time.get_ticks() >= self.message_until:
                    self.notify('Adjust your equation or press R to restart.')
            return
        if not self.jumping:
            # Moving traffic can strike a stationary frog.
            if not self.recovering:
                fr, fm = self.frog_collision()
                for ob in self.obstacles:
                    if ob.spec.get('vehicle') and ob.collides(fr, fm):
                        self.start_recovery(ob, vehicle=True)
                        break
            return
        if self.crouch_remaining > 0:
            self.crouch_remaining = max(0.0, self.crouch_remaining-dt)
            return
        self.jump_elapsed += dt
        # Constant horizontal velocity; vertical velocity varies linearly
        # with time because y(x) is quadratic. No easing on the jump itself.
        t = min(1., self.jump_elapsed/self.jump_duration)
        new_x = min(self.jump_end_x,
                    self.jump_start + SCALE*self.jump_vx*self.jump_elapsed)
        # Substep in screen space, so fast jumps cannot tunnel through obstacles.
        segments = max(1, int(math.ceil(abs(new_x-self.frog_x)/3)))
        old_x = self.frog_x
        for step in range(1,segments+1):
            px0, py0 = self.frog_x, self.frog_y
            px1 = old_x+(new_x-old_x)*step/segments
            py1 = self.pixel_y(self.equation_y(self.world_x(px1)-self.jump_x_offset))
            self.frog_x, self.frog_y = px1, py1
            fr, fm = self.frog_collision()
            if self.level.get('window_goal') or (self.level.get('outdoor') and self.outdoor_roof_launch):
                if not hasattr(self, '_kitchen_body_mask'):
                    body = pygame.Surface((30, 24), pygame.SRCALPHA)
                    pygame.draw.ellipse(body, (255,255,255,255), body.get_rect())
                    self._kitchen_body_mask = pygame.mask.from_surface(body)
                fr = pygame.Rect(0, 0, 30, 24)
                fr.midbottom = (round(px1), round(py1)-2)
                fm = self._kitchen_body_mask
            if self.level.get('airborne_exit'):
                if any(ob.collides(fr,fm) for ob in self.obstacles) or (py1 >= self.level['ground_y'] and py1 > py0):
                    self.recovery_start = (px1,py1)
                    self.recovery_target = (float(self.level['start_x']),float(self.level['ground_y']))
                    self.recovery_elapsed = 0
                    self.recovery_duration = .55
                    self.recovery_type = 'back'
                    self.recovery_side = 'back'
                    self.recovering = True
                    self.jumping = False
                    self.bump(None)
                    self.notify('Try again. Clear both arches and stay airborne!',4)
                    return
                if fr.left >= W:
                    self.advance()
                    return
                if px1 >= self.jump_end_x-.01:
                    self.jumping = False
                    self.frog_x,self.frog_y = self.level['start_x'],self.level['ground_y']
                    self.notify('Jump farther to clear both arches.',4)
                    return
                continue
            gate = self.level.get('tire_gate')
            if gate:
                crossing = tire_crossing(gate, px0, py0, px1, py1)
                if crossing is True:
                    self.tire_passed = True
                # A valid portal crossing is not a collision. Continue the
                # original parabola, including descent behind the foreground rim.
                # Only a failed crossing or an actual premature landing needs recovery.
                if crossing is False and not self.tire_passed:
                    self.recover_from_tire(gate, px1)
                    return
                # If the jump ends beneath the projected rim, allow normal
                # ground contact; resolve only endpoints that would leave Frogo
                # standing in the tire (handled by finish_landing).
            goal = self.level.get('goal')
            if goal and py1 > py0 and goal[0] <= px1 <= goal[2] and goal[1] <= py1 <= goal[3] + 3:
                if not any(ob.collides(fr, fm) for ob in self.obstacles):
                    self.stair_start = (px1, py1)
                    self.stair_pose = self.frog_visual()
                    self.stair_elapsed = 0.0
                    self.mode = 'stairs_descent'
                    self.message_until = 0
                    return
            window = self.level.get('window_goal')
            if window and window[0] <= px1 <= window[2] and window[1] <= py1 <= window[3]:
                if not any(ob.collides(fr, fm) for ob in self.obstacles):
                    self.window_start = (px1, py1)
                    self.window_pose = self.frog_visual()
                    self.window_elapsed = 0.0
                    self.mode = 'window_escape'
                    self.jumping = False
                    self.message_until = 0
                    return
            if (self.level.get('outdoor') and getattr(self, 'outdoor_roof_launch', False)
                    and px1 >= W+20 and not any(ob.collides(fr,fm) for ob in self.obstacles)):
                self.jumping = False
                self.advance()
                return
            # Surface landing has priority over side/body collision.
            for ob in self.obstacles:
                if self.can_land_on(ob, py0, py1, px0, px1):
                    self.frog_y = float(self.landing_surface(ob, self.frog_x)[2])
                    self.finish_landing(on_obstacle=ob)
                    return
            # Embedded shoes must be cleared even on the final landing substep.
            if self.level.get('goal'):
                for ob in self.obstacles:
                    if ob.collides(fr, fm):
                        self.start_recovery(ob)
                        self.recovery_target = (self.jump_start, float(self.level.get('ground_y', GROUND_Y)))
                        self.recovery_side = 'back'
                        return
            if self.level.get('outdoor') and py1 >= self.level['ground_y']:
                for ob in self.obstacles:
                    if ob is not self.launch_platform and ob.collides(fr, fm):
                        self.start_recovery(ob)
                        return
            # Ground/surface interception (especially when jumping from a log).
            if self.level['mode'] != 'positive' and py0 < self.level.get('ground_y', GROUND_Y)-0.5 and py1 >= self.level.get('ground_y', GROUND_Y):
                frac = (self.level.get('ground_y', GROUND_Y)-py0)/max(1e-6,py1-py0)
                self.frog_x = px0+(px1-px0)*max(0,min(1,frac))
                self.frog_y = float(self.level.get('ground_y', GROUND_Y))
                self.finish_landing()
                return
            if self.level['mode'] == 'positive' and py0 > self.level.get('ground_y', GROUND_Y)+0.5 and py1 <= self.level.get('ground_y', GROUND_Y):
                frac = (py0-self.level.get('ground_y', GROUND_Y))/max(1e-6,py0-py1)
                self.frog_x = px0+(px1-px0)*max(0,min(1,frac))
                self.frog_y = float(self.level.get('ground_y', GROUND_Y))
                self.finish_landing()
                return
            # Ignore residual sprite overlap with the launch platform only
            # during ascent. Landing and all other obstacles remain active.
            if self.launch_platform is not None and (
                    py1 > py0 or (not fr.colliderect(self.launch_platform.rect) and (not self.level.get('window_goal') or py1 <= self.landing_surface(self.launch_platform, px1)[2]-26 or fr.left >= self.launch_platform.rect.right))):
                self.launch_platform = None
            # Alpha masks follow the visible frog pixels.
            for ob in self.obstacles:
                # A landable platform is approached from above by the feet.
                # Do not treat its top as a side impact while the sprite's
                # lower limbs reach it slightly before the feet anchor.
                descending = py1 > py0
                left, right, top = self.landing_surface(ob, self.frog_x)
                margin = ob.spec.get('landing_margin', 12)
                top_approach = (ob.spec.get('landable') and descending and
                    py1 <= top + 2 and
                    left + margin <= self.frog_x <= right - margin)
                if (top_approach or ob is self.launch_platform or
                        (getattr(self, 'outdoor_roof_launch', False) and self.level.get('outdoor')
                         and ob.spec['name'] == 'blue_car' and py1 <= self.landing_surface(ob, self.frog_x)[2])):
                    continue
                if ob.collides(fr, fm):
                    # On the descending far edge, contact can be the obstacle's
                    # right side; a safe forward stumble is then permitted.
                    contact_x = fr.left if fr.left >= ob.rect.right-14 else fr.right
                    self.start_recovery(ob, vehicle=ob.spec.get('vehicle',False),
                                        contact_x=contact_x)
                    if self.level.get('goal'):
                        self.recovery_target = (self.jump_start, float(self.level.get('ground_y', GROUND_Y)))
                        self.recovery_side = 'back'
                    return
        if t >= 1 and self.level.get('airborne_exit'):
            self.frog_x, self.frog_y = float(self.level['start_x']), float(self.level['ground_y'])
            self.jumping = False
            self.notify('Try a longer jump.', 3)
            return
        if t >= 1:
            # Same-height root reached; do not snap to ground after an elevated
            # launch unless the frog actually intersects a surface.
            self.frog_y = self.pixel_y(self.equation_y(self.world_x(self.frog_x)-self.jump_x_offset))
            self.finish_landing()

    def edit_equation(self):
        # After the first Plot, every valid edit updates the preview. Jump
        # eligibility is checked only on launch. Before first Plot, leave the graph blank.
        if self.has_plotted:
            self.plot(silent=True)
            self.message_until = 0
        else:
            self.curve_valid = False

    def adjust_input(self, index, direction):
        if self.mode != 'level' or self.jumping or self.recovering:
            return
        for i, box in enumerate(self.inputs):
            box.active = i == index
        self.inputs[index].step(direction)
        self.edit_equation()

    def begin_adjustment(self, index, direction, source):
        self.adjust_input(index, direction)
        self.held_adjustment = (index, direction, source)
        self.held_elapsed = 0.0
        self.held_repeats = 0

    def update_adjustment(self, dt):
        if not self.held_adjustment or self.mode != 'level':
            return
        index, direction, source = self.held_adjustment
        if source == 'mouse' and not pygame.mouse.get_pressed()[0]:
            self.held_adjustment = None
            return
        if source == 'keyboard':
            keys = pygame.key.get_pressed()
            if not keys[pygame.K_UP if direction > 0 else pygame.K_DOWN]:
                self.held_adjustment = None
                return
        self.held_elapsed += dt
        repeats = max(0, int((self.held_elapsed - HOLD_DELAY) / HOLD_INTERVAL) + 1)
        repeats = min(repeats, 12 + self.held_repeats, HOLD_MAX_REPEATS)  # cap catch-up and total run
        while self.held_repeats < repeats:
            self.adjust_input(index, direction)
            self.held_repeats += 1

    def update(self, dt):
        if self.convertible is not None:
            self.convertible.pause(self.menu or self.mode == 'instructions_overlay')
        if self.level_fade > 0:
            if not self.menu:
                self.level_fade = max(0.0, self.level_fade-dt)
            return
        if self.menu:
            return
        self.update_effects(dt)
        self.update_adjustment(dt)
        if self.mode == 'scene':
            self.scene_elapsed += dt
            scene_id = GAME_SEQUENCE[self.sequence_index]['id']
            config = SCENES[scene_id]
            if self.convertible is not None:
                self.convertible.update(self.scene_elapsed, dt)
                if self.scene_elapsed >= self.convertible.duration + CAR_FADE_OUT:
                    self.advance()
                return
            if scene_id == 'lake_arrival':
                if self.lake_arrival.update(dt):
                    self.advance()
                return
            duration = config['duration'] if 'duration' in config else sum(b['seconds'] for b in config['beats'])
            if self.scene_elapsed >= duration:
                self.advance()
        elif self.mode == 'level':
            self.update_level(dt)
            if self.mode == 'level':
                self.check_fly()
        elif self.mode == 'stairs_descent':
            self.stair_elapsed += dt
            if self.stair_elapsed >= 0.95:
                self.advance()
        elif self.mode == 'window_escape':
            self.window_elapsed += dt
            if self.window_elapsed >= 0.85:
                self.advance()
        elif self.mode == 'level_complete':
            self.landing_animation = max(0.0, self.landing_animation-dt)
            self.complete_elapsed += dt
            if self.level.get('lily'):
                if self.complete_elapsed >= 1.2:
                    self.advance()
                return
            if self.level.get('title') == 'Park: First Steps' and self.complete_elapsed >= 2.0:
                self.advance()
                return
            if self.frog_rect().left < W:
                self.frog_x += 220 * dt
            else:
                self.advance()
        elif self.mode == 'round_summary':
            self.summary_elapsed += dt
            if self.summary_elapsed >= self.summary_length:
                self.finish_summary()
        elif self.mode == 'box':
            self.box.update(dt)
        elif self.mode == 'pike':
            if self.pike.update(dt):
                self.advance()

    def _make_grid(self):
        # Cached, full-screen grid with two-tone lines for varied backgrounds.
        layer = pygame.Surface((W, H), pygame.SRCALPHA)
        def line(start, end, axis=False):
            if self.level['theme'] == 'practice':
                pygame.draw.line(layer, (35, 45, 55) if axis else (215, 220, 225), start, end, 2 if axis else 1)
                return
            pygame.draw.line(layer, (12, 24, 34, 180 if axis else 120), start, end, 5 if axis else 3)
            pygame.draw.line(layer, (255, 255, 255, 245 if axis else 175), start, end, 2 if axis else 1)

        def label(value, x, y):
            if self.level['theme'] == 'practice':
                txt(layer, value, x, y, FONT, INK)
                return
            for dx, dy in ((-1,-1),(-1,1),(1,-1),(1,1),(-2,0),(2,0),(0,-2),(0,2)):
                txt(layer, value, x+dx, y+dy, FONT, (12, 24, 34))
            txt(layer, value, x, y, FONT, (255, 255, 255))

        for x in range(ORIGIN_X % SCALE, W, SCALE):
            line((x, 0), (x, H-1))
        for y in range(ORIGIN_Y % SCALE, H, SCALE):
            line((0, y), (W-1, y))
        line((0, ORIGIN_Y), (W-1, ORIGIN_Y), True)
        line((ORIGIN_X, 0), (ORIGIN_X, H-1), True)
        # One-unit grid squares; numbered ticks every five units.
        for n in range(-int(ORIGIN_X / SCALE), int((W-1-ORIGIN_X) / SCALE)+1):
            if n % 5 == 0:
                px = ORIGIN_X + n*SCALE
                line((px, ORIGIN_Y-5), (px, ORIGIN_Y+5), True)
                if n:
                    label(str(n), px+3, ORIGIN_Y+8)
        for n in range(-10, 11, 5):
            py = max(0, min(H-1, ORIGIN_Y-n*SCALE))
            line((ORIGIN_X-5, py), (ORIGIN_X+5, py), True)
            if n:
                label(str(n), ORIGIN_X+10, max(2, min(H-24, py-12)))
        label('0', ORIGIN_X+8, ORIGIN_Y+8)
        label('x', W-22, ORIGIN_Y-27)
        label('y', ORIGIN_X-24, 4)
        return layer

    def draw_grid(self, surface):
        if self.grid_layer is None:
            self.grid_layer = self._make_grid()
        surface.blit(self.grid_layer, (0, 0))

    def draw_curve(self, surface):
        if self.failed_curve is not None and not self.jumping:
            # Faint dashed copy of the jump that just failed, for comparison.
            ghost = pygame.Surface((W, H), pygame.SRCALPHA)
            self.draw_parabola(ghost, self.failed_curve, (255, 255, 255, 150), 3, dashed=True)
            surface.blit(ghost, (0, 0))
        curve = self.parabola if self.has_plotted or self.jumping or self.recovering else None
        if curve is None and self.last_curve and pygame.time.get_ticks() < self.curve_until:
            curve = self.last_curve
        if curve is not None:
            self.draw_parabola(surface, curve, (231, 78, 133), 4)

    def draw_parabola(self, surface, curve, color, width, dashed=False):
        a, h, k = curve
        points = []
        for px in range(0, W + 1):
            if dashed and (px // 12) % 2:
                if len(points) > 1:
                    pygame.draw.lines(surface, color, False, points, width)
                points.clear()
                continue
            dx = self.world_x(px) - h
            y = self.pixel_y(a * dx * dx + k)
            if 0 <= y < H:
                points.append((px, round(y)))
            else:
                if len(points) > 1:
                    pygame.draw.lines(surface, color, False, points, width)
                points.clear()
        if len(points) > 1:
            pygame.draw.lines(surface, color, False, points, width)

    def draw_level(self, surface):
        theme = self.level['theme']
        if theme == 'practice':
            surface.fill((255, 255, 255))
        else:
            prefix = self.level.get('bg_prefix')
            filename = cycle_frame(prefix, 400) if prefix else self.level['background']
            background(surface, filename, theme)
        if self.level.get('sail_goal'):
            # Only the pale underside is visible from underwater; the editor overlays it.
            underside = pygame.Surface((W-735, 56), pygame.SRCALPHA)
            pygame.draw.polygon(underside, (245,250,250,165),
                [(0,0),(W-735,0),(W-735,48),(70,48),(35,44),(12,31)])
            surface.blit(underside,(735,0))
            if not self.jumping:
                pygame.draw.line(surface,(255,220,60),(765,145),(765,65),4)
                pygame.draw.polygon(surface,(255,220,60),[(765,58),(754,78),(776,78)])
        if self.grid_on:
            self.draw_grid(surface)
        for decoration in self.decorations:
            if images.load(decoration.frame_image(), (decoration.w, decoration.h)) is not None:
                decoration.draw(surface)
        self.draw_curve(surface)
        for ob in self.obstacles:
            ob.draw(surface)
        if self.level_id in BONUS_FLIES and not self.fly_caught and self.mode == 'level':
            fx, fy = self.fly_pixels()
            draw_fly(surface, fx, fy, pygame.time.get_ticks()/1000, bool(self.level.get('underwater') or self.level.get('lily')))
            wx, wy = BONUS_FLIES[self.level_id]
            scene_text(surface, f'({wx:g}, {wy:g})', round(fx), round(fy) - 30, SMALL)
        pose, angle = self.frog_visual()
        sprite, _ = frog_render(pose, angle)
        frog_rect = self.frog_collision()[0]
        if self.level.get('underwater') and not self.jumping and not self.recovering and not self.trap and not (self.level.get('lily') and self.lily_climb > 0):
            frog_rect = frog_rect.move(0,round(math.sin(pygame.time.get_ticks()/1100)))
        if self.level.get('underwater') and self.recovering and self.recovery_target[0]<self.recovery_start[0]:
            sprite = pygame.transform.flip(sprite,True,False)
        if self.mode == 'stairs_descent':
            t = min(1.0, self.stair_elapsed / 0.95)
            x0, y0 = self.stair_start
            pose, angle = self.stair_pose
            sprite, _ = frog_render(pose, angle + (-55-angle)*t)
            scale = max(0.01, 1.0-t)
            sprite = pygame.transform.smoothscale(sprite, (max(1, round(sprite.get_width()*scale)), max(1, round(sprite.get_height()*scale))))
            x = x0 + (min(1050, x0+105)-x0)*t
            y = y0 + (max(y0+12, 447)-y0)*t
            surface.blit(sprite, sprite.get_rect(center=(round(x), round(y-15*scale))))
        elif self.mode == 'window_escape':
            t = min(1.0, self.window_elapsed / 0.55)
            if t < 1.0:
                x0, y0 = self.window_start
                pose, angle = self.window_pose
                sprite, _ = frog_render(pose, angle)
                # Move into the opening at full size, then hide behind the window plane.
                x = x0 + (1045-x0)*t
                y = y0 + (115-y0)*t
                surface.blit(sprite, sprite.get_rect(center=(round(x), round(y-15))))
        else:
            gate = self.level.get('tire_gate')
            # Hide the sprite itself behind the near rim. Never paint a
            # foreground rectangle over the grid, frog or background.
            behind_rim = (gate and self.tire_passed and self.jumping
                and gate['x'] <= self.frog_x <= gate['right']
                and (self.frog_x >= 795 or self.frog_y >= 440))
            if not behind_rim:
                surface.blit(sprite, frog_rect)
        self.draw_effects(surface)
        # Compact equation editor in the upper-right corner. Keep the lower
        # screen unobstructed so the playfield fills the available height.
        playfield = surface
        if self.level.get('window_goal'):
            surface = pygame.Surface((W, H), pygame.SRCALPHA)
        rounded(surface, pygame.Rect(819, 5, 274, 88), (242, 247, 251), 8, (143, 166, 182))
        for fragment, box in zip(('y =', '(x −', ')² +'), self.inputs):
            glyph = EQUATION_FONT.render(fragment, True, INK)
            # Align operators to the visible center of the digits, not the font box.
            operator = EQUATION_FONT.render('−', True, INK).get_bounding_rect()
            left = box.rect.left - glyph.get_width() - 2
            top = box.rect.centery - operator.centery
            if fragment == '(x −':
                prefix = EQUATION_FONT.render('(x ', True, INK)
                minus = EQUATION_FONT.render('−', True, INK)
                surface.blit(prefix, (left, top))
                surface.blit(minus, (left + glyph.get_width() - minus.get_width(), top + 2))
            else:
                surface.blit(glyph, (left, top))
        for box in self.inputs:
            box.draw(surface)
        button(surface, self.plot_btn, 'Plot', font=ACTION_FONT)
        button(surface, self.jump_btn, 'Go' if self.level.get('lily') or self.level.get('sail_goal') else 'Swim' if self.level.get('underwater') else 'Jump', font=ACTION_FONT)
        button(surface, self.restart_btn, 'Restart', font=ACTION_FONT)
        if self.level.get('window_goal'):
            playfield.blit(surface, (5, 5), pygame.Rect(819, 5, 274, 88))
            surface = playfield
        round_heading = 'Free Practice' if theme == 'practice' else f'Round {self.round_number} of {self.round_total}'
        heading_x = 430 if self.level.get('window_goal') else 95
        scene_text(surface, round_heading, heading_x, 22, MED)
        if theme != 'practice':
            draw_star(surface, heading_x - 62, 56, 11, True)
            scene_text(surface, f'{self.total_stars()} stars', heading_x - 10, 56, SMALL)
        button(surface, self.menu_btn, 'MENU')
        txt(surface, 'G: grid  |  Esc: menu', 20, H-27, SMALL)
        # The plotted line updates automatically after the first Plot.
        # A small marker shows the exact launch anchor (frog feet).
        if self.grid_on and self.mode not in ('stairs_descent', 'window_escape') and not (self.level.get('tire_gate') and self.jumping):
            pygame.draw.circle(surface, (255, 245, 115), (round(self.frog_x), round(self.frog_y)), 5)
            pygame.draw.circle(surface, INK, (round(self.frog_x), round(self.frog_y)), 5, 1)
            if not self.jumping and not self.recovering and self.mode == 'level':
                # Frogo's position in graph units: students need it to plan a jump.
                label = f'({self.world_x(self.frog_x):.1f}, {self.world_y(self.frog_y):.1f})'
                lx = min(max(round(self.frog_x), 50), W-60)
                ly = round(self.frog_y) + 18 if self.frog_y < H-40 else round(self.frog_y) - 70
                scene_text(surface, label, lx, ly, SMALL)
        if self.message and pygame.time.get_ticks() < self.message_until:
            # Put transient feedback in the center of the playfield, not over
            # the equation editor or the upper-right menu button.
            feedback_font = SMALL
            max_text_width = W - 130
            if feedback_font.size(self.message)[0] > max_text_width:
                feedback_font = INPUT_FONT
            message_width = min(W - 80, feedback_font.size(self.message)[0] + 38)
            feedback_rect = pygame.Rect(0, 0, message_width, 50)
            feedback_rect.center = (W // 2, H // 2)
            rounded(surface, feedback_rect, (255, 249, 219), 9, (186, 172, 126))
            txt(surface, self.message, W // 2, H // 2, feedback_font, INK, True)

        if getattr(self, 'trap', None):
            rounded(surface, pygame.Rect(105,410,890,210), (242,247,251), 12, INK)
            txt(surface, 'Frogo is trapped! Answer to swim free.', W//2,435,MED,INK,True)
            txt(surface, self.trap['prompt'], W//2,475,SMALL,INK,True)
            rounded(surface,pygame.Rect(300,500,350,42),(255,255,255),6,INK)
            txt(surface,self.trap_answer+'|',475,521,FONT,INK,True)
            button(surface,TRAP_SUBMIT_BUTTON,'Submit')
            txt(surface,self.trap_hint,W//2,575,SMALL,INK,True)

    def draw_scene(self, surface):
        scene_id = GAME_SEQUENCE[self.sequence_index]['id']
        config = SCENES[scene_id]
        if self.convertible is not None:
            self.convertible.draw(surface, self.scene_elapsed)
            return
        if scene_id == 'lake_arrival':
            self.lake_arrival.draw(surface, self.scene_elapsed)
            return
        if scene_id == 'sailboard_ride':
            elapsed = self.scene_elapsed
            for prefix, frame, duration, caption in SAILBOARD_FRAMES:
                if elapsed < duration:
                    break
                elapsed -= duration
            background(surface, frame_name(prefix, frame), 'water')
            if caption:
                scene_text(surface, caption, W//2, 42, FONT)
            button(surface, SKIP_SCENE_BUTTON, 'Skip scene')
            return
        if scene_id == 'tornado_intro':
            if self.tornado_intro is None and self.tornado_error is None:
                try:
                    self.tornado_intro = TornadoIntro()
                except (OSError, pygame.error) as exc:
                    self.tornado_error = str(exc)
                    print('Tornado intro:', exc)
            if self.tornado_intro is not None:
                self.tornado_intro.draw(surface, self.scene_elapsed)
            else:
                background(surface, 'home_pond.png')
                txt(surface, 'Frogo was swept far from home by a tornado.', W//2, H//2, MED, INK, True)
                txt(surface, 'Intro artwork missing. Check assets/forest_pond.png and assets/tornado.png.', W//2, H//2+40, SMALL, INK, True)
            if self.scene_elapsed < SCENES['tornado_intro']['duration']:
                button(surface, SKIP_SCENE_BUTTON, 'Skip scene')
            return
        elapsed = self.scene_elapsed
        beat = config['beats'][-1]
        within = 0
        for candidate in config['beats']:
            if elapsed < candidate['seconds']:
                beat = candidate
                within = elapsed / candidate['seconds']
                break
            elapsed -= candidate['seconds']
        if beat.get('capture'):
            if self.capture_scene is None and self.capture_error is None:
                try:
                    self.capture_scene = CaptureScene((W, H))
                except (OSError, pygame.error, ValueError) as exc:
                    self.capture_error = str(exc)
                    print('Capture scene:', exc)
            if self.capture_scene is not None:
                self.capture_scene.draw(surface, elapsed)
            else:
                background(surface, 'playground_background.png')
                txt(surface, 'Capture artwork missing in assets/', W//2, H//2, SMALL, INK, True)
                txt(surface, self.capture_error[:100], W//2, H//2+35, SMALL, INK, True)
            return
        background(surface, beat['background'])
        if 'actor' in beat:
            at = interpolate(beat['actor_at'], beat.get('actor_to',beat['actor_at']), within)
            scene_actor(surface, beat['actor'], at)
        if 'frog' in beat:
            at = interpolate(beat['frog'], beat.get('frog_to',beat['frog']), within)
            frog_sprite(surface, *at, angle=within*beat.get('spin',0), scale=1.3)
        scene_text(surface, config['title'], W//2, 75, MED)
        scene_text(surface, beat['caption'], W//2, 117)
        scene_text(surface, 'SPACE or click Skip to continue', W//2, H-42, SMALL)
        button(surface, SKIP_SCENE_BUTTON, 'Skip scene')

    def draw_instructions(self, surface):
        swimming = bool(self.mode == 'instructions_overlay' and self.level and self.level.get('underwater') and self.return_mode in ('level', 'level_complete'))
        background(surface, 'park_background.png')
        veil = pygame.Surface((W,H), pygame.SRCALPHA)
        veil.fill((10,24,36,205))
        surface.blit(veil,(0,0))
        scene_text(surface, 'HOW TO PLAY', W//2, 65, BIG)
        scene_text(surface, 'Help Frogo find his way home using quadratics.', W//2, 108, FONT)
        scene_text(surface, 'y = a(x - h)² + k', W//2, 165, BIG)
        scene_text(surface, 'a: width and direction     (h, k): vertex', W//2, 207, FONT)
        for i,(heading, detail) in enumerate((
            ('1.   CHOOSE', 'Enter a, h and k. Positive a makes a downward dive.' if swimming else 'Enter a, h and k. Use negative a to jump upward.'),
            ('2.   PLOT', 'Press Enter. Adjust the pink curve until it passes near Frogo.'),
            ('3.   SWIM', 'Press S to swim along the curve. Press S again to stop.') if swimming else ('3.   JUMP', 'Press J to follow the trajectory and clear the obstacles.'),
        )):
            y = 260+i*83
            txt(surface, heading, 190, y, MED, (139,225,183))
            txt(surface, detail, 190, y+34, FONT, (255,255,255))
        scene_text(surface, 'G: toggle grid     R: restart     Tab: change input     Esc: menu', W//2, 524, SMALL)
        button(surface, self.next_btn, 'Start adventure')

    def draw_ending(self, surface):
        background(surface, 'frogo_return.jpg', 'forest')
        results = list(self.round_results.values())
        if results:
            button(surface, RESULTS_BUTTON, 'Hide stars' if getattr(self, 'show_results', False)
                   else f'My stars: {self.total_stars()}/{3*len(results)}')
        if results and getattr(self, 'show_results', False):
            rows = len(results)
            panel = pygame.Rect(0, 0, 600, 112 + rows*27)
            panel.midtop = (W//2, max(10, 300 - panel.height//2))
            veil = pygame.Surface(panel.size, pygame.SRCALPHA)
            pygame.draw.rect(veil, (248, 250, 252, 232), veil.get_rect(), border_radius=16)
            surface.blit(veil, panel)
            total, best = self.total_stars(), 3*rows
            flies = sum(r['fly'] for r in results)
            fly_rounds = sum(r['has_fly'] for r in results)
            txt(surface, 'Frogo made it home!', W//2, panel.top + 26, MED, INK, True)
            txt(surface, f'{total} of {best} stars   |   {flies} of {fly_rounds} flies caught', W//2, panel.top + 60, FONT, INK, True)
            for i, r in enumerate(results):
                y = panel.top + 96 + i*27
                txt(surface, r['title'], panel.left + 30, y - 10, SMALL, INK)
                for j in range(3):
                    draw_star(surface, panel.right - 150 + j*26, y, 10, j < r['stars'])
                txt(surface, 'fly' if r['fly'] else '', panel.right - 62, y - 10, SMALL, GREEN)
        button(surface, PLAY_AGAIN_BUTTON, 'Play again')

    def draw_menu(self, surface):
        swimming = bool(self.level and self.level.get('underwater') and self.mode in ('level', 'level_complete'))
        veil = pygame.Surface((W,H), pygame.SRCALPHA)
        veil.fill((12, 24, 32, 200))
        surface.blit(veil, (0,0))
        rounded(surface, pygame.Rect(175, 43, 750, 574), (248,250,252), 20)
        rounded(surface, pygame.Rect(190, 58, 720, 85), (28,65,63), 12)
        txt(surface, 'Paused', 215, 70, BIG, (255,255,255))
        txt(surface, 'Quick reference', 217, 113, SMALL, (205,231,224))
        if self.level and self.mode in ('level', 'level_complete'):
            coords = f'Frogo: ({self.world_x(self.frog_x):.2f}, {self.world_y(self.frog_y):.2f})'
            rendered = FONT.render(coords, True, (255,255,255))
            surface.blit(rendered, rendered.get_rect(midright=(885,100)))
        txt(surface, 'Vertex form', 215, 157, MED, INK)
        rounded(surface, pygame.Rect(210, 195, 680, 46), (224,238,234), 9)
        txt(surface, 'y = a(x - h)² + k', 550, 218, MED, (28,65,63), True)
        txt(surface, 'a controls opening and width; (h, k) is the vertex.', 215, 249, FONT, INK)
        txt(surface, 'Controls', 215, 287, MED, INK)
        controls = [('Enter', 'Plot the quadratic'), ('S / J' if swimming else 'J', 'Swim along the curve' if swimming else 'Jump along the curve'),
                    ('G', 'Toggle grid'), ('R', 'Restart round'), ('Tab', 'Change input box'), ('Esc', 'Close menu')]
        for i, (key, detail) in enumerate(controls):
            x = 215 + (i//3)*340
            y = 327 + (i%3)*34
            rounded(surface, pygame.Rect(x,y,76,29), (226,232,237), 6)
            txt(surface, key, x+38, y+14, SMALL, INK, True)
            txt(surface, detail, x+87, y+2, SMALL, INK)
        txt(surface, 'Pink: Frogo’s path. Blue: entered curve when the path shifts.', 215, 437, SMALL, INK)
        txt(surface, f'Grid: 1 unit = {SCALE} pixels. Origin (0, 0) is at center.', 215, 460, SMALL, INK)
        for rect, label, color in ((RESUME_BUTTON, 'Resume', (32,111,81)),
                                   (MENU_RESTART_BUTTON, 'Restart round', (46,75,99)),
                                   (HELP_BUTTON, 'How to play', (46,75,99))):
            rounded(surface, rect, color, 10)
            txt(surface, label, rect.centerx, rect.centery, FONT, (255,255,255), True)
        txt(surface, 'Stuck? Restart the round and try a different quadratic.', W//2, 580, SMALL, INK, True)

    def draw(self, surface):
        if self.mode in ('level','level_complete','stairs_descent','window_escape','round_summary'):
            self.draw_level(surface)
        elif self.mode == 'scene':
            self.draw_scene(surface)
        elif self.mode == 'instructions':
            self.draw_instructions(surface)
        elif self.mode == 'box':
            self.box.draw(surface)
        elif self.mode == 'pike':
            self.pike.draw(surface)
        else:
            self.draw_ending(surface)
        if self.level_fade > 0:
            shade = pygame.Surface((W,H))
            shade.fill((0,0,0))
            shade.set_alpha(round(255*self.level_fade/CAR_FADE_IN))
            surface.blit(shade,(0,0))
        if self.mode not in ('ending', 'scene', 'pike', 'box'):
            self.draw_star_toast(surface)
        self.draw_collisions(surface)
        if self.menu:
            self.draw_menu(surface)
        if getattr(self, 'stage_menu', False):
            self.draw_stage_menu(surface)

    def draw_collisions(self, surface):
        """Collision view (key C): the shapes the game uses for bumps and landings."""
        if not getattr(self, 'show_collisions', False) or self.level is None or self.mode not in ('level', 'level_complete', 'round_summary'):
            return
        red, orange, green, cyan = (255, 60, 50), (255, 160, 40), (40, 255, 90), (60, 230, 255)
        for ob in self.obstacles:
            r = ob.rect
            polygons = ob.spec.get('polygons') or ([ob.spec['polygon']] if ob.spec.get('polygon') else [])
            kind = ob.spec.get('collision', 'mask')
            if kind == 'polygon' and polygons:
                for polygon in polygons:
                    pygame.draw.lines(surface, red, True, polygon, 2)
                    for point in polygon:
                        pygame.draw.circle(surface, red, point, 3)
            elif kind == 'rect':
                pygame.draw.rect(surface, orange, r, 2)
            else:
                mask = images.mask(ob.frame_image(), (ob.w, ob.h))
                outline = mask.outline(2) if mask is not None else []
                if len(outline) > 2:
                    pygame.draw.lines(surface, red, True, [(r.x + x, r.y + y) for x, y in outline], 2)
                else:
                    pygame.draw.rect(surface, orange, r, 2)
            pygame.draw.rect(surface, (255, 255, 255), r, 1)
            if ob.spec.get('landing_profile'):
                pygame.draw.lines(surface, green, False, ob.spec['landing_profile'], 3)
            elif ob.spec.get('landing'):
                left, right, y = ob.spec['landing']
                pygame.draw.line(surface, green, (left, y), (right, y), 3)
            label = f"{ob.spec.get('name', '?')}: x={ob.x:g} bottom={ob.y + ob.h:g} w={ob.w:g} h={ob.h:g} ({kind})"
            scene_text(surface, label, max(150, min(W - 150, r.centerx)), max(12, r.top - 10), SMALL)
        gate = self.level.get('tire_gate')
        if gate:
            # The tire is not a shape: Frogo's feet must cross the line x = gate['x']
            # inside the opening (green). Crossing above or below it (red) is a hit.
            x, top, bottom = gate['x'], gate['top'] + 30, gate['bottom']
            floor = self.level.get('ground_y', GROUND_Y)
            pygame.draw.line(surface, red, (x, 0), (x, top), 4)
            pygame.draw.line(surface, red, (x, bottom), (x, floor), 4)
            pygame.draw.line(surface, green, (x, top), (x, bottom), 6)
            for y in (top, bottom):
                pygame.draw.line(surface, green, (x - 14, y), (x + 14, y), 4)
            scene_text(surface, f"tire_gate: feet must cross x={x} between y={top} and y={bottom}",
                       x, bottom + 16, SMALL)
            scene_text(surface, 'green = through the hole, red = hits the tire', x, bottom + 38, SMALL)
        for key in ('goal', 'window_goal'):
            goal = self.level.get(key)
            if not goal:
                continue
            pygame.draw.rect(surface, green, pygame.Rect(goal[0], goal[1], goal[2] - goal[0], goal[3] - goal[1]), 2)
            scene_text(surface, f'{key}: {goal}', (goal[0] + goal[2]) // 2, goal[1] - 10, SMALL)
        rect, mask = self.frog_collision()
        outline = mask.outline(2)
        if len(outline) > 2:
            pygame.draw.lines(surface, cyan, True, [(rect.x + x, rect.y + y) for x, y in outline], 2)
        pygame.draw.circle(surface, (255, 235, 0), (round(self.frog_x), round(self.frog_y)), 4)
        ground = self.level.get('ground_y')
        if ground:
            pygame.draw.line(surface, (255, 235, 0), (0, ground), (W, ground), 1)
        mouse = getattr(self, 'mouse_pos', None)
        where = f'   Mouse: x={mouse[0]:.0f}, y={mouse[1]:.0f} pixels' if mouse else ''
        scene_text(surface, f'COLLISION VIEW ({self.level_id}) - C to hide.  Red = bump shape, green = landing, blue = Frogo.{where}',
                   W//2, H - 14, SMALL)

    def draw_stage_menu(self, surface):
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((12, 24, 32, 215))
        surface.blit(veil, (0, 0))
        rounded(surface, pygame.Rect(150, 40, 800, 590), (248, 250, 252), 18)
        txt(surface, 'Go to any round or scene', W//2, 75, MED, INK, True)
        current = getattr(self, 'sequence_index', -1)
        for i, rect in enumerate(stage_rects()):
            colour = (32, 111, 81) if i == current else (46, 75, 99)
            rounded(surface, rect, colour, 8)
            txt(surface, f'{i+1}. {stage_label(i)}', rect.x + 14, rect.y + 9, SMALL, (255, 255, 255))
        txt(surface, 'Click a stage.  ] next stage   [ previous stage   \\ or Esc closes this list', W//2, 605, SMALL, INK, True)

    def jump_to_stage(self, index):
        self.stage_menu = False
        self.menu = False
        index = max(0, min(len(GAME_SEQUENCE) - 1, index))
        self.level_fade = 0.0
        self.enter_sequence(index, preview=True)
        if self.mode == 'level':
            self.notify(f'Jumped to {stage_label(index)}', 2)

    def stage_key(self, event):
        """Developer shortcuts to reach any stage. Returns True when the key was used."""
        if not DEV_MODE:
            return False
        if event.key == pygame.K_BACKSLASH:
            self.stage_menu = not getattr(self, 'stage_menu', False)
            return True
        if getattr(self, 'stage_menu', False) and event.key == pygame.K_ESCAPE:
            self.stage_menu = False
            return True
        typing = (self.mode == 'level' and getattr(self, 'trap', None)) or self.mode in ('box', 'pike')
        if event.key in (pygame.K_c, pygame.K_F5) and not typing:
            self.show_collisions = not getattr(self, 'show_collisions', False)
            return True
        if event.key in (pygame.K_RIGHTBRACKET, pygame.K_LEFTBRACKET):
            step = 1 if event.key == pygame.K_RIGHTBRACKET else -1
            current = getattr(self, 'sequence_index', 0)
            if self.mode == 'round_summary':
                current = self.summary_next - 1
            self.jump_to_stage(current + step)
            return True
        return getattr(self, 'stage_menu', False)

    def click(self, pos):
        if getattr(self, 'stage_menu', False):
            for i, rect in enumerate(stage_rects()):
                if rect.collidepoint(pos):
                    self.jump_to_stage(i)
            return
        if self.mode == 'round_summary' and not self.menu:
            self.finish_summary()
            return
        if self.mode == 'pike' and not self.menu:
            for i, rect in enumerate(self.pike.buttons):
                if rect.collidepoint(pos): self.pike.choose(i)
            return
        if self.level_fade > 0:
            return
        if self.mode == 'level' and getattr(self,'trap',None) and not self.menu:
            if TRAP_SUBMIT_BUTTON.collidepoint(pos):
                self.submit_trap()
            return
        if self.menu:
            if RESUME_BUTTON.collidepoint(pos):
                self.menu = False
            elif MENU_RESTART_BUTTON.collidepoint(pos):
                if self.mode in ('level', 'level_complete', 'stairs_descent', 'window_escape') and self.level:
                    self.restart_level()
                    self.mode = 'level'
                self.menu = False
            elif HELP_BUTTON.collidepoint(pos):
                self.menu = False
                self.return_mode = self.mode
                self.mode = 'instructions_overlay'
            return
        if self.mode == 'instructions_overlay':
            self.mode = self.return_mode
            return
        if self.mode == 'scene':
            if GAME_SEQUENCE[self.sequence_index].get('id') == 'lake_arrival':
                if LAKE_JUMP_BUTTON.collidepoint(pos):
                    self.lake_arrival.start_jump()
                return
            if SCENES[GAME_SEQUENCE[self.sequence_index]['id']]['skippable'] and SKIP_SCENE_BUTTON.collidepoint(pos):
                self.advance()
        elif self.mode == 'instructions':
            if self.next_btn.collidepoint(pos):
                self.advance()
        elif self.mode in ('level','level_complete','stairs_descent','window_escape'):
            if self.menu_btn.collidepoint(pos):
                self.menu = True
                return
            if self.level.get('window_goal'):
                pos = (pos[0]+814, pos[1])
            if self.mode in ('level_complete', 'stairs_descent', 'window_escape'):
                return
            for i, b in enumerate(self.inputs):
                up, down = b.arrow_rects()
                if up.collidepoint(pos):
                    self.begin_adjustment(i, +1, 'mouse')
                    return
                if down.collidepoint(pos):
                    self.begin_adjustment(i, -1, 'mouse')
                    return
            for b in self.inputs:
                b.active = b.rect.collidepoint(pos)
            if self.plot_btn.collidepoint(pos):
                self.plot()
            elif self.jump_btn.collidepoint(pos):
                self.launch()
            elif self.restart_btn.collidepoint(pos):
                self.restart_level()
        elif self.mode == 'box':
            if self.box.click(pos):
                self.advance()
        elif self.mode == 'ending' and PLAY_AGAIN_BUTTON.collidepoint(pos):
            self.show_results = False
            self.enter_sequence(0)
        elif self.mode == 'ending' and RESULTS_BUTTON.collidepoint(pos) and self.round_results:
            self.show_results = not getattr(self, 'show_results', False)

    def key(self, event):
        if self.stage_key(event):
            return
        if DEV_MODE and (event.key == pygame.K_5 and event.mod & pygame.KMOD_SHIFT):
            self.preview('sailboard_ride')
            return
        if DEV_MODE and (event.key == pygame.K_6 and event.mod & pygame.KMOD_SHIFT):
            self.preview('round9')
            return
        if DEV_MODE and (event.key == pygame.K_4 and event.mod & pygame.KMOD_SHIFT):
            self.preview('pike_encounter')
            return
        if self.mode == 'pike' and not self.menu and event.key in (pygame.K_1,pygame.K_2,pygame.K_3):
            self.pike.choose(event.key-pygame.K_1)
            return
        if DEV_MODE and (event.key == pygame.K_F11 or (event.key == pygame.K_3 and event.mod & pygame.KMOD_SHIFT)):
            self.preview('lake_3')
            return
        if self.mode == 'round_summary' and not self.menu and event.key in (pygame.K_RETURN, pygame.K_SPACE):
            self.finish_summary()
            return
        if self.mode == 'level' and getattr(self,'trap',None) and not self.menu and event.key != pygame.K_ESCAPE:
            if event.key == pygame.K_RETURN:
                self.submit_trap()
            elif event.key == pygame.K_BACKSPACE:
                self.trap_answer = self.trap_answer[:-1]
            elif event.unicode.isprintable() and len(self.trap_answer)<45:
                self.trap_answer += event.unicode
            return
        if DEV_MODE and (event.key in EARLY_PREVIEW_KEYS):
            self.preview(EARLY_PREVIEW_KEYS[event.key])
            return
        if self.level_fade > 0:
            return
        if DEV_MODE and (event.key in PREVIEW_KEYS):
            self.preview(PREVIEW_KEYS[event.key])
            return
        if event.key == pygame.K_ESCAPE:
            if self.mode == 'instructions_overlay':
                self.mode = self.return_mode
            else:
                self.menu = not self.menu
            return
        if self.menu:
            return
        if self.mode == 'instructions_overlay':
            self.mode = self.return_mode
            return
        if self.mode == 'scene':
            if GAME_SEQUENCE[self.sequence_index].get('id') == 'lake_arrival':
                if event.key == pygame.K_j:
                    self.lake_arrival.start_jump()
                return
            if event.key == pygame.K_SPACE and SCENES[GAME_SEQUENCE[self.sequence_index]['id']]['skippable']:
                self.advance()
        elif self.mode == 'instructions':
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                self.advance()
        elif self.mode == 'level':
            if event.key == pygame.K_g:
                self.grid_on = not self.grid_on
            elif event.key == pygame.K_r:
                self.restart_level()
            elif event.key == pygame.K_TAB:
                active = next((i for i,b in enumerate(self.inputs) if b.active), -1)
                for b in self.inputs: b.active = False
                self.inputs[(active+1)%len(self.inputs)].active = True
            elif event.key in (pygame.K_UP, pygame.K_DOWN):
                selected = next((i for i,b in enumerate(self.inputs) if b.active), None)
                if selected is not None and not getattr(event, "repeat", False):
                    self.begin_adjustment(selected, +1 if event.key == pygame.K_UP else -1, 'keyboard')
            elif event.key == pygame.K_RETURN:
                self.plot()
            elif event.key == pygame.K_j or (event.key == pygame.K_s and (self.level.get('underwater') or (self.level.get('shore') and self.lily_pad == 1))):
                if not getattr(event, 'repeat', False):
                    self.launch()
            else:
                for b in self.inputs:
                    if b.active:
                        b.key(event)
                        self.edit_equation()  # Keep old plot for comparison; replot to launch.
        elif self.mode == 'box':
            self.box.key(event)
        elif self.mode == 'ending' and event.key == pygame.K_RETURN:
            self.enter_sequence(0)


async def main():
    global screen
    game = Game()
    frame = pygame.Surface((W, H))
    while game.running:
        real_dt = clock.tick(FPS)/1000.0
        dt = min(real_dt, .05)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                game.running = False
            elif event.type == pygame.VIDEORESIZE and sys.platform != 'emscripten':
                # Render internally at a fixed logical resolution, then scale.
                screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            elif event.type == pygame.KEYDOWN:
                game.key(event)
            elif event.type == pygame.KEYUP:
                if game.held_adjustment and game.held_adjustment[2] == 'keyboard':
                    game.held_adjustment = None
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if game.held_adjustment and game.held_adjustment[2] == 'mouse':
                    game.held_adjustment = None
            elif event.type == pygame.MOUSEMOTION:
                sx, sy = screen.get_size()
                scale = min(sx/W, sy/H)
                left, top = (sx-W*scale)/2, (sy-H*scale)/2
                game.mouse_pos = ((event.pos[0]-left)/scale, (event.pos[1]-top)/scale)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                sx, sy = screen.get_size()
                scale = min(sx/W, sy/H)
                left, top = (sx-W*scale)/2, (sy-H*scale)/2
                if left <= event.pos[0] < left+W*scale and top <= event.pos[1] < top+H*scale:
                    game.click(((event.pos[0]-left)/scale, (event.pos[1]-top)/scale))
        previous_mode = game.mode
        previous_index = game.sequence_index
        previous_scene_time = game.scene_elapsed
        previous_lake_jump = getattr(game.lake_arrival, 'jump_elapsed', None)
        game.update(real_dt if game.mode in ('scene', 'box') else dt)
        game.audio.update(game)
        if previous_mode == 'level' and (game.mode in ('level_complete', 'round_summary') or game.sequence_index > previous_index):
            game.audio.effect('complete')
        if game.lake_arrival is not None and previous_lake_jump is not None and game.lake_arrival.jump_elapsed is not None and previous_lake_jump < .55 <= game.lake_arrival.jump_elapsed:
            game.audio.effect('splash')
        if game.mode == 'scene' and game.sequence_index == previous_index and not game.menu:
            scene = GAME_SEQUENCE[game.sequence_index].get('id')
            if scene == 'sailboard_ride':
                fall_start = sum(f[2] for f in SAILBOARD_FRAMES if f[0] != 'frogo_sailboard_fall')
                if previous_scene_time < fall_start + .35 <= game.scene_elapsed:
                    game.audio.effect('gasp')
                if previous_scene_time < fall_start + 2.1 <= game.scene_elapsed:
                    game.audio.effect('man_splash')
                    game.audio.effect('large_splash', .25)
            elif scene == 'tornado_intro' and previous_scene_time < INTRO_HOPS + INTRO_APPROACH <= game.scene_elapsed:
                game.audio.effect('whoosh')
        frame.fill((0, 0, 0))
        if game.mode == 'instructions_overlay':
            game.draw_instructions(frame)
            txt(frame, 'Click or press Esc to return', W//2, 610, SMALL, BLUE, True)
        else:
            game.draw(frame)
        shake = (round(random.uniform(-7, 7)*game.shake/.22), round(random.uniform(-5, 5)*game.shake/.22)) if game.shake > 0 else (0, 0)
        if screen.get_size() == (W,H):
            if shake != (0, 0):
                screen.fill((0, 0, 0))
            screen.blit(frame, shake)
        else:
            sw, sh = screen.get_size()
            scale = min(sw/W, sh/H)
            dw, dh = round(W*scale), round(H*scale)
            screen.fill((16, 25, 35))
            scaled = pygame.transform.scale(frame, (dw, dh))
            screen.blit(scaled, ((sw-dw)//2, (sh-dh)//2))
        pygame.display.flip()
        await asyncio.sleep(0)  # pygbag browser event-loop compatibility
    if game.convertible is not None:
        game.convertible.stop()
    pygame.quit()


if __name__ == '__main__':
    asyncio.run(main())
