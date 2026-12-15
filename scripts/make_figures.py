#!/usr/bin/env python3
"""Rebuild every figure in figures/ from data/recording.bin and results/decoded.jsonl."""
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FIG = ROOT / 'figures'
FIG.mkdir(exist_ok=True)
FS = 2e6

INK, INK2, MUTED, GRID, SURF = '#0b0b0b', '#52514e', '#8a8984', '#e4e3df', '#fcfcfb'
BLUE, ORANGE, AQUA = '#2a78d6', '#eb6834', '#1baf7a'
plt.rcParams.update({
    'figure.facecolor': SURF, 'axes.facecolor': SURF, 'savefig.facecolor': SURF,
    'axes.edgecolor': MUTED, 'axes.labelcolor': INK2, 'xtick.color': INK2, 'ytick.color': INK2,
    'axes.spines.top': False, 'axes.spines.right': False, 'axes.grid': True,
    'grid.color': GRID, 'grid.linewidth': 0.8, 'font.size': 11, 'axes.titlesize': 13,
    'axes.titleweight': 'bold', 'axes.titlecolor': INK, 'axes.titlelocation': 'left',
})
SOURCE = ('Data: Costa, Paiva, Fontes (FEUP), Porto, RTL-SDR at 1090 MHz, CC BY 4.0, '
          'doi:10.5281/zenodo.23342598. Decoded with gr-overhead.')


def foot(fig, extra=''):
    import textwrap
    width = int(fig.get_figwidth() * 17)
    text = '\n'.join(textwrap.wrap((extra + '  ' if extra else '') + SOURCE, width))
    fig.text(0.01, 0.01, text, fontsize=7.5, color=MUTED, ha='left', va='bottom')


raw = np.fromfile(ROOT / 'data/recording.bin', dtype=np.uint8)
iq = (raw[0::2].astype(np.float32) - 127.5) + 1j * (raw[1::2].astype(np.float32) - 127.5)
mag = np.abs(iq)
rows = [json.loads(l) for l in open(ROOT / 'results/decoded.jsonl')]
summ = json.load(open(ROOT / 'results/decoded.jsonl.summary.json'))
ac = summ['aircraft'][0]
pos = summ['positions']
mine = [r for r in rows if r.get('icao') == ac['icao'] and (r['df'] in (17, 18) or r.get('confirmed_address'))]
adsb = [r for r in mine if r['df'] == 17]

# ---------------------------------------------------------------- 1. track
lat0, lon0 = pos[0][2], pos[0][3]
kx = 111.32 * math.cos(math.radians(lat0))
ky = 110.57
px = np.array([(p[3] - lon0) * kx for p in pos])
py = np.array([(p[2] - lat0) * ky for p in pos])
fig, ax = plt.subplots(figsize=(7.0, 8.8))
ax.plot(px, py, color=BLUE, lw=2, zorder=2)
ax.scatter(px, py, s=46, color=BLUE, edgecolor=SURF, linewidth=2, zorder=3)
for p, x, y in zip(pos, px, py):
    if p is pos[0] or p is pos[-1]:
        ax.annotate(f"t = {p[0]:.1f} s", (x, y), xytext=(10, -4), textcoords='offset points', color=INK2, fontsize=10)
ax.annotate('', xy=(px[-1], py[-1] + 0.6), xytext=(px[-1], py[-1]),
            arrowprops=dict(arrowstyle='-|>', color=BLUE, lw=2))
# Porto city centre for scale (public reference point, not the receiver)
cx, cy = (-8.6109 - lon0) * kx, (41.1496 - lat0) * ky
ax.scatter([cx], [cy], marker='s', s=40, color=INK2, zorder=3)
ax.annotate('Porto city centre', (cx, cy), xytext=(8, 4), textcoords='offset points', color=INK2, fontsize=10)
gs_kmh = ac['gs_kt'] * 1.852
# Autopilot target: the radar reply (register 4,0) has finer steps than ADS-B
# type 29 (32 ft, 0.8 hPa). Use it when the two agree.
sel, baro = ac['selected_altitude_ft'], ac['baro_hpa']
if ac.get('selected_altitude_bds40_ft') is not None and abs(ac['selected_altitude_bds40_ft'] - sel) <= 32:
    sel, baro = ac['selected_altitude_bds40_ft'], ac['baro_bds40_hpa']
txt = (f"{ac['callsign']}   (aircraft address {ac['icao']})\n"
       f"altitude {ac['altitude_ft']:,} ft  ·  autopilot set to {sel:,} ft\n"
       f"ground speed {gs_kmh:,.0f} km/h  ·  track {ac['track_deg']:.0f}° (north)\n"
       f"climb rate {ac['vr_fpm']} ft/min  ·  squawk {ac['squawk']}  ·  pressure set {baro} hPa")
ax.text(0.03, 0.04, txt, transform=ax.transAxes, va='bottom', fontsize=9.6, color=INK, linespacing=1.6,
        bbox=dict(boxstyle='round,pad=0.6', fc='white', ec=GRID))
ax.set_aspect('equal')
ax.set_xlabel('km east of the first fix')
ax.set_ylabel('km north of the first fix')
ax.set_xlim(min(cx, px.min()) - 2.0, px.max() + 3.0)
ax.set_ylim(py.min() - 9.0, max(cy, py.max()) + 1.5)
ax.set_title(f'One airliner over Porto, 18 seconds:\n{len(pos)} positions it broadcast itself')
foot(fig)
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(FIG / 'fig1_track.png', dpi=160)
plt.close(fig)

# ------------------------------------------------------- 2. burst timeline
bin_s = 0.002
nb = int(len(mag) / (FS * bin_s))
env = mag[:int(nb * FS * bin_s)].reshape(nb, -1).max(axis=1)
t = np.arange(nb) * bin_s
fig, ax = plt.subplots(figsize=(10, 4.4))
ax.plot(t, env, color=MUTED, lw=0.6)
t17 = [r['time_s'] for r in adsb]
toth = [r['time_s'] for r in mine if r['df'] != 17]
ax.scatter(t17, [24.5] * len(t17), marker='v', s=40, color=BLUE, label=f'ADS-B messages (DF17): {len(t17)}')
ax.scatter(toth, [22.5] * len(toth), marker='|', s=60, color=ORANGE,
           label=f'replies to ground radar, same plane: {len(toth)}')
ax.set_ylim(0, 27)
ax.set_xlim(0, t[-1])
ax.set_xlabel('time (s)')
ax.set_ylabel('signal strength\n(ADC units, peak per 2 ms)')
ax.set_title('Everything heard at 1090 MHz in 18 seconds')
ax.legend(loc='upper left', bbox_to_anchor=(0, -0.2), frameon=False, fontsize=9.5, ncol=2)
foot(fig)
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(FIG / 'fig2_timeline.png', dpi=160)
plt.close(fig)

# ------------------------------------------------------ 3. one message, bit by bit
r = next(r for r in adsb if r.get('lat') is not None and r.get('fixed_bit', -1) < 0)
s0 = r['sample']
seg = mag[s0 - 6:s0 + 16 + 224 + 6]
ts = (np.arange(len(seg)) - 6) * 0.5               # microseconds from preamble start
bits = ''.join(f'{b:08b}' for b in bytes.fromhex(r['hex']))
fig, ax = plt.subplots(figsize=(13, 4.6))
ax.axvspan(-0.25, 7.75, color='#dde9f8', lw=0)
ax.vlines(ts, 0, seg, color=INK2, lw=1.2)
ax.plot(ts, seg, 'o', ms=2.5, color=INK2)
fields = [('DF', 0, 5), ('CA', 5, 8), (f'aircraft address {r["icao"]}', 8, 32),
          ('message: altitude + position (CPR)', 32, 88), ('CRC parity', 88, 112)]
top = seg.max() * 1.12
for i, (name, a, b) in enumerate(fields):
    x0, x1 = 8 + a - 0.25, 8 + b - 0.25
    col = [BLUE, AQUA, ORANGE, BLUE, MUTED][i]
    ax.plot([x0 + 0.1, x1 - 0.1], [top, top], color=col, lw=3, solid_capstyle='butt')
    ax.text((x0 + x1) / 2, top * 1.03, name, ha='center', va='bottom', fontsize=9.5, color=INK)
for k in range(0, 112):
    ax.text(8 + k + 0.25, -seg.max() * 0.07, bits[k], ha='center', va='top', fontsize=5.6,
            color=BLUE if bits[k] == '1' else MUTED, family='monospace')
ax.text(3.75, top * 0.88, 'preamble\n(8 µs)', ha='center', fontsize=9.5, color=INK2)
ax.set_ylim(-seg.max() * 0.18, top * 1.2)
ax.set_xlim(ts[0], ts[-1])
ax.set_xlabel('microseconds')
ax.set_ylabel('|IQ| (ADC units)')
ax.set_title(f'One 120 µs message at t = {r["time_s"]:.3f} s, as received. '
             'A pulse early in each 1 µs slot is a 1, late is a 0')
foot(fig, f'Message {r["hex"]}.')
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(FIG / 'fig3_one_message.png', dpi=170)
plt.close(fig)

# ----------------------------------------------------- 4. waterfall around bursts
c = adsb[len(adsb) // 2]['sample']
a0 = c - 3000
blk = iq[a0:a0 + 8000] - iq[a0:a0 + 8000].mean()
nfft, hop = 64, 8
frames = np.array([blk[i:i + nfft] * np.hanning(nfft) for i in range(0, len(blk) - nfft, hop)])
spec = 20 * np.log10(np.abs(np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)) + 1e-3)
fig, ax = plt.subplots(figsize=(10, 4.2))
ext = [(-FS / 2) / 1e6 + 1090, (FS / 2) / 1e6 + 1090, len(frames) * hop / FS * 1e3, 0]
im = ax.imshow(spec, aspect='auto', extent=ext, cmap='Blues', vmin=np.percentile(spec, 40),
               vmax=np.percentile(spec, 99.8))
ax.grid(False)
ax.set_xlabel('frequency (MHz)')
ax.set_ylabel('time (ms)')
ax.set_title('Waterfall, 4 ms around one message: the reply is a 120 µs flash across the band')
cb = fig.colorbar(im, ax=ax, pad=0.01)
cb.set_label('power (dB, relative)', color=INK2)
foot(fig)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(FIG / 'fig4_waterfall.png', dpi=160)
plt.close(fig)

# --------------------------------------- 5. bit decisions (PPM "constellation")
first, second, val = [], [], []
for r in adsb:
    s = r['sample'] + 16
    b = ''.join(f'{x:08b}' for x in bytes.fromhex(r['hex']))
    for k in range(112):
        first.append(mag[s + 2 * k]); second.append(mag[s + 2 * k + 1]); val.append(b[k])
first, second, val = np.array(first), np.array(second), np.array(val)
fig, ax = plt.subplots(figsize=(6.4, 6))
for v, col, lab in (('1', BLUE, 'decided 1'), ('0', ORANGE, 'decided 0')):
    m = val == v
    ax.scatter(first[m], second[m], s=9, color=col, alpha=0.55, lw=0, label=f'{lab} ({m.sum():,} bits)')
lim = max(first.max(), second.max()) * 1.05
ax.plot([0, lim], [0, lim], color=INK2, lw=1, ls='--')
ax.text(lim * 0.62, lim * 0.68, 'decision line', rotation=45, color=INK2, fontsize=9.5)
ax.set_xlim(0, lim); ax.set_ylim(0, lim); ax.set_aspect('equal')
ax.set_xlabel('first half of the bit slot (|IQ|)')
ax.set_ylabel('second half of the bit slot (|IQ|)')
ax.set_title(f'Every bit of the {len(adsb)} ADS-B messages')
ax.legend(frameon=False, loc='upper right')
foot(fig)
fig.tight_layout(rect=(0, 0.07, 1, 1))
fig.savefig(FIG / 'fig5_bit_decisions.png', dpi=160)
plt.close(fig)
print('figures written to', FIG)
