# Estimator Automation

Use [generate_estimates.py](../generate_estimates.py) for the published estimates. It runs
the QDK resource estimator locally. From the repository root:

```pwsh
python tooling/generate_estimates.py --output-root fresh-estimates
```

Choose a directory that does not exist. Omit `--output-root` to update the repository
in place. The sweep checks every configured problem before writing results. If a project
is missing, fails to compile or cannot be estimated, the command exits nonzero and
leaves the previous estimates alone.

## Nightly artifact

The [Nightly workflow](../../.github/workflows/nightly.yml) runs the same sweep into
a new directory on the runner. Download `estimation-results` for:

- `problems/<id>/circuits/estimate.json` and `problems/archived/<id>/circuits/estimate.json`,
  including the source commit, QDK version and estimated entry expression.
- `website/data/paretoFrontiers.json` and `website/data/resourceEstimates.json`,
  built from those same estimates.

The archive does not include the historical `estimates/` directories or the separate
`--scenario cultivation` projection.

## Config-driven runs for archived problems

```pwsh
python tooling/estimator/run_estimation.py --help
python tooling/estimator/run_estimation.py --all --dry-run
```

Key CLI options:

- `--all` / `--config`: use `config/default.yaml` or a custom config. Active problems are skipped by default.
- `--problem`: limit execution to one or more problem IDs (repeatable).
- `--targets`: limit to specific estimator targets.
- `--summary-path`: write a consolidated plan/summary JSON (works with `--dry-run`).
- `--mock`: generate simulated metrics from instance metadata instead of running the estimator.

`run_estimation.py` keeps the old output layout for archived problems. By default it
refuses to write a second estimate store for active problems.

## Configuration

Default settings live in `tooling/estimator/config/default.yaml`. Each entry identifies a problem,
algorithm label, instance metadata file, estimator entry point, and target profiles.

Optional `mock_metrics` blocks can override the auto-generated metrics when running in mock mode:

```yaml
estimator_params:
  entry_point: "RunQAERiskAnalysis"
  mock_metrics:
    surface_code_generic_v1:
      logical_qubits: 14
      runtime_seconds: 120
```
