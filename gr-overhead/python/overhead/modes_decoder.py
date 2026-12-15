#
# Copyright 2026 Dhruval Potla.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Message-only Mode S frame decoder GNU Radio block."""
import json
import pmt
from gnuradio import gr
from . import modes


def _to_python(value):
    if pmt.is_integer(value): return pmt.to_long(value)
    if pmt.is_real(value): return pmt.to_double(value)
    if pmt.is_symbol(value): return pmt.symbol_to_string(value)
    if pmt.is_null(value): return None
    return pmt.to_python(value)


def _pmt(value):
    if value is None: return pmt.PMT_NIL
    if isinstance(value, bool): return pmt.from_bool(value)
    if isinstance(value, int): return pmt.from_long(value)
    if isinstance(value, float): return pmt.from_double(value)
    if isinstance(value, str): return pmt.intern(value)
    if isinstance(value, dict):
        result = pmt.make_dict()
        for key, item in value.items(): result = pmt.dict_add(result, pmt.intern(key), _pmt(item))
        return result
    return pmt.PMT_NIL


class modes_decoder(gr.basic_block):
    def __init__(self, out_path=''):
        gr.basic_block.__init__(self, name='modes_decoder', in_sig=[], out_sig=[])
        self.message_port_register_in(pmt.intern('frames')); self.message_port_register_out(pmt.intern('decoded'))
        self.set_msg_handler(pmt.intern('frames'), self._handle)
        self.tracker = modes.Tracker(); self.out_path = out_path
        self._file = open(out_path, 'w', encoding='utf-8') if out_path else None

    def _handle(self, frame):
        raw = {}
        for key in ('sample', 'time_s', 'hex', 'df', 'crc_residual', 'signal', 'noise', 'fixed_bit'):
            value = pmt.dict_ref(frame, pmt.intern(key), pmt.PMT_NIL)
            if not pmt.is_null(value): raw[key] = _to_python(value)
        try: decoded = modes.decode(bytes.fromhex(raw['hex']), raw.get('time_s'))
        except (KeyError, ValueError): return
        self.tracker.feed(decoded, raw.get('time_s'), raw.get('fixed_bit'))
        record = dict(raw); record.update({k: v for k, v in decoded.items() if not k.startswith('_')})
        if record.get('icao') is not None: record['icao'] = '%06X' % record['icao']
        if self._file: self._file.write(json.dumps(record, sort_keys=True) + '\n')
        result = pmt.make_dict()
        for key, value in record.items(): result = pmt.dict_add(result, pmt.intern(key), _pmt(value))
        self.message_port_pub(pmt.intern('decoded'), result)

    def stop(self):
        if self._file:
            self._file.flush(); self._file.close(); self._file = None
            with open(self.out_path + '.summary.json', 'w', encoding='utf-8') as summary:
                json.dump({'aircraft': self.tracker.summary(),
                           'positions': self.tracker.positions,
                           'unconfirmed_frames': self.tracker.unconfirmed}, summary, sort_keys=True, indent=1)
        return True
