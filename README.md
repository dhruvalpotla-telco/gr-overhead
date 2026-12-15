# gr-overhead

**What the plane above you is saying.** A GNU Radio out-of-tree module and flowgraph that decodes ADS-B and Mode S from a public 18-second radio recording made in Porto.

Airliners broadcast who they are, where they are, how high and how fast. They do it twice a second, unencrypted, on 1090 MHz. This is by design: it is how air traffic control and flight-tracking sites see them. A $30 USB radio can hear it.

![Track of one airliner decoded from the recording](figures/fig1_track.png)

## What one plane said in 18 seconds

Everything below was decoded from the raw I/Q samples by the code in this repository.

| Field | Value | Where it came from |
|---|---|---|
| Aircraft address | `407181` (24-bit ICAO address, UK block) | every message |
| Flight number | `EXS24NX` | Comm-B reply to ground radar, register 2,0 (inferred) |
| Altitude | 34,000 ft (pressure altitude) | ADS-B position messages + radar replies |
| Autopilot target | 34,000 ft, pressure setting 1013.2 hPa | Comm-B register 4,0 (inferred). ADS-B type 29 agrees within its coarser steps: 34,016 ft, 1013.6 hPa |
| Ground speed, track | 447 kt (828 km/h), 356° | ADS-B velocity messages |
| Climb rate | 0 ft/min | ADS-B velocity messages |
| Squawk | 4402 | ADS-B type 28 + radar replies |
| Positions | 12 fixes, 4 km of flight north | ADS-B airborne position (CPR even/odd pairs) |

Message counts: 28 ADS-B messages (22 with a clean CRC, 6 with exactly one bit repaired from the CRC), plus 100 replies to ground radar whose hidden address matches this aircraft.

## How it works

```
File Source (uint8) -> UChar to Float -> Deinterleave -> Float to Complex -> Add Const (-127.5-127.5j)
    -> [overhead] Mode S PPM Demod  --frames-->  [overhead] Mode S Decoder  --> decoded.jsonl + summary
```

The flowgraph is [`flowgraphs/adsb_from_recording.grc`](flowgraphs/adsb_from_recording.grc). The two blocks in brackets are this module's own Python blocks (`gr-overhead/`, made with `gr_modtool`):

- **Mode S PPM Demod** (`ppm_demod`, sink with a message port). Works at exactly 2 MS/s, so each 1 µs bit is two samples. It finds the 8 µs preamble (pulses at 0, 1, 3.5 and 4.5 µs), compares the two halves of every bit slot, checks the CRC-24 and publishes each frame as a PMT dict. A message that crosses two `work()` calls is kept whole. One wrong bit in an ADS-B message is repaired from the CRC syndrome, as dump1090 does by default; two wrong bits are dropped.
- **Mode S Decoder** (`modes_decoder`, message in / message out). Decodes identity, altitude, CPR position, velocity, squawk and autopilot target. It trusts an aircraft only after a clean DF17. Radar replies (DF0/4/5/20/21) hide the address inside the parity bits, so they are used only when the recovered address matches a confirmed aircraft.

![One message, bit by bit](figures/fig3_one_message.png)

*A pulse early in each 1 µs slot is a 1, a pulse late in the slot is a 0. The first 8 µs is the preamble.*

![All bursts in the recording](figures/fig2_timeline.png)

*Everything above the noise in 18 seconds. Blue marks are ADS-B messages from the confirmed plane, orange marks are its replies to ground radar. The rest are fragments from other aircraft and noise, which the decoder refuses to guess at.*

![Bit decisions](figures/fig5_bit_decisions.png)

*Pulse-position modulation has no phase constellation. This is its equivalent: each dot is one bit, placed by the energy in the first and second half of its slot. Clean bits sit far from the line.*

![Waterfall around one message](figures/fig4_waterfall.png)

## Checked against two independent references

`scripts/check_against_reference.py` writes [`results/check.md`](results/check.md):

- **The dataset's own decode.** All 10 positions published with the recording are reproduced, each within 0.00 m. Two more positions are decoded here (6.115 s and 8.245 s); the first comes from a repaired bit. A repaired message is only ever used for an aircraft that a clean message already confirmed, so a wrong repair cannot invent a plane.
- **pyModeS 3.3.0**, a widely used Mode S decoder. 136 decoded field values compared, 0 differences. pyModeS is only used in this check, never in the module.

Unit tests (`ctest`): CRC and single-bit repair, callsign, CPR global and local decoding, velocity, squawk bit order, altitude encodings, the Porto radar replies, synthetic bursts across buffer boundaries and at a fractional sample offset, noise-only input.

## Rebuild everything

```bash
./reproduce.sh
```

It downloads the 19.6 MB recording from Zenodo, checks its SHA-256 and MD5, builds and installs the module into `./build/prefix` (nothing system-wide), runs the tests, compiles the `.grc` with `grcc`, runs the flowgraph, runs the cross-check and redraws every figure. About 10 seconds after the download.

Needs GNU Radio 3.10 with development files, CMake, g++, NumPy and Matplotlib. Tested on Debian 13 with GNU Radio 3.10.12. `pip install pyModeS==3.3.0` adds the second cross-check.

To open the flowgraph in GNU Radio Companion, run `reproduce.sh` once, then:

```bash
GRC_BLOCKS_PATH=$PWD/build/prefix/share/gnuradio/grc/blocks gnuradio-companion flowgraphs/adsb_from_recording.grc
```

## Layout

```
gr-overhead/                 GNU Radio OoT module (gr_modtool layout)
  python/overhead/modes.py   Mode S library: CRC, fields, CPR, tracker (no GNU Radio needed)
  python/overhead/ppm_demod.py, modes_decoder.py   the two blocks
  python/overhead/qa_*.py    tests, run by ctest
  grc/*.block.yml            GRC block definitions
flowgraphs/                  the .grc flowgraph (Python is generated from it)
scripts/                     data download, cross-check, figures
results/                     per-aircraft summary and check report (decoded.jsonl is rebuilt, not stored)
figures/                     every figure in this README
```

## Limits, honestly

- **One aircraft.** The recording is 18 seconds from an urban rooftop antenna without an amplifier. Only one plane was heard well enough to confirm. Other bursts are visible but never pass a checksum, so they are not reported.
- **We heard about a third.** An airliner sends about 36 position messages in 18 seconds. 12 were decoded.
- **"Inferred" means inferred.** Comm-B replies do not say which register they carry. Register 2,0 and 4,0 are accepted only when every reserved bit and range check passes, and they agree with the ADS-B data here. Treat them as likely, not certain.
- **Receiver position is unknown** (the dataset does not give it), so there is no range or bearing to the plane. Porto city centre on the map is a reference point only.
- **Recorded, not live.** This is the same chain a live receiver uses, but it was never run on live air in this project.
- **What the tests don't reach.** The recording has one mid-latitude aircraft. CPR near the poles or the date line, DF18 TIS-B/ADS-R, and DF11 replies with a non-zero interrogator code are covered only by synthetic unit tests, not by real data.
- Pressure altitude only (25 ft encoding). Gillham-coded altitudes, surface positions and ADS-B v0/v1 details are not decoded.

## Next

A live receiver with an RTL-SDR, using the same blocks behind an `osmosdr` source.

## Data and licence

Recording: Conrado Guimarães da Costa, Luís Tiago Paiva, Fernando Fontes (Faculty of Engineering, University of Porto). *Automatic Dependent Surveillance Broadcast (ADSB) I/Q samples captured using a Software-Defined Radio (SDR)*, Zenodo, 2026. [doi:10.5281/zenodo.23342598](https://doi.org/10.5281/zenodo.23342598). Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It is downloaded at build time and not stored here. The figures are derived from it.

Code: GPL-3.0-or-later (the licence of GNU Radio modules made with `gr_modtool`).

Reference used for the message formats: Junzi Sun, *The 1090 MHz Riddle* (2nd edition), and ICAO Annex 10 Vol. IV.
