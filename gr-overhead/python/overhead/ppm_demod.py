#!/usr/bin/env python3
#
# Copyright 2026 Dhruval Potla.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Mode S / ADS-B pulse-position demodulator for 2 MS/s complex baseband.

A Mode S reply is an 8 us preamble (pulses at 0, 1.0, 3.5 and 4.5 us) followed
by 56 or 112 bits at 1 Mbit/s. Each bit is 1 us long and is sent as a pulse in
its first half (bit 1) or its second half (bit 0). At 2 MS/s that is exactly
two samples per bit, so a bit is simply "is sample 2k brighter than 2k+1".
"""
import numpy as np
import pmt
from gnuradio import gr

from . import modes

PULSES = np.array([0, 2, 7, 9])                    # preamble pulse samples
# Samples 1, 3, 8 and 10 sit right after a pulse. When a burst starts between
# two samples, the pulse spills into them, so they are not used as 'quiet'.
QUIET = np.array([4, 5, 6, 11, 12, 13, 14, 15])
SPAN = 16 + 2 * 112                                # preamble + longest message
KEEP_DF = {0, 4, 5, 11, 16, 17, 18, 20, 21}


def find_preambles(mag, threshold, floor=0.0):
    """Indices where a Mode S preamble could start (vectorised).

    A candidate needs all four pulses above `threshold` x the local quiet level
    (mean of the quiet samples, but never below the receiver noise `floor`),
    and every pulse above every quiet sample."""
    n = len(mag) - SPAN
    if n <= 0:
        return np.empty(0, dtype=np.int64)
    p = np.stack([mag[o:o + n] for o in PULSES])
    q = np.stack([mag[o:o + n] for o in QUIET])
    pmin = p.min(axis=0)
    ok = (pmin > threshold * np.maximum(q.mean(axis=0), floor)) & (pmin > q.max(axis=0))
    return np.flatnonzero(ok)


def slice_bits(mag, start, nbits=112):
    """Hard PPM decisions for `nbits` after a preamble at `start` -> bytes."""
    seg = mag[start + 16:start + 16 + 2 * nbits]
    bits = (seg[0::2] > seg[1::2]).astype(np.uint8)
    return np.packbits(bits).tobytes()


def demod_at(mag, start):
    """Try the preamble at `start` and one sample later (the burst can sit
    between two samples). Prefer a variant whose CRC is clean."""
    variants = []
    for s in (start, start + 1):
        if s + SPAN > len(mag):
            continue
        data = slice_bits(mag, s)
        d = modes.df(data)
        if modes.msg_len_bits(d) == 56:
            data = data[:7]
        variants.append((s, data, d, modes.crc24_residual(data), None))
    for v in variants:
        if (v[2] in (17, 18) and v[3] == 0) or (v[2] == 11 and modes.df11_ic(v[1]) < 80):
            return v
    for v in variants:                   # one wrong bit in an ADS-B message?
        if v[2] in (17, 18):
            fixed, bit = modes.fix_single_bit(v[1])
            if fixed is not None:
                return (v[0], fixed, v[2], 0, bit)
    return variants[0] if variants else None


class ppm_demod(gr.sync_block):
    """Find Mode S bursts and publish them as PMT dicts on port 'frames'."""

    def __init__(self, samp_rate=2000000, threshold_db=6.0):
        if int(round(samp_rate)) != 2000000:
            raise ValueError('ppm_demod needs exactly 2 MS/s (two samples per bit)')
        gr.sync_block.__init__(self, name='ppm_demod',
                               in_sig=[np.complex64], out_sig=None)
        self.samp_rate = 2000000.0
        self.threshold = 10.0 ** (float(threshold_db) / 20.0)   # amplitude ratio
        self.message_port_register_out(pmt.intern('frames'))
        self._buf = np.empty(0, dtype=np.float32)
        self._buf_start = 0        # absolute sample index of self._buf[0]
        self._next = 0             # absolute index where scanning resumes
        self.noise_floor = None    # slow estimate of the median |x| (no bursts)
        self.preambles = 0
        self.published = 0
        self.dropped_crc = 0
        self.fixed = 0

    def _publish(self, sample, data, d, residual, mag, start, fixed_bit=None):
        if d not in KEEP_DF:
            return False
        if d in (17, 18) and residual != 0:
            self.dropped_crc += 1
            return False
        signal = float(mag[start + PULSES].mean())
        noise = float(mag[start + QUIET].mean())
        msg = pmt.make_dict()
        for key, val in (('sample', pmt.from_long(int(sample))),
                         ('time_s', pmt.from_double(sample / self.samp_rate)),
                         ('hex', pmt.intern(data.hex().upper())),
                         ('df', pmt.from_long(int(d))),
                         ('crc_residual', pmt.from_long(int(residual))),
                         ('signal', pmt.from_double(signal)),
                         ('noise', pmt.from_double(noise)),
                         ('fixed_bit', pmt.from_long(-1 if fixed_bit is None else int(fixed_bit)))):
            msg = pmt.dict_add(msg, pmt.intern(key), val)
        self.message_port_pub(pmt.intern('frames'), msg)
        self.published += 1
        return True

    def work(self, input_items, output_items):
        mag = np.abs(input_items[0]).astype(np.float32)
        # Bursts fill well under 1 % of the air time, so the median of |x| is the
        # receiver noise. Smooth it across calls so one busy buffer can't move it.
        med = float(np.median(mag)) if len(mag) else 0.0
        if self.noise_floor is None:
            self.noise_floor = med
        else:
            w = min(len(mag) / 200000.0, 1.0)
            self.noise_floor += w * (med - self.noise_floor)
        self._buf = np.concatenate((self._buf, mag))
        lo = max(self._next - self._buf_start, 0)
        cands = find_preambles(self._buf[lo:], self.threshold, self.noise_floor) + lo
        pos = lo
        for c in cands:
            if c < pos:                      # inside a message already decoded
                continue
            self.preambles += 1
            v = demod_at(self._buf, int(c))
            if v is None:
                continue
            s, data, d, residual, fixed_bit = v
            if fixed_bit is not None:
                self.fixed += 1
            published = self._publish(self._buf_start + s, data, d, residual, self._buf, s, fixed_bit)
            verified = (d in (17, 18) and residual == 0) or (d == 11 and modes.df11_ic(data) < 80)
            if published and verified:
                pos = s + 16 + 2 * len(data) * 8   # skip past a checked message
            else:
                # Unverifiable (DF0/4/5/16/20/21) or rejected: it may be noise,
                # so keep looking from the next sample instead of skipping.
                pos = int(c) + 1
        # Everything before len-SPAN has been examined; keep the rest.
        scanned = max(len(self._buf) - SPAN, 0)
        self._next = self._buf_start + max(pos, scanned)
        keep_from = min(scanned, max(pos, scanned))
        self._buf = self._buf[keep_from:].copy()
        self._buf_start += keep_from
        return len(input_items[0])
