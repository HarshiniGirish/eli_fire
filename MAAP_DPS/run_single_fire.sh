#!/bin/bash
# run_single_fire.sh
# MAAP run command for the per-fire job (eli_fire/MAAP_DPS/run_single_fire.sh).
#
# MAAP passes every registered input as a named argument, e.g.
#   --fire_name Dixie --start_date 2021-06-29 --end_date 2021-11-08 --bbox "-121.6,39.8,-120.4,40.6" ...
# and they are forwarded unchanged to the Python entrypoint below.
#
# To run a different step per fire, change the Python script called here
# (and its inputs in algorithm_config_single_fire.yml).

set -e

basedir=$(dirname "$(readlink -f "$0")")
repodir=$(dirname "${basedir}")

echo "========================================================"
echo "VIIRS single-fire job — $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
echo "  args: $*"
echo "========================================================"

mkdir -p output
export PYTHONPATH="${repodir}:${PYTHONPATH}"

conda run --live-stream --name viirs_cubed \
    python "${basedir}/run_single_fire.py" "$@"

echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') Run script complete."
