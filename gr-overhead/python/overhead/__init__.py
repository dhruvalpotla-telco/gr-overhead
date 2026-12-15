#
# Copyright 2008,2009 Free Software Foundation, Inc.
#
# SPDX-License-Identifier: GPL-3.0-or-later
#

# The presence of this file turns this directory into a Python package

'''
gr-overhead: Mode S / ADS-B (1090 MHz) blocks.

ppm_demod      2 MS/s pulse-position demodulator -> frames (PMT dicts)
modes_decoder  frames -> decoded fields, per-aircraft tracker, JSON lines
modes          the pure-Python Mode S library both blocks use
'''
import os

# import pybind11 generated symbols into the overhead namespace
try:
    # this might fail if the module is python-only
    from .overhead_python import *
except ModuleNotFoundError:
    pass

# import any pure python here
from . import modes
from .ppm_demod import ppm_demod
from .modes_decoder import modes_decoder
#
