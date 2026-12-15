#!/usr/bin/env bash
# Download the public ADS-B recording (CC BY 4.0) and check it byte for byte.
# Source: Costa, Paiva, Fontes, "Automatic Dependent Surveillance Broadcast (ADSB) I/Q samples
#         captured using a Software-Defined Radio (SDR)", Zenodo, DOI 10.5281/zenodo.23342598
set -euo pipefail
cd "$(dirname "$0")/.."
URL="https://zenodo.org/records/23342598/files/AWEC2026_ADSB_Data.zip?download=1"
ZIP=data/AWEC2026_ADSB_Data.zip
SHA256=407f9d8ebf6451afb7ffa12c768286235f4791fdc8e03fce8136b621108114b9   # computed on download
MD5=abd448848ef0875f2df071d8f089680d                                      # published by Zenodo
mkdir -p data
if [ ! -f "$ZIP" ]; then
  echo "Downloading 19.6 MB from Zenodo..."
  curl -fL --retry 3 -o "$ZIP.part" "$URL"
  mv "$ZIP.part" "$ZIP"
fi
echo "$SHA256  $ZIP" | sha256sum -c -
echo "$MD5  $ZIP" | md5sum -c -
python3 -I - "$ZIP" <<'PY'
import sys, zipfile, pathlib
z = zipfile.ZipFile(sys.argv[1])
for name in ("AWEC2026_ADSB_Data/raw_data/recording.bin", "AWEC2026_ADSB_Data/csv_data/positions.csv",
             "AWEC2026_ADSB_Data/csv_data/messages.csv", "AWEC2026_ADSB_Data/csv_data/aircraft.csv",
             "AWEC2026_ADSB_Data/readme.md", "AWEC2026_ADSB_Data/license.md"):
    out = pathlib.Path("data") / pathlib.Path(name).name
    out.write_bytes(z.read(name))
    print("extracted", out)
PY
ls -l data/recording.bin
