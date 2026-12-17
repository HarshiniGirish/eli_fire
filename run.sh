#!/usr/bin/env bash
# Run command for MAAP registration from the repository (eli_fire/run.sh).
# Processes one fire. MAAP passes the named inputs (--fire_name, --start_date,
# --end_date, --bbox, ...) through to MAAP_DPS/run_single_fire.py, which writes
# NetCDFs to output_dir and its log and status.json to ./output.
# To run a different step per fire, change the Python script called here.
#
# Earthdata auth: EARTHDATA_TOKEN comes from the environment or the MAAP secret
# named EARTHDATA_TOKEN (override with EARTHDATA_SECRET_NAME). Create it once in ADE:
#   from maap.maap import MAAP
#   MAAP().secrets.add_secret("EARTHDATA_TOKEN", "<your-earthdata-token>")
set -euo pipefail

basedir=$(dirname "$(readlink -f "$0")")

TOKEN_FILE="$(mktemp)"
chmod 600 "${TOKEN_FILE}"
trap 'rm -f "${TOKEN_FILE}"' EXIT

if ! python3 "${basedir}/resolve_earthdata_token.py" >"${TOKEN_FILE}"; then
    echo "ERROR: could not resolve EARTHDATA_TOKEN from env or MAAP Secrets." >&2
    exit 1
fi
EARTHDATA_TOKEN="$(cat "${TOKEN_FILE}")"
export EARTHDATA_TOKEN
rm -f "${TOKEN_FILE}"

mkdir -p output
export PYTHONPATH="${basedir}:${PYTHONPATH:-}"

conda run --live-stream --name viirs_cubed \
    python "${basedir}/MAAP_DPS/run_single_fire.py" "$@"
