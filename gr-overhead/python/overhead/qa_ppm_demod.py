#!/usr/bin/env python3
#
# Copyright 2026 Dhruval Potla.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Flowgraph tests for ppm_demod on synthetic 2 MS/s bursts."""
import numpy as np
import pmt
from gnuradio import gr, gr_unittest, blocks

try:
    from gnuradio.overhead import ppm_demod
except ImportError:                      # source tree before install
    import os, sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    from overhead import ppm_demod

KLM = '8D4840D6202CC371C32CE0576098'


def burst(hexmsg, amp=1.0, half_sample=False):
    """Complex baseband of one Mode S reply at 2 MS/s (preamble + PPM bits)."""
    bits = ''.join(f'{b:08b}' for b in bytes.fromhex(hexmsg))
    x = np.zeros(16 + 2 * len(bits), dtype=np.float32)
    x[[0, 2, 7, 9]] = 1
    for i, b in enumerate(bits):
        x[16 + 2 * i + (0 if b == '1' else 1)] = 1
    if half_sample:                      # burst starts 0.3 of a sample late
        x = 0.7 * x + 0.3 * np.concatenate(([0], x[:-1]))
    return (amp * x).astype(np.complex64)


def run(signal, max_items=None, threshold_db=6.0):
    tb = gr.top_block()
    src = blocks.vector_source_c(signal.tolist(), False)
    demod = ppm_demod(2000000, threshold_db)
    dbg = blocks.message_debug()
    tb.connect(src, demod)
    tb.msg_connect(demod, 'frames', dbg, 'store')
    if max_items:
        tb.run(max_items)
    else:
        tb.run()
    out = []
    for i in range(dbg.num_messages()):
        m = dbg.get_message(i)
        out.append((pmt.symbol_to_string(pmt.dict_ref(m, pmt.intern('hex'), pmt.PMT_NIL)),
                    pmt.to_long(pmt.dict_ref(m, pmt.intern('sample'), pmt.PMT_NIL))))
    return out, demod


def noise(n, sigma, seed):
    rng = np.random.default_rng(seed)
    return (sigma * (rng.standard_normal(n) + 1j * rng.standard_normal(n))).astype(np.complex64)


class qa_ppm_demod(gr_unittest.TestCase):

    def test_single_burst(self):
        sig = noise(2000, 0.05, 1)
        sig[700:700 + 240] += burst(KLM)
        out, demod = run(sig)
        self.assertEqual(out, [(KLM, 700)])
        self.assertEqual(demod.dropped_crc, 0)

    def test_burst_across_buffer_boundary(self):
        # small work() calls: the burst is split over several calls
        sig = noise(3000, 0.05, 2)
        sig[1000:1240] += burst(KLM)
        out, _ = run(sig, max_items=64)
        self.assertEqual(out, [(KLM, 1000)])

    def test_two_bursts_back_to_back(self):
        sig = noise(4000, 0.05, 3)
        sig[500:740] += burst(KLM)
        sig[760:1000] += burst('8D485020994409940838175B284F')
        out, _ = run(sig, max_items=100)
        self.assertEqual([h for h, _ in out], [KLM, '8D485020994409940838175B284F'])

    def test_half_sample_offset(self):
        sig = noise(2000, 0.02, 4)
        sig[300:540] += burst(KLM, half_sample=True)
        out, _ = run(sig)
        self.assertEqual([h for h, _ in out], [KLM])

    def test_noise_only(self):
        # 0.1 s of pure receiver noise: no DF17 can pass the CRC, and the noise
        # floor keeps random "preambles" (unverifiable short frames) rare.
        out, demod = run(noise(200000, 1.0, 5))
        self.assertFalse(any(h.startswith('8D') for h, _ in out))
        self.assertLess(len(out), 3)

    def test_one_wrong_bit_is_repaired(self):
        bad = bytearray(bytes.fromhex(KLM))
        bad[6] ^= 0x10
        sig = noise(2000, 0.05, 7)
        sig[400:640] += burst(bad.hex().upper())
        out, demod = run(sig)
        self.assertEqual(out, [(KLM, 400)])
        self.assertEqual(demod.fixed, 1)

    def test_two_wrong_bits_are_dropped(self):
        bad = bytearray(bytes.fromhex(KLM))
        bad[6] ^= 0x10
        bad[9] ^= 0x01
        sig = noise(2000, 0.05, 6)
        sig[400:640] += burst(bad.hex().upper())
        out, demod = run(sig)
        self.assertEqual(out, [])
        self.assertGreaterEqual(demod.dropped_crc, 1)

    def test_rejects_wrong_rate(self):
        with self.assertRaises(ValueError):
            ppm_demod(2400000, 6.0)


if __name__ == '__main__':
    gr_unittest.run(qa_ppm_demod)
