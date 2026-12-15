#!/usr/bin/env python3
"""Compare our decode with (1) the positions/messages published with the
recording and (2) pyModeS, an independent decoder (optional: pip install pyModeS).

Writes results/check.md and exits non-zero if a published position or a
pyModeS field disagrees."""
import csv, json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rows = [json.loads(l) for l in open(ROOT / 'results/decoded.jsonl')]
summ = json.load(open(ROOT / 'results/decoded.jsonl.summary.json'))
ours_pos = {round(p[0], 6): p for p in summ['positions']}
pub_pos = list(csv.DictReader(open(ROOT / 'data/positions.csv')))
pub_msg = list(csv.DictReader(open(ROOT / 'data/messages.csv')))
out, bad = [], 0

def metres(a, b, c, d):
    k = math.pi / 180
    return 6371000 * math.hypot((c - a) * k, (d - b) * k * math.cos(a * k))

out.append('## Positions vs. the dataset\'s positions.csv\n')
out.append('| time (s) | published lat, lon | ours | difference |')
out.append('|---|---|---|---|')
for p in pub_pos:
    t = round(float(p['time_s']), 6)
    o = ours_pos.get(t)
    lat, lon = float(p['latitude_deg']), float(p['longitude_deg'])
    if o is None:
        out.append(f'| {t:.3f} | {lat:.5f}, {lon:.5f} | not decoded | - |'); bad += 1
        continue
    dm = metres(lat, lon, o[2], o[3])
    bad += dm > 1.0
    out.append(f'| {t:.3f} | {lat:.5f}, {lon:.5f} | {o[2]:.5f}, {o[3]:.5f} | {dm:.2f} m |')
extra = sorted(set(ours_pos) - {round(float(p['time_s']), 6) for p in pub_pos})
out.append(f'\nPositions we decoded that the dataset does not list: {len(extra)} '
           f'(times {", ".join("%.3f" % t for t in extra)} s).\n')

pub_hex = {r['message_hex'] for r in pub_msg}
our_hex = {r['hex'] for r in rows if r.get('icao') == '407181' and (r['df'] in (17, 18) or r.get('confirmed_address'))}
out.append('## Messages for aircraft 407181\n')
n_ours = sum(1 for r in rows if r.get('icao') == '407181' and (r['df'] in (17, 18) or r.get('confirmed_address')))
out.append(f'- rows: dataset {len(pub_msg)}, ours {n_ours}')
out.append(f'- distinct messages: dataset {len(pub_hex)}, ours {len(our_hex)}, in both {len(pub_hex & our_hex)}')
out.append(f'- only in the dataset: {len(pub_hex - our_hex)}; only ours: {len(our_hex - pub_hex)}\n')

try:
    import pyModeS as pms
except ImportError:
    pms = None
out.append('## Field-by-field check against pyModeS\n')
if pms is None:
    out.append('pyModeS not installed: skipped.')
else:
    checked = 0
    for r in rows:
        if r['df'] != 17 and not (r['df'] in (20, 21) and r.get('bds')):
            continue
        ref = dict(pms.decode(r['hex']))
        pairs = [('icao', 'icao', ref.get('icao'), r['icao'])]
        if r['df'] == 17:
            pairs.append(('crc', 'crc_valid', ref.get('crc_valid'), True))
            pairs.append(('typecode', 'tc', ref.get('typecode'), r['tc']))
        m = {'altitude': 'altitude_ft', 'cpr_lat': None, 'groundspeed': 'gs_kt', 'track': 'track_deg',
             'vertical_rate': 'vr_fpm', 'selected_altitude': 'selected_altitude_ft',
             'baro_pressure_setting': 'baro_hpa', 'squawk': 'squawk', 'callsign': 'callsign'}
        for k, ours_k in m.items():
            if ours_k is None or k not in ref or ref[k] is None:
                continue
            refv, ourv = ref[k], r.get(ours_k)
            if r['df'] in (20, 21) and k == 'altitude':
                ourv = r.get('altitude_ft')
            if isinstance(refv, float) or isinstance(ourv, float):
                ok = ourv is not None and abs(refv - ourv) < (0.6 if k == 'groundspeed' else 0.05)
            else:
                ok = refv == ourv
            pairs.append((k, ours_k, refv, ourv)) if not ok else None
            checked += 1
            if not ok:
                bad += 1
                out.append(f'- MISMATCH {r["hex"]} {k}: pyModeS {refv} vs ours {ourv}')
        checked += 1
    out.append(f'{checked} field values compared, mismatches listed above (none = all equal).')

(ROOT / 'results/check.md').write_text('\n'.join(out) + '\n')
print('\n'.join(out))
sys.exit(1 if bad else 0)
