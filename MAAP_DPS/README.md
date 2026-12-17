# MAAP_DPS

Two ways to run VIIRS swath preprocessing (Step 1) on MAAP:

| Files | What it does |
| --- | --- |
| `run_viirs_batch.sh`, `run_batch_preprocessing.py`, `algorithm_config.yml` | One job that loops over every fire in the perimeters parquet. |
| `../run.sh`, `../build.sh`, `run_single_fire.py`, `algorithm_config_single_fire.yml`, `submit_fire_jobs.py` | One job **per fire**, submitted and tracked from a MAAP Hub workspace. |

Both use the `viirs_cubed` conda env from `environment.yml` and write NetCDFs to
`{output_dir}/{fire_name}_Gridded_VIIRS/Data/Step1_Compiled_Swaths/`.

## One job per fire

### 0. Save your Earthdata token as a MAAP secret (once)

Jobs don't see your workspace `~/.netrc`, so `run.sh` reads an Earthdata token from
MAAP Secrets and passes it to the job as `EARTHDATA_TOKEN`. Generate a token at
https://urs.earthdata.nasa.gov (Generate Token), then in a workspace notebook:

```python
from maap.maap import MAAP
MAAP().secrets.add_secret("EARTHDATA_TOKEN", "<your-earthdata-token>")
```

### 1. Register the algorithm (once)

In MAAP Hub, open **Register Algorithm** and fill it in from `algorithm_config_single_fire.yml`:

| Field | Value |
| --- | --- |
| Algorithm name | `viirs_single_fire` |
| Version | `main` |
| Repository URL | `https://github.com/HarshiniGirish/eli_fire.git` |
| Run command | `eli_fire/run.sh` |
| Build command | `eli_fire/build.sh` |
| Base container | `maap_base` |
| RAM / cores | 32 GB / 4 |
| Inputs (all `string`) | `fire_name`, `start_date`, `end_date`, `bbox` (required); `output_dir`, `sensors`, `overwrite`, `n_timesteps`, `make_plots`, `no_spatial_test` (optional, defaults in the config) |

Then look up its process ID:

```python
from maap.maap import MAAP
maap = MAAP()
[p for p in maap.list_algorithms().json()["processes"] if p["id"].startswith("viirs_single_fire")]
```

### 2. Submit one job per fire

From a terminal or notebook in the workspace (in an environment with geopandas, pyarrow, s3fs and maap-py):

```bash
cd eli_fire/MAAP_DPS
python submit_fire_jobs.py submit --process_id <ID> --dry_run    # preview fires and inputs
python submit_fire_jobs.py submit --process_id <ID> --limit 5    # start small
python submit_fire_jobs.py submit --process_id <ID>              # all remaining fires
```

Each fire gets the same ±14-day window and bbox as the batch loop, and the job tag
`viirs_<fire_name>`. Fires with `has_run=True`, or with a job already queued or
running, are skipped unless you pass `--overwrite`. Use `--fires Dixie,Caldor_Fire`
to submit specific fires. Job IDs are saved in `viirs_fire_jobs.csv`.

### 3. Record results in the parquet

```bash
python submit_fire_jobs.py update
```

This checks every job in `viirs_fire_jobs.csv` and writes `has_run`, `has_error`,
`output_dir_path` and `last_run_timestamp` back to the parquet. Jobs never write the
parquet themselves, so they can run in parallel safely. Rerun `update` until all jobs
are finished; failed fires become eligible for `submit` again.

Each job also keeps its processing log and a `status.json` in its MAAP output folder.

## Running a different step per fire

`run.sh` (repo root) forwards the job inputs to `run_single_fire.py`. To apply a
different function per fire, point the shell script at another script (for example
one that calls `workflows.process_single_fire`). If the inputs stay the same, push
the change and re-register the same version; if you add or rename inputs, update
`algorithm_config_single_fire.yml`, the `inputs` built in `submit_fire_jobs.py`,
and register it again.
