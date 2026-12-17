#!/usr/bin/env bash
# Build command for MAAP registration from the repository (eli_fire/build.sh).
# Creates (or updates) the viirs_cubed conda environment on top of the base container,
# and makes sure maap-py is available so run.sh can read the Earthdata token from MAAP Secrets.
set -euo pipefail

basedir=$(dirname "$(readlink -f "$0")")

python3 -m pip install --quiet --no-cache-dir maap-py

if conda env list | grep -q "^viirs_cubed "; then
    conda env update --name viirs_cubed --file "${basedir}/MAAP_DPS/environment.yml" --prune
else
    conda env create --name viirs_cubed --file "${basedir}/MAAP_DPS/environment.yml"
fi
