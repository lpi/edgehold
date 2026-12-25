"""Which metrics survive on which sensor (CRITERIA.md section 6). Known motion > sensor model > estimator > error, coverage, null test. Write-up: docs/streams/b1-grades.md.

    python -m edgehold.validate.grades.sim_runs OUT      motion of the physics skier (cloud)
    python -m edgehold.validate.grades.run grades|sweeps OUT.jsonl      the batches (cloud)
    python -m edgehold.validate.grades.real              real recordings, thinned
    python -m edgehold.validate.grades.report            tables and plots into validation/grades"""
import os

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):  # must come before numpy: many processes with 16 threads each stand in each other's way
    os.environ.setdefault(_k, "1")
