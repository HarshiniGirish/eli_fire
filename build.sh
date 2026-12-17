#!/usr/bin/env bash
# Build command for MAAP registration from the repository (eli_fire/build.sh).
# Creates (or updates) the viirs_cubed conda environment on top of the base container.
set -euo pipefail

basedir=$(dirname "$(readlink -f "$0")")

if conda env list | grep -q "^viirs_cubed "; then
    conda env update --name viirs_cubed --file "${basedir}/MAAP_DPS/environment.yml" --prune
else
    conda env create --name viirs_cubed --file "${basedir}/MAAP_DPS/environment.yml"
fi
