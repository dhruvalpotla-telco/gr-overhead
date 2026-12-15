#!/usr/bin/env python3
#
# Copyright 2026 Dhruval Potla.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Checks for the pure-Python Mode S decoder (no flowgraph needed).

Reference messages: the worked examples in Junzi Sun, "The 1090 MHz Riddle"
(2nd ed.), and real frames from the Porto recording used in this project."""
import os
import sys

from gnuradio import gr_unittest

try:
    from gnuradio.overhead import modes
except ImportError:                      # running from the source tree
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import modes


def dec(h):
    return modes.decode(bytes.fromhex(h))


class qa_modes(gr_unittest.TestCase):

    def test_crc_clean_and_corrupted(self):
        for h in ('8D4840D6202CC371C32CE0576098', '8D40621D58C382D690C8AC2863A7',
                  '8D40621D58C386435CC412692AD6', '8D485020994409940838175B284F',
                  '8D40718158AF835AA5DF2DB378DC'):
            self.assertEqual(modes.crc24_residual(bytes.fromhex(h)), 0, h)
            for bit in (5, 40, 100):                 # any single flipped bit is caught
                bad = bytearray(bytes.fromhex(h))
                bad[bit // 8] ^= 0x80 >> (bit % 8)
                self.assertNotEqual(modes.crc24_residual(bad), 0)

    def test_identification(self):
        d = dec('8D4840D6202CC371C32CE0576098')
        self.assertEqual((d['df'], d['icao'], d['tc'], d['callsign']), (17, 0x4840D6, 4, 'KLM1023'))
        self.assertTrue(d['crc_ok'])

    def test_airborne_position_global_cpr(self):
        ev, od = dec('8D40621D58C382D690C8AC2863A7'), dec('8D40621D58C386435CC412692AD6')
        self.assertEqual(ev['altitude_ft'], 38000)
        self.assertFalse(ev['cpr']['odd'])
        self.assertTrue(od['cpr']['odd'])
        lat, lon = modes.cpr_global((ev['cpr']['lat_cpr'], ev['cpr']['lon_cpr'], 2.0),
                                    (od['cpr']['lat_cpr'], od['cpr']['lon_cpr'], 1.0))
        self.assertAlmostEqual(lat, 52.25720, places=4)
        self.assertAlmostEqual(lon, 3.91937, places=4)
        # pairs too far apart in time are refused
        self.assertIsNone(modes.cpr_global((1, 1, 0.0), (1, 1, 11.0)))

    def test_local_cpr_matches_global(self):
        ev = dec('8D40621D58C382D690C8AC2863A7')['cpr']
        lat, lon = modes.cpr_local(52.258, 3.918, ev['lat_cpr'], ev['lon_cpr'], False)
        self.assertAlmostEqual(lat, 52.25720, places=4)
        self.assertAlmostEqual(lon, 3.91937, places=4)

    def test_velocity(self):
        d = dec('8D485020994409940838175B284F')
        self.assertAlmostEqual(d['gs_kt'], 159.20, places=1)
        self.assertAlmostEqual(d['track_deg'], 182.88, places=1)
        self.assertEqual(d['vr_fpm'], -832)

    def test_porto_short_replies(self):
        # DF0 / DF11 / DF20 frames of aircraft 407181 from the Porto recording
        d0 = dec('02E195B8167BD0')
        self.assertEqual((d0['df'], d0['icao'], d0['altitude_ft']), (0, 0x407181, 34000))
        self.assertTrue(d0['address_from_parity'])
        d11 = dec('5D407181BAF412')
        self.assertEqual((d11['df'], d11['icao']), (11, 0x407181))
        self.assertTrue(d11['crc_ok'])
        d20 = dec('A00015B8C26E1370A80000C5C0A1')
        self.assertEqual((d20['df'], d20['icao'], d20['altitude_ft']), (20, 0x407181, 34000))
        self.assertEqual(modes.bds40(d20['_mb']), (34000, 1013.2))

    def test_porto_status_target_and_name(self):
        d28 = dec('8D407181E1008600000000BFAE74')            # ADS-B aircraft status
        self.assertEqual((d28['tc'], d28['squawk'], d28['emergency']), (28, '4402', 0))
        d29 = dec('8D407181EA428867F53C088FB404')            # target state and status
        self.assertEqual((d29['tc'], d29['selected_altitude_ft'], d29['baro_hpa']), (29, 34016, 1013.6))
        d20 = dec('A00015B8201584F2D0E620D230B2')            # Comm-B with the flight number
        self.assertEqual(modes.bds20(d20['_mb']), 'EXS24NX')
        self.assertIsNone(modes.bds40(d20['_mb']))
        self.assertIsNone(modes.bds20(dec('A00015B8C26E1370A80000C5C0A1')['_mb']))

    def test_backfill_before_first_fix(self):
        tr = modes.Tracker()
        # three even reports, then the first odd one makes a pair
        for t, h in ((1.0343965, '8D40718158AF835AA5DF2DB378DC'),
                     (3.1046085, '8D40718158AF835B59DF2739DE32'),
                     (9.1945265, '8D40718158AF86E8BDEB2E7F2D9C')):
            tr.feed(dec(h), t)
        tr.summary()
        got = [(round(p[2], 6), round(p[3], 6), p[5]) for p in tr.positions]
        # same values as positions.csv published with the recording
        self.assertEqual(got[0], (41.031097, -8.512878, 'local (back-filled)'))
        self.assertEqual(got[1], (41.035217, -8.513245, 'local (back-filled)'))
        self.assertEqual(got[2], (41.047808, -8.514529, 'global'))

    def test_df11_with_interrogator_code(self):
        head = bytes.fromhex('5D407181')
        for ic in (0, 5, 63):
            pi = modes.crc24(head) ^ ic
            msg = head + pi.to_bytes(3, 'big')
            self.assertEqual(modes.df11_ic(msg), ic)
            self.assertTrue(modes.decode(msg)['crc_ok'])
        noisy = bytearray(head + (modes.crc24(head) ^ 5).to_bytes(3, 'big'))
        noisy[2] ^= 0x04
        self.assertFalse(modes.decode(noisy)['crc_ok'])

    def test_tracker_refuses_bad_crc_and_new_repaired_aircraft(self):
        tr = modes.Tracker()
        good = '8D40718158AF835AA5DF2DB378DC'
        bad = bytearray(bytes.fromhex(good)); bad[7] ^= 0x01
        tr.feed(modes.decode(bytes(bad)), 0.1)               # failed CRC
        tr.feed(dec(good), 0.2, fixed_bit=60)                 # 'repaired' but aircraft unknown
        self.assertEqual(tr.summary(), [])
        tr.feed(dec(good), 0.3)                               # clean: confirms it
        tr.feed(dec(good), 0.4, fixed_bit=60)                 # repaired, known aircraft: accepted
        self.assertEqual(tr.summary()[0]['df17_count'], 2)

    def test_bds40_refuses_track_and_turn_lookalike(self):
        self.assertIsNone(modes.bds40(0x82943933400000))
        self.assertIsNone(modes.bds40(0x82943933600000))

    def test_cpr_edges(self):
        self.assertIsNone(modes.cpr_global((0, 0, 1.0), (65536, 0, 0.0)))
        self.assertEqual(modes._nl(0.0), 59)
        self.assertEqual(modes._nl(88.0), 1)
        lat, lon = modes.cpr_local(5.0, -179.99, 0, 131071, False)
        self.assertTrue(-180 <= lon <= 180)

    def test_df18_non_icao_is_not_decoded(self):
        msg = bytearray(bytes.fromhex('8D40718158AF835AA5DF2DB378DC'))
        msg[0] = (18 << 3) | 1                                # DF18, CF=1
        self.assertIsNone(modes.decode(bytes(msg))['icao'])

    def test_altitude_encodings(self):
        self.assertEqual(modes._altitude('110000111000'), 38000)    # 12-bit ADS-B, Q=1
        self.assertIsNone(modes._altitude('110000101000'))          # Q=0 (Gillham)
        self.assertIsNone(modes._altitude('0000001000000'))          # 13-bit, M=1

    def test_squawk_bit_order(self):
        order = ['C1', 'A1', 'C2', 'A2', 'C4', 'A4', 'X', 'B1', 'D1', 'B2', 'D2', 'B4', 'D4']
        for code in ('7000', '1234', '7700', '0000', '4402'):
            a, b, c, d = (int(x) for x in code)
            v = {'X': 0}
            for name, digit in zip('ABCD', (a, b, c, d)):
                v[name + '1'], v[name + '2'], v[name + '4'] = digit & 1, (digit >> 1) & 1, (digit >> 2) & 1
            self.assertEqual(modes._squawk(''.join(str(v[k]) for k in order)), code)

    def test_tracker_ignores_unconfirmed_parity_frames(self):
        tr = modes.Tracker()
        tr.feed(dec('02E195B8167BD0'), 0.1)          # address only from parity: not trusted yet
        self.assertEqual(tr.summary(), [])
        self.assertEqual(tr.unconfirmed, 1)
        tr.feed(dec('8D40718158AF835AA5DF2DB378DC'), 0.2)   # clean DF17 confirms 407181
        tr.feed(dec('02E195B8167BD0'), 0.3)
        tr.feed(dec('A00015B8C26E1370A80000C5C0A1'), 0.4)
        (ac,) = tr.summary()
        self.assertEqual(ac['icao'], '407181')
        self.assertEqual((ac['df17_count'], ac['other_count']), (1, 2))
        self.assertEqual((ac['selected_altitude_ft'], ac['baro_hpa']), (34000, 1013.2))


if __name__ == '__main__':
    gr_unittest.run(qa_modes)
