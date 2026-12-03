# CrowdSense

Explainable crowd density estimation, near-term forecasting, operational risk assessment, and congestion-aware venue routing (CPU-only MVP).

See [SPEC.md](SPEC.md) for the locked architecture and [AGENTS.md](AGENTS.md) for engineering rules.

## Setup (CPU-only, Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pip install --no-deps --no-build-isolation -e backend
```

## Run tests (M0)

From the repository root:

```powershell
.\.venv\Scripts\pytest.exe -v backend\tests
```

Or from `backend\`:

```powershell
Set-Location backend
..\.venv\Scripts\pytest.exe -v
```

## Project layout

- `backend/app/schemas/venue.py`: Pydantic venue config schema (SPEC 4.1) and 3x3 grid zone generator.
- `backend/app/config.py`: Application settings and venue JSON loader.
- `configs/venue_demo.json`: Demo venue configuration (6 zones, 12-node connected graph).
- `backend/tests/`: Pytest suite.
