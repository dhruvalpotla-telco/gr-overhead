#!/usr/bin/env python3
#
# Copyright 2026 Dhruval Potla.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Tests for the message-only modes_decoder block."""
import json
import os
import tempfile

import pmt
from gnuradio import gr_unittest

try:
    from gnuradio.overhead import modes_decoder
except ImportError:
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    from overhead import modes_decoder


def frame(hexmsg, sample):
    d = pmt.make_dict()
    for k, v in (('sample', pmt.from_long(sample)), ('time_s', pmt.from_double(sample / 2e6)),
                 ('hex', pmt.intern(hexmsg)), ('df', pmt.from_long(int(hexmsg[:2], 16) >> 3))):
        d = pmt.dict_add(d, pmt.intern(k), v)
    return d


class qa_modes_decoder(gr_unittest.TestCase):

    def test_json_lines_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'decoded.jsonl')
            dec = modes_decoder(path)
            dec._handle(frame('8D4840D6202CC371C32CE0576098', 10))      # identification
            dec._handle(frame('8D40621D58C382D690C8AC2863A7', 4000))    # even position
            dec._handle(frame('8D40621D58C386435CC412692AD6', 2000))    # odd (older)
            dec._handle(frame('02E195B8167BD0', 6000))                  # unconfirmed parity frame
            dec.stop()
            dec.stop()                                                  # second stop is harmless
            rows = [json.loads(line) for line in open(path, encoding='utf-8')]
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0]['callsign'], 'KLM1023')
            self.assertEqual(rows[0]['icao'], '4840D6')
            self.assertAlmostEqual(rows[2]['lat'], 52.2572, places=3)
            summary = json.load(open(path + '.summary.json', encoding='utf-8'))
            self.assertEqual(sorted(a['icao'] for a in summary['aircraft']), ['40621D', '4840D6'])
            self.assertEqual(summary['unconfirmed_frames'], 1)
            self.assertEqual(len(summary['positions']), 2)   # the even report is back-filled


if __name__ == '__main__':
    gr_unittest.run(qa_modes_decoder)
