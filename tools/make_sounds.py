"""Synthesize the small UI sounds added for flies and stars (no samples needed).
Writes WAV files, then converts them to .ogg with ffmpeg into src/assets/sounds/."""
import numpy as np, wave, subprocess, os, sys
RATE = 44100
OUT = os.path.join(os.path.dirname(__file__), '..', 'src', 'assets', 'sounds')

def bell(freq, dur, decay=6.0, vol=0.5):
    t = np.linspace(0, dur, int(RATE*dur), False)
    env = np.exp(-decay*t) * np.minimum(1, t/0.004)
    tone = np.sin(2*np.pi*freq*t) + 0.35*np.sin(2*np.pi*freq*2.0*t) + 0.12*np.sin(2*np.pi*freq*3.01*t)
    return vol*env*tone

def place(track, sound, start):
    i = int(start*RATE); track[i:i+len(sound)] += sound[:len(track)-i]

def save(name, data):
    data = data / max(1e-9, np.max(np.abs(data))) * 0.8
    pcm = (data*32767).astype(np.int16)
    wav = os.path.join(OUT, name + '.wav')
    with wave.open(wav, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm.tobytes())
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', wav, '-c:a', 'libvorbis', '-q:a', '4',
                    os.path.join(OUT, name + '.ogg')], check=True)
    os.remove(wav)

# Star: rising major arpeggio (C6 E6 G6) with a soft sparkle on top.
star = np.zeros(int(RATE*1.1))
for i, f in enumerate((1046.5, 1318.5, 1568.0)):
    place(star, bell(f, 0.8, 5.5, 0.5), i*0.09)
place(star, bell(2093.0, 0.6, 7, 0.18), 0.27)
save('star_chime', star)

# Fly catch: a quick upward "zip" then a little pop.
dur = 0.16; t = np.linspace(0, dur, int(RATE*dur), False)
freq = 500 + 1600*(t/dur)**1.5
zip_ = 0.35*np.sin(2*np.pi*np.cumsum(freq)/RATE) * np.exp(-3*t) * np.minimum(1, t/0.005)
fly = np.zeros(int(RATE*0.45))
place(fly, zip_, 0)
place(fly, bell(1760, 0.3, 14, 0.45), 0.14)
save('fly_catch', fly)
print('ok')
