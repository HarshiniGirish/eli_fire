#!/usr/bin/env python
# coding: utf-8
"""
submit_fire_jobs.py

Run from a MAAP Hub workspace to process each fire as its own MAAP job,
instead of looping over every fire inside a single job.

  submit : reads the perimeters parquet and submits one viirs_single_fire job
           per fire (same date window and skip logic as run_batch_preprocessing.py).
           Job IDs are recorded in a jobs CSV.
  update : checks the status of every job in the jobs CSV and writes the
           results back to the parquet's state columns (has_run, has_error,
           output_dir_path, last_run_timestamp). Only this command writes the
           parquet, so parallel jobs never race on it.

Usage
-----
# Preview which fires would be submitted
python submit_fire_jobs.py submit --process_id 42 --dry_run

# Submit the first 5 fires that have not run yet
python submit_fire_jobs.py submit --process_id 42 --limit 5

# Later: record finished jobs in the parquet (rerun until all are done)
python submit_fire_jobs.py update
"""

import argparse
import datetime as dt
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_batch_preprocessing import (
    PARQUET_PATH,
    WINDOW_DAYS,
    build_output_dir_path,
    load_parquet,
    make_fire_name,
    save_parquet,
)

DEFAULT_OUTPUT_DIR = 's3://maap-ops-workspace/shared/gsfc_landslides/L1_VIIRS_Swath_Outputs'
DEFAULT_JOBS_FILE = 'viirs_fire_jobs.csv'
FINISHED_STATUSES = {'successful', 'failed', 'dismissed', 'deduped'}
JOB_COLUMNS = ['fire_index', 'fire_name', 'job_id', 'submitted', 'status', 'output_dir_path']


def fire_job_inputs(row, args) -> dict:
    """Build one fire's job inputs from its parquet row."""
    fire_name = make_fire_name(row['poly_IncidentName'])
    start = (row['parsed_discovery_time'] - pd.Timedelta(days=WINDOW_DAYS)).strftime('%Y-%m-%d')
    end = (row['parsed_containment_time'] + pd.Timedelta(days=WINDOW_DAYS)).strftime('%Y-%m-%d')
    return {
        'fire_name': fire_name,
        'start_date': start,
        'end_date': end,
        'bbox': str(row['bbox']).replace(' ', ''),
        'output_dir': args.output_dir,
        'sensors': args.sensors,
        'overwrite': str(args.overwrite).lower(),
        'n_timesteps': str(args.n_timesteps),
        'make_plots': str(args.make_plots).lower(),
        'no_spatial_test': str(args.no_spatial_test).lower(),
    }


def load_jobs(path: str) -> pd.DataFrame:
    if os.path.exists(path):
        return pd.read_csv(path, dtype={'job_id': str, 'status': str})
    return pd.DataFrame(columns=JOB_COLUMNS)


def save_jobs(jobs: pd.DataFrame, path: str) -> None:
    jobs.to_csv(path, index=False)


def pending_fire_indexes(jobs: pd.DataFrame) -> set:
    """Fires that already have a job queued, running or succeeded."""
    active = jobs[~jobs['status'].isin(['failed', 'dismissed'])]
    return set(active['fire_index'].astype(int))


def select_fires(df, jobs, args):
    wanted = None
    if args.fires:
        wanted = {name.strip() for name in args.fires.split(',') if name.strip()}
    already_submitted = pending_fire_indexes(jobs)

    selected = []
    for idx, row in df.iterrows():
        fire_name = make_fire_name(row['poly_IncidentName'])
        if wanted is not None and fire_name not in wanted:
            continue
        if row['has_run'] and not args.overwrite:
            continue
        if idx in already_submitted and not args.overwrite:
            continue
        selected.append((idx, row))
        if args.limit and len(selected) >= args.limit:
            break
    return selected


def submit(args, maap=None):
    df = load_parquet(args.parquet)
    jobs = load_jobs(args.jobs_file)
    selected = select_fires(df, jobs, args)
    print(f"{len(df)} fires in {args.parquet}; {len(selected)} selected for submission.")

    if maap is None and not args.dry_run:
        from maap.maap import MAAP
        maap = MAAP()

    new_rows = []
    for idx, row in selected:
        inputs = fire_job_inputs(row, args)
        label = f"[{idx}] {inputs['fire_name']}  {inputs['start_date']} -> {inputs['end_date']}  bbox={inputs['bbox']}"
        if args.dry_run:
            print(f"DRY RUN {label}")
            continue

        response = maap.submit_job(
            process_id=args.process_id,
            inputs=inputs,
            queue=args.queue,
            tag=f"viirs_{inputs['fire_name']}"[:64],
        )
        if response.status_code != 202:
            print(f"FAILED  {label}: {response.status_code} {response.text}")
            continue
        job_id = response.json()['jobID']
        print(f"SUBMIT  {label}  job={job_id}")
        new_rows.append({
            'fire_index': idx,
            'fire_name': inputs['fire_name'],
            'job_id': job_id,
            'submitted': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
            'status': 'accepted',
            'output_dir_path': build_output_dir_path(args.output_dir, inputs['fire_name']),
        })

    if new_rows:
        jobs = pd.concat([jobs, pd.DataFrame(new_rows)], ignore_index=True)
        save_jobs(jobs, args.jobs_file)
        print(f"Recorded {len(new_rows)} job(s) in {args.jobs_file}")


def update(args, maap=None):
    jobs = load_jobs(args.jobs_file)
    if jobs.empty:
        print(f"No jobs recorded in {args.jobs_file}")
        return

    if maap is None:
        from maap.maap import MAAP
        maap = MAAP()

    df = load_parquet(args.parquet)
    changed = False
    for i, job in jobs.iterrows():
        if job['status'] in FINISHED_STATUSES:
            continue
        response = maap.get_job_status(job['job_id'])
        if response.status_code != 200:
            print(f"[{job['fire_index']}] {job['fire_name']}: could not get status ({response.status_code})")
            continue
        job_status = response.json().get('status')
        jobs.at[i, 'status'] = job_status
        print(f"[{job['fire_index']}] {job['fire_name']}: {job_status}")

        if job_status not in ('successful', 'failed'):
            continue
        idx = int(job['fire_index'])
        if idx not in df.index or make_fire_name(df.at[idx, 'poly_IncidentName']) != job['fire_name']:
            print(f"  ! row {idx} in the parquet is no longer {job['fire_name']}; not updated")
            continue
        succeeded = job_status == 'successful'
        df.at[idx, 'has_run'] = succeeded
        df.at[idx, 'has_error'] = not succeeded
        if succeeded:
            df.at[idx, 'output_dir_path'] = job['output_dir_path']
        df.at[idx, 'last_run_timestamp'] = dt.datetime.now().isoformat(timespec='seconds')
        changed = True

    save_jobs(jobs, args.jobs_file)
    if changed:
        save_parquet(df, args.parquet)
        print(f"Updated {args.parquet}")
    print(jobs['status'].value_counts().to_string())


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Submit and track one MAAP job per fire.")
    parser.add_argument('--parquet', default=PARQUET_PATH, help='Fire perimeters parquet (local or S3)')
    parser.add_argument('--jobs_file', default=DEFAULT_JOBS_FILE, help='CSV that records submitted job IDs')
    sub = parser.add_subparsers(dest='command', required=True)

    s = sub.add_parser('submit', help='Submit one job per fire')
    s.add_argument('--process_id', required=True, help='OGC process ID of viirs_single_fire (see maap.list_algorithms())')
    s.add_argument('--queue', default='maap-dps-worker-32gb')
    s.add_argument('--output_dir', default=DEFAULT_OUTPUT_DIR)
    s.add_argument('--sensors', default='["SNPP", "NOAA20", "NOAA21"]')
    s.add_argument('--n_timesteps', type=int, default=-1)
    s.add_argument('--overwrite', action='store_true', help='Resubmit fires that already ran or have a job')
    s.add_argument('--make_plots', action='store_true')
    s.add_argument('--no_spatial_test', action='store_true')
    s.add_argument('--fires', help='Comma-separated fire names to submit (default: all eligible)')
    s.add_argument('--limit', type=int, default=0, help='Submit at most this many fires')
    s.add_argument('--dry_run', action='store_true', help='List the fires and inputs without submitting')

    sub.add_parser('update', help='Check job statuses and write results to the parquet')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.command == 'submit':
        submit(args)
    else:
        update(args)


if __name__ == '__main__':
    main()
