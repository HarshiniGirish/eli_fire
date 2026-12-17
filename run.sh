#!/usr/bin/env bash
# Run command for MAAP registration from the repository (eli_fire/run.sh).
# Processes one fire. MAAP passes the named inputs (--fire_name, --start_date,
# --end_date, --bbox, ...) through to MAAP_DPS/run_single_fire.py, which writes
# NetCDFs to output_dir and its log and status.json to ./output.
# To run a different step per fire, change the Python script called here.
set -euo pipefail

basedir=$(dirname "$(readlink -f "$0")")

mkdir -p output
export PYTHONPATH="${basedir}:${PYTHONPATH:-}"

conda run --live-stream --name viirs_cubed \
    python "${basedir}/MAAP_DPS/run_single_fire.py" "$@"
