"""Small, dependency-free Mode S / ADS-B decoder.

Bit numbering in this module follows the wire order: bit zero is the most
significant bit of the first byte.
"""
import math

_MASK = 0xFFFFFF
_POLY = 0xFFF409
_CHARSET = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ##### ###############0123456789######"


def _crc_table():
    table = []
    for byte in range(256):
        value = byte << 16
        for _ in range(8):
            value = ((value << 1) & _MASK) ^ (_POLY if value & 0x800000 else 0)
        table.append(value)
    return table


_CRC_TABLE = _crc_table()


def crc24(bits_or_bytes):
    """Return the Mode S CRC-24 remainder for bytes (or a 0/1 bit iterable)."""
    if isinstance(bits_or_bytes, (bytes, bytearray, memoryview)):
        data = bytes(bits_or_bytes)
    else:
        values = list(bits_or_bytes)
        if values and all(v in (0, 1, False, True) for v in values):
            data = bytes(sum((int(values[i + j]) << (7 - j)) for j in range(min(8, len(values) - i)))
                         for i in range(0, len(values), 8))
        else:
            data = bytes(values)
    rem = 0
    for byte in data:
        rem = ((rem << 8) & _MASK) ^ _CRC_TABLE[((rem >> 16) ^ byte) & 0xFF]
    return rem


def crc24_residual(msg_bytes):
    return crc24(msg_bytes)


def _syndromes(nbits):
    """CRC residual produced by flipping each single bit of an n-bit message."""
    table = {}
    for bit in range(5, nbits):              # never 'fix' the DF field
        m = bytearray(nbits // 8)
        m[bit // 8] ^= 0x80 >> (bit % 8)
        table[crc24(m)] = bit
    return table


_SYNDROME_112 = _syndromes(112)


def fix_single_bit(msg_bytes):
    """Repair one flipped bit in a 112-bit DF17/18 message using its CRC.

    The CRC is linear, so the residual of a message with one wrong bit equals
    the residual of that bit alone: a table lookup finds it. Returns
    (fixed_bytes, bit_index) or (None, None). Only one bit is ever corrected,
    as in dump1090's default mode; two-bit repair is too easy to fool."""
    msg = bytearray(msg_bytes)
    if len(msg) != 14:
        return None, None
    bit = _SYNDROME_112.get(crc24(msg))
    if bit is None:
        return None, None
    msg[bit // 8] ^= 0x80 >> (bit % 8)
    if crc24(msg) != 0 or df(msg) not in (17, 18):
        return None, None
    return bytes(msg), bit


def _bits(msg, start, stop):
    value = 0
    for pos in range(start, stop):
        value = (value << 1) | ((msg[pos // 8] >> (7 - pos % 8)) & 1)
    return value


def df11_ic(msg_bytes):
    """Interrogator code of a DF11 all-call reply: the parity field is the CRC of
    the first 32 bits XOR the interrogator's II/SI code (0 for a spontaneous
    squitter). A clean reply gives a small value (< 80); noise gives anything."""
    msg = bytes(msg_bytes)
    return crc24(msg[:-3]) ^ _bits(msg, len(msg) * 8 - 24, len(msg) * 8)


def df(msg_bytes):
    value = _bits(msg_bytes, 0, 5)
    return 24 if value >= 24 else value


def msg_len_bits(df_value):
    return 112 if df_value in {16, 17, 18, 19, 20, 21, 24} else 56


def icao(msg_bytes):
    msg = bytes(msg_bytes)
    d = df(msg)
    if d in (11, 17, 18):
        return _bits(msg, 8, 32), False
    if d in (0, 4, 5, 16, 20, 21) and len(msg) >= 7:
        # AP is the transmitted parity field, xor'ed with the aircraft address.
        return crc24(msg[:-3]) ^ _bits(msg, len(msg) * 8 - 24, len(msg) * 8), True
    return None, False


def _altitude(code):
    """Barometric altitude in feet from a 13-bit AC field (DF0/4/16/20) or the
    12-bit altitude of an ADS-B airborne position message. Only the 25 ft
    (Q bit = 1) encoding is decoded; Gillham (100 ft) and metres give None."""
    value = int(code, 2)
    if len(code) == 13:
        if value & 0x40:            # M bit (7th of 13): altitude in metres
            return None
        if not (value & 0x10):      # Q bit (9th of 13)
            return None
        n = ((value & 0x1F80) >> 2) | ((value & 0x20) >> 1) | (value & 0xF)
    else:
        if not (value & 0x10):      # Q bit (8th of 12)
            return None
        n = ((value & 0xFE0) >> 1) | (value & 0xF)
    return n * 25 - 1000


def _squawk(code):
    # Wire order is C1 A1 C2 A2 C4 A4 X B1 D1 B2 D2 B4 D4.
    b = [int(x) for x in code]
    a = b[5] * 4 + b[3] * 2 + b[1]
    bb = b[11] * 4 + b[9] * 2 + b[7]
    c = b[4] * 4 + b[2] * 2 + b[0]
    d = b[12] * 4 + b[10] * 2 + b[8]
    return "%d%d%d%d" % (a, bb, c, d)


def _nl(lat):
    lat = abs(lat)
    if lat < 1e-9:
        return 59                      # the formula is 60 only by rounding here
    if lat >= 87.0:
        return 1
    x = 1.0 - (1.0 - math.cos(math.pi / 30.0)) / math.cos(math.radians(lat)) ** 2
    return int(math.floor(2.0 * math.pi / math.acos(x)))


def cpr_global(even, odd, max_pair_s=10.0):
    """Decode a pair of airborne CPR reports `(lat_cpr, lon_cpr, time)`.

    The selected longitude is that of the newer report, as required by CPR.
    """
    le, loe, te = even
    lodd, loo, to = odd
    if abs(te - to) > max_pair_s:
        return None
    scale = 131072.0
    j = math.floor(59 * le / scale - 60 * lodd / scale + 0.5)
    rle = 6.0 * ((j % 60) + le / scale)
    rlo = 360.0 / 59.0 * ((j % 59) + lodd / scale)
    if rle >= 270: rle -= 360
    if rlo >= 270: rlo -= 360
    if not (-90 <= rle <= 90 and -90 <= rlo <= 90):
        return None
    if _nl(rle) != _nl(rlo):
        return None
    use_even = te >= to
    lat = rle if use_even else rlo
    nl = _nl(lat)
    ni = max(nl - (0 if use_even else 1), 1)
    m = math.floor(loe * (nl - 1) / scale - loo * nl / scale + 0.5)
    lon = 360.0 / ni * ((m % ni) + (loe if use_even else loo) / scale)
    if lon > 180: lon -= 360
    if lon < -180: lon += 360
    return lat, lon


def cpr_local(ref_lat, ref_lon, lat_cpr, lon_cpr, odd):
    scale = 131072.0
    dlat = 360.0 / (59 if odd else 60)
    j = math.floor(ref_lat / dlat) + math.floor(0.5 + (ref_lat % dlat) / dlat - lat_cpr / scale)
    lat = dlat * (j + lat_cpr / scale)
    if lat >= 270: lat -= 360
    if not -90 <= lat <= 90:
        return None
    ni = max(_nl(lat) - (1 if odd else 0), 1)
    dlon = 360.0 / ni
    m = math.floor(ref_lon / dlon) + math.floor(0.5 + (ref_lon % dlon) / dlon - lon_cpr / scale)
    lon = dlon * (m + lon_cpr / scale)
    if lon > 180: lon -= 360
    if lon < -180: lon += 360
    return lat, lon


def decode(msg_bytes, t=None):
    msg = bytes(msg_bytes)
    d = df(msg)
    address, inferred_address = icao(msg)
    result = dict(df=d, icao=address, address_from_parity=inferred_address,
                  crc_ok=None, tc=None, callsign=None, altitude_ft=None,
                  squawk=None, gs_kt=None, track_deg=None, vr_fpm=None, cpr=None,
                  heading_deg=None, airspeed_kt=None, selected_altitude_ft=None,
                  baro_hpa=None)
    if d in (11, 17, 18):
        if d == 11:
            result['crc_ok'] = df11_ic(msg) < 80
        else:
            result['crc_ok'] = crc24_residual(msg) == 0
    if d == 18 and len(msg) >= 1 and _bits(msg, 5, 8) != 0:
        # DF18 with CF != 0 is TIS-B / ADS-R / non-ICAO addressing: different
        # formats, not decoded here.
        result['crc_ok'] = False
        result['icao'] = None
        return result
    if d in (0, 4, 16, 20) and len(msg) >= 7:
        result['altitude_ft'] = _altitude(format(_bits(msg, 19, 32), '013b'))
    if d in (5, 21) and len(msg) >= 7:
        result['squawk'] = _squawk(format(_bits(msg, 19, 32), '013b'))
    if d not in (17, 18) or len(msg) < 14:
        if d in (20, 21) and len(msg) >= 11:
            result['_mb'] = _bits(msg, 32, 88)
        return result
    tc = _bits(msg, 32, 37)
    result['tc'] = tc
    if 1 <= tc <= 4:
        chars = ''.join(_CHARSET[_bits(msg, 40 + n * 6, 46 + n * 6)] for n in range(8))
        result['callsign'] = chars.replace('#', '').strip() or None
    elif 9 <= tc <= 18:
        result['altitude_ft'] = _altitude(format(_bits(msg, 40, 52), '012b'))
        result['cpr'] = {'odd': bool(_bits(msg, 53, 54)), 'lat_cpr': _bits(msg, 54, 71),
                         'lon_cpr': _bits(msg, 71, 88)}
    elif tc == 28 and _bits(msg, 37, 40) == 1:
        # aircraft status: emergency state + the 4-digit squawk (Mode A code)
        code = _bits(msg, 43, 56)
        result['squawk'] = _squawk(format(code, '013b')) if code else None   # 0 = not available
        result['emergency'] = _bits(msg, 40, 43)
    elif tc == 29 and _bits(msg, 37, 39) == 1:
        # target state and status (ADS-B v2): what the autopilot is set to
        alt = _bits(msg, 41, 52)
        if alt:
            result['selected_altitude_ft'] = (alt - 1) * 32
        baro = _bits(msg, 52, 61)
        if baro:
            result['baro_hpa'] = round(800.0 + (baro - 1) * 0.8, 1)
    elif tc == 19:
        st = _bits(msg, 37, 40)
        vr = _bits(msg, 69, 78)
        if vr:
            result['vr_fpm'] = (vr - 1) * 64 * (-1 if _bits(msg, 68, 69) else 1)
        if st in (1, 2):
            ew, ns = _bits(msg, 46, 56), _bits(msg, 57, 67)
            if ew and ns:
                k = 4 if st == 2 else 1     # subtype 2 = supersonic, 4 kt steps
                vx = k * (ew - 1) * (-1 if _bits(msg, 45, 46) else 1)
                vy = k * (ns - 1) * (-1 if _bits(msg, 56, 57) else 1)
                result['gs_kt'] = math.hypot(vx, vy)
                result['track_deg'] = math.degrees(math.atan2(vx, vy)) % 360
        elif st in (3, 4):
            # airspeed + magnetic heading (no GNSS ground velocity available)
            hdg = _bits(msg, 46, 56)
            if _bits(msg, 45, 46): result['heading_deg'] = hdg * 360.0 / 1024
            speed = _bits(msg, 57, 67)
            if speed: result['airspeed_kt'] = (speed - 1) * (4 if st == 4 else 1)
    return result


def looks_like_bds50(mb):
    """True if a 56-bit MB field also reads as a sensible track-and-turn
    report (register 5,0). Used to refuse ambiguous register 4,0 guesses."""
    b = format(mb, '056b')
    def sgn(bits):
        v = int(bits, 2)
        return v - (1 << len(bits)) if bits[0] == '1' else v
    if b[0] == '1' and abs(sgn(b[1:11]) * 45.0 / 256) > 50:
        return False
    if b[23] == '1' and int(b[24:34], 2) * 2 > 700:
        return False
    if b[45] == '1' and int(b[46:56], 2) * 2 > 700:
        return False
    if b[23] == '1' and b[45] == '1' and abs(int(b[24:34], 2) - int(b[46:56], 2)) * 2 > 200:
        return False
    return any(b[i] == '1' for i in (0, 11, 23, 34, 45))


def bds40(mb):
    """Selected vertical intention (Comm-B register 4,0) from a 56-bit MB field.

    Comm-B replies do not carry their register number, so this is an inference:
    it returns None unless the layout is self-consistent (reserved bits zero,
    status bits set, values in a physical range). Returns
    (selected_altitude_ft, baro_setting_hpa)."""
    b = format(mb, '056b')
    if b[39:47] != '00000000' or b[51:53] != '00':
        return None
    mcp_ok, mcp = b[0] == '1', int(b[1:13], 2) * 16
    fms_ok, fms = b[13] == '1', int(b[14:26], 2) * 16
    baro_ok, baro = b[26] == '1', 800.0 + int(b[27:39], 2) * 0.1
    if not (mcp_ok and baro_ok):
        return None
    if not (1000 <= mcp <= 50000 and 900.0 <= baro <= 1100.0):
        return None
    if not fms_ok and int(b[14:26], 2) != 0:
        return None
    if b[47] == '0' and b[48:51] != '000':
        return None
    if b[53] == '0' and b[54:56] != '00':
        return None
    if fms_ok and not 0 <= fms <= 50000:
        return None
    if looks_like_bds50(mb):
        return None
    return mcp, round(baro, 1)


def bds20(mb):
    """Aircraft identification (Comm-B register 2,0): first byte 0x20, then
    eight 6-bit characters. Inferred like bds40: None unless every character
    is a letter, digit or trailing space."""
    b = format(mb, '056b')
    if b[:8] != '00100000':
        return None
    chars = ''.join(_CHARSET[int(b[8 + 6 * n:14 + 6 * n], 2)] for n in range(8))
    text = chars.rstrip(' ')
    if not text or '#' in text or ' ' in text:
        return None
    return text


class Tracker:
    """Per-aircraft state built only from messages we can trust.

    * DF17/18 with a clean CRC create and update an aircraft.
    * Replies whose address is hidden in the parity (DF0/4/5/20/21) are used
      only when the recovered address belongs to an aircraft already confirmed
      by a clean DF17/18. Anything else is counted as unconfirmed and ignored.
    """

    def __init__(self, max_pair_s=10.0, max_local_s=30.0):
        self.aircraft = {}
        self.max_pair_s = max_pair_s
        # Local CPR is only unambiguous within ~180 NM of the reference, so a
        # reference position is used for at most this long (30 s at 600 kt
        # is 5 NM).
        self.max_local_s = max_local_s
        self.positions = []          # (t, icao, lat, lon, altitude_ft, method)
        self.unconfirmed = 0

    def _state(self, address):
        return self.aircraft.setdefault(address, {
            'icao': '%06X' % address, 'callsign': None, 'altitude_ft': None,
            'gs_kt': None, 'track_deg': None, 'vr_fpm': None, 'squawk': None,
            'selected_altitude_ft': None, 'baro_hpa': None, 'position': None,
            'first_seen_s': None, 'last_seen_s': None, 'df17_count': 0,
            'other_count': 0, '_cpr': {}, '_pending': [], '_pos_t': None})

    def feed(self, decoded, t=None, fixed_bit=None):
        t = 0.0 if t is None else float(t)
        address, d = decoded.get('icao'), decoded['df']
        if address is None:
            return decoded
        if d in (17, 18) and not decoded.get('crc_ok'):
            return decoded                       # failed checksum: never used
        repaired = fixed_bit is not None and fixed_bit >= 0
        if d in (17, 18) and repaired and address not in self.aircraft:
            # A one-bit repair may only update an aircraft that a clean message
            # already confirmed. A wrong repair can't invent a new aircraft.
            self.unconfirmed += 1
            return decoded
        if d in (17, 18):
            st = self._state(address)
            st['df17_count'] += 1
        elif address in self.aircraft:
            st = self.aircraft[address]
            if d == 11 and not decoded.get('crc_ok'):
                return decoded
            st['other_count'] += 1
            decoded['confirmed_address'] = True
        else:
            self.unconfirmed += 1
            return decoded
        st['first_seen_s'] = t if st['first_seen_s'] is None else st['first_seen_s']
        st['last_seen_s'] = t
        for key in ('callsign', 'altitude_ft', 'gs_kt', 'track_deg', 'vr_fpm', 'squawk',
                    'selected_altitude_ft', 'baro_hpa'):
            if decoded.get(key) is not None:
                st[key] = decoded[key]
        if d in (17, 18) and decoded.get('selected_altitude_ft') is not None:
            st['_target_from_adsb'] = True
        cpr = decoded.get('cpr')
        if cpr and d in (17, 18):
            st['_cpr'][cpr['odd']] = (cpr['lat_cpr'], cpr['lon_cpr'], t)
            pos, method = None, None
            if False in st['_cpr'] and True in st['_cpr']:
                ev, od = st['_cpr'][False], st['_cpr'][True]
                if abs(ev[2] - od[2]) <= self.max_pair_s:
                    pos, method = cpr_global(ev, od, self.max_pair_s), 'global'
            fresh = st['position'] is not None and t - st['_pos_t'] <= self.max_local_s
            if pos is None and fresh:
                pos, method = cpr_local(st['position'][0], st['position'][1],
                                        cpr['lat_cpr'], cpr['lon_cpr'], cpr['odd']), 'local'
            if pos is not None and method == 'global' and st['position'] is None:
                # First fix: reports heard before it (all of one parity, so no
                # pair yet) can now be decoded locally against this fix. An
                # airliner moves a few km in 10 s; local CPR is unambiguous
                # within about 300 km, so this is safe.
                for (pt, plat, plon, podd, palt) in st['_pending']:
                    if abs(t - pt) > self.max_local_s:
                        continue
                    bp = cpr_local(pos[0], pos[1], plat, plon, podd)
                    if bp is not None:
                        self.positions.append((pt, st['icao'], bp[0], bp[1], palt, 'local (back-filled)'))
                st['_pending'] = []
            if pos is None and st['position'] is None:
                st['_pending'].append((t, cpr['lat_cpr'], cpr['lon_cpr'], cpr['odd'],
                                       decoded.get('altitude_ft')))
            if pos is not None:
                st['position'] = pos
                st['_pos_t'] = t
                decoded['lat'], decoded['lon'], decoded['position_method'] = pos[0], pos[1], method
                self.positions.append((t, st['icao'], pos[0], pos[1], decoded.get('altitude_ft'), method))
        if d in (20, 21) and decoded.get('_mb') is not None:
            name = bds20(decoded['_mb'])
            if name is not None:
                st['callsign'] = decoded['callsign'] = name
                decoded['bds'] = '2,0 (inferred)'
            v = bds40(decoded['_mb'])
            if v is not None:
                if not st.get('_target_from_adsb'):
                    st['selected_altitude_ft'], st['baro_hpa'] = v
                st['selected_altitude_bds40_ft'], st['baro_bds40_hpa'] = v
                decoded['selected_altitude_ft'], decoded['baro_hpa'] = v
                decoded['bds'] = '4,0 (inferred)'
        return decoded

    def summary(self):
        self.positions.sort()
        return [{k: v for k, v in st.items() if not k.startswith('_')}
                for st in self.aircraft.values()]
