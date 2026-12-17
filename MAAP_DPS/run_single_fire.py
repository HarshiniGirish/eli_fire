#!/usr/bin/env python
# coding: utf-8
"""
run_single_fire.py

Runs VIIRS swath preprocessing (Step 1) for ONE fire. This is the entrypoint
of the per-fire MAAP job: submit_fire_jobs.py submits one job per fire and
passes that fire's name, date window and bounding box as named inputs.

Unlike run_batch_preprocessing.py, this script never writes the shared
perimeters parquet, so many fire jobs can run in parallel safely. Job state
is recorded in output/status.json, and submit_fire_jobs.py update writes it
back to the parquet afterwards.

Usage
-----
python run_single_fire.py \
    --fire_name Dixie \
    --start_date 2021-06-29 --end_date 2021-11-08 \
    --bbox "-121.6,39.8,-120.4,40.6" \
    --output_dir s3://maap-ops-workspace/shared/gsfc_landslides/L1_VIIRS_Swath_Outputs
"""

import argparse
import ast
import datetime as dt
import glob
import json
import os
import shutil
import sys
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

OUTPUT_DIR = 'output'


def str_to_bool(value) -> bool:
    text = str(value).strip().lower()
    if text in ('true', '1', 'yes'):
        return True
    if text in ('false', '0', 'no', ''):
        return False
    raise argparse.ArgumentTypeError(f"Expected true or false, got {value!r}")


def parse_bbox(bbox_str: str) -> list:
    """Parse 'minx,miny,maxx,maxy' into a list of four floats."""
    values = [float(x) for x in str(bbox_str).replace(' ', '').split(',')]
    if len(values) != 4:
        raise argparse.ArgumentTypeError(f"bbox needs 4 comma-separated numbers, got {bbox_str!r}")
    return values


def parse_date(value: str) -> str:
    return dt.date.fromisoformat(str(value).strip()).isoformat()


def build_output_dir_path(output_dir: str, fire_name: str) -> str:
    base = output_dir if output_dir.startswith("s3://") else os.path.abspath(output_dir)
    return "/".join([base.rstrip("/"), f"{fire_name}_Gridded_VIIRS", "Data", "Step1_Compiled_Swaths"])


def join_option_values(argv):
    """Turn '--bbox -121.6,39.8,...' into '--bbox=-121.6,39.8,...'.

    MAAP passes each input as '--name value'; argparse would otherwise read a
    value starting with '-' (western longitudes) as a new option.
    """
    joined, i = [], 0
    while i < len(argv):
        token = argv[i]
        if token.startswith('--') and '=' not in token and i + 1 < len(argv) and not argv[i + 1].startswith('--'):
            joined.append(f"{token}={argv[i + 1]}")
            i += 2
        else:
            joined.append(token)
            i += 1
    return joined


def parse_args(argv=None):
    argv = join_option_values(sys.argv[1:] if argv is None else list(argv))
    parser = argparse.ArgumentParser(description="VIIRS swath preprocessing (Step 1) for a single fire.")
    parser.add_argument('--fire_name', required=True, help='Filesystem-safe fire name, e.g. Dixie')
    parser.add_argument('--start_date', required=True, type=parse_date, help='YYYY-MM-DD')
    parser.add_argument('--end_date', required=True, type=parse_date, help='YYYY-MM-DD')
    parser.add_argument('--bbox', required=True, type=parse_bbox, help="'minx,miny,maxx,maxy'")
    parser.add_argument('--output_dir', default='VIIRS-cubed-outputs',
                        help='Base output directory (local path or S3 URI).')
    parser.add_argument('--sensors', default='["SNPP", "NOAA20", "NOAA21"]',
                        help='JSON list of sensors, e.g. \'["SNPP", "NOAA20"]\'')
    parser.add_argument('--overwrite', type=str_to_bool, default=False)
    parser.add_argument('--n_timesteps', type=int, default=-1, help='-1 processes all timesteps')
    parser.add_argument('--make_plots', type=str_to_bool, default=False)
    parser.add_argument('--no_spatial_test', type=str_to_bool, default=False)
    parser.add_argument('--pix_lut_path', default=None)
    args = parser.parse_args(argv)
    if args.end_date < args.start_date:
        parser.error('--end_date cannot be before --start_date')
    args.sensors = ast.literal_eval(args.sensors)
    if args.pix_lut_path in ('', 'None', 'none'):
        args.pix_lut_path = None
    return args


def collect_logs(fire_name: str) -> None:
    """Copy process_swaths' local logs into output/ so MAAP keeps them with the job."""
    for log_path in glob.glob(os.path.join(f"{fire_name}_Gridded_VIIRS", "Logs", "*")):
        shutil.copy2(log_path, OUTPUT_DIR)


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    status = {
        'fire_name': args.fire_name,
        'start_date': args.start_date,
        'end_date': args.end_date,
        'bbox': args.bbox,
        'output_dir_path': build_output_dir_path(args.output_dir, args.fire_name),
        'started': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
    }
    print(json.dumps(status, indent=2), flush=True)

    from swath_preprocessing import process_swaths

    try:
        process_swaths(
            fire_name=args.fire_name,
            start=args.start_date,
            end=args.end_date,
            bbox=args.bbox,
            n_timesteps=args.n_timesteps,
            pix_lut_path=args.pix_lut_path,
            sensors=args.sensors,
            make_plots=args.make_plots,
            save_data=True,
            overwrite=args.overwrite,
            run_spatial_test=not args.no_spatial_test,
            output_dir=args.output_dir,
        )
        status['has_error'] = False
    except Exception as e:
        status['has_error'] = True
        status['error'] = f"{type(e).__name__}: {e}"
        traceback.print_exc()
    finally:
        status['finished'] = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')
        collect_logs(args.fire_name)
        with open(os.path.join(OUTPUT_DIR, 'status.json'), 'w') as f:
            json.dump(status, f, indent=2)

    if status['has_error']:
        sys.exit(1)


if __name__ == '__main__':
    main()
