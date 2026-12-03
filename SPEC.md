# CrowdSense: SPEC v1.0 (locked)

This file is the source of truth. If code and SPEC disagree, SPEC wins. Change SPEC only via an explicit "SPEC CHANGE" note from the human lead.

## 1. Scope: approved objectives (do not alter)

| ID | Objective | Module |
|----|-----------|--------|
| O1 | Estimate crowd counts from uploaded images using computer vision | M3 Vision |
| O2 | Configurable zones, zone-wise crowd distribution | M3 Vision + M0 config |
| O3 | Timestamped observations, trend analysis, near-future occupancy forecast where history suffices | M4 Forecast |
| O4 | Venue graph: paths, junctions, gates, destinations | M2 Routing |
| O5 | Candidate routes that avoid known/forecast bottlenecks and respect access restrictions | M2 Routing |
| O6 | Dashboard with risk indicators, recommendations, supporting reasons | M1 Risk + M6 Frontend |
| O7 | Persistent records of observations and predictions for review/evaluation | M5 DB + API |

Defensible claim: near-term crowd forecasting and an explainable operational crowd-risk indicator with human-approved recommendations. NOT stampede prediction. No face recognition. No live CCTV in MVP. All recommendations require operator approval.

## 2. Locked decisions

| Decision | Choice | Reason |
|---|---|---|
| Backend | Single FastAPI (Python 3.11) service | One language, no integration tax. Node/Express dropped |
| Database | SQLite via SQLModel (Postgres-compatible) | Zero setup, enough for scale. Mongo dropped |
| Frontend | React + Vite + TypeScript, Recharts, plain SVG for venue map | No map tiles or heavy libraries |
| Counting | Pluggable `Counter` interface; backends: P2PNet (default candidate), YOLOv8 + SAHI, CLIP-EBC (ViT-B/ResNet50). Default chosen by bake-off in M3 | Dense scenes break box detectors; CPU-only |
| Tracking (ByteTrack) | Out of MVP | Not required by any objective; costs CPU |
| Forecast models | Persistence, Ridge/Linear, RandomForest, XGBoost. LSTM out | Enough comparison, cheap on CPU |
| Risk | Fruin LoS bands + safety overrides + forecast escalation. No arbitrary weights | Defensible, citable |
| Routing | NetworkX; Yen k-shortest paths on congestion-penalised cost | Satisfies O4/O5 |
| Venue graph | Hand-authored JSON (canonical format). OSMnx import = optional later converter | OSM coverage of venues unverified |
| n8n, simulation, anomaly detection, event replay | Out of MVP (future work) | Deferred by team |
| Hardware | CPU-only laptop. Vision runs as an offline/batch job; results cached to DB | No GPU |
| Memory budget | Vision/ingestion jobs must stay under ~3 GB peak RAM (8 GB laptop). Batch size 1, streamed video, optional downscale (max long side 1280), no ViT-L | |
| Data loading | Chunked/usecols/dtype-explicit loading; never read the Melbourne 2009-2022 archive; cache sampled JPEG frames only | |
| Environment | Native Windows, Python 3.11 venv, no WSL2 | |

## 3. Repository layout

```
crowdsense/
  SPEC.md  AGENTS.md  README.md
  backend/
    pyproject.toml (or requirements.txt, pinned, CPU torch)
    app/
      main.py
      config.py
      db/            # models.py, session.py, crud.py
      schemas/       # pydantic request/response models
      api/           # routers: venues, observations, forecast, risk, routes, recommendations, evaluation
      vision/        # counter_base.py, p2pnet.py, yolo_sahi.py, clipebc.py, zones.py, calibration.py
      forecast/      # datasets.py, features.py, models.py, train.py, evaluate.py, infer.py
      risk/          # bands.py, engine.py, recommendations.py
      routing/       # graph.py, router.py, speeds.py
    tests/           # pytest, mirrors app/
  frontend/          # React app
  configs/           # venue_demo.json, scenarios/*.json
  scripts/           # download_data.py, ingest_video.py, eval_counting.py, train_forecast.py
  data/              # gitignored: raw datasets, frames, parquet cache
  models_weights/    # gitignored: downloaded weights
  docs/              # evaluation outputs, figures, licences.md
```

## 4. Data contracts

### 4.1 Venue config (`configs/venue_demo.json`), validated by pydantic

```json
{
  "venue_id": "demo_venue",
  "design_density_pm2": 1.08,
  "cameras": [{"id": "camA", "source": "mot20-05", "frame_size": [1654, 1080], "step_seconds": 1.0}],
  "zones": [{
    "id": "z1", "name": "Main plaza", "camera_id": "camA",
    "polygon_px": [[0,0],[800,0],[800,1080],[0,1080]],
    "area_m2": 120.0,
    "map_polygon": [[0,0],[40,0],[40,30],[0,30]]
  }],
  "nodes": [{"id": "g1", "type": "gate", "label": "Gate 1", "x": 0, "y": 15}],
  "edges": [{
    "id": "e1", "u": "g1", "v": "j1", "length_m": 40, "width_m": 4.0,
    "kind": "corridor", "zone_id": "z1", "one_way": false,
    "access": ["public", "staff", "accessible"], "closed": false, "note": ""
  }]
}
```

Rules: node types `gate | junction | destination`. Edge kinds `corridor | door | stairs_up | stairs_down`. `zone_id` may be null (no congestion penalty). A 3x3 grid helper must be able to generate zones for a camera. Capacity of a zone: `C = area_m2 * design_density_pm2`.

### 4.2 Database tables

- `venues(id, config_json, created_at)`
- `observations(id, venue_id, zone_id, ts, count, source[image|video|dataset_gt], camera_id, backend, frame_ref)`
- `predictions(id, venue_id, zone_id, made_at, target_ts, horizon_steps, horizon_seconds, pred_count, lo, hi, model_name, feature_set)`
- `risk_assessments(id, venue_id, zone_id, ts, density_now, density_forecast, level_now, level_forecast, score, reasons_json)`
- `recommendations(id, venue_id, created_at, type[reroute|restrict_entry|monitor], zone_id, rationale_json, status[proposed|approved|rejected], decided_at)`
- `route_queries(id, venue_id, ts, origin, destination, user_class, horizon, result_json)`

### 4.3 Series schema (shared by vision output and forecasting input)

Long format: `venue_id, zone_id, ts, count`. A zone count is the number of person points inside the zone polygon (feet/bottom-centre for boxes, head point for point models).

## 5. Risk specification (M1)

Density `D = count / area_m2`. Levels (Fruin walkway LoS, persons/m^2):

| Level | Name | Rule |
|---|---|---|
| 0 | LOW | D < 0.43 (LoS A-B) |
| 1 | MODERATE | 0.43 <= D < 0.72 (C) |
| 2 | ELEVATED | 0.72 <= D < 1.08 (D) |
| 3 | HIGH | 1.08 <= D < 2.17 (E) |
| 4 | CRITICAL | 2.17 <= D < 4.0 (F) |
| 5 | SEVERE | D >= 4.0 (crowd-crush literature range 4-5+) |

Fruin LoS is a walkway service-quality scale, not a safety threshold, so levels 4-5 use safety overrides from the crowd-disaster literature (Helbing et al. 2007). Both tiers must be cited as such in the report.

- `zone_level = max(level(D_now), level(D_forecast over horizon))`.
- Continuous score 0-100 by piecewise-linear interpolation through (D, score): (0,0), (0.43,20), (0.72,35), (1.08,50), (2.17,75), (4.0,90), (5.0,100).
- Venue-level summary = max over zones plus count of zones at level >= 3. Never average away a critical zone.
- Growth `G = (N_t - N_{t-1}) / dt`, acceleration `A = (G_t - G_{t-1}) / dt`. Escalation flag when G > 0 and linear projection crosses the next level within the horizon.
- Every assessment returns `reasons[]`: human-readable strings (e.g. "Zone z2 at 1.35 p/m2 (HIGH); forecast 2.4 p/m2 (CRITICAL) in 15 min, growth +0.4/min").

### Recommendation rules (rule-based, explainable, status starts `proposed`)

- R1 reroute: any zone with forecast level >= 3 -> propose candidate routes avoiding it (uses M2).
- R2 restrict entry: zone forecast level >= 4 -> propose holding/diverting arrivals at gate(s) whose default shortest paths cross that zone, toward a gate whose route zones are all level <= 1.
- R3 monitor: level_now >= 1 or escalation flag.
Each recommendation carries: action, zones, route/gate, rationale, forecast value + interval, horizon.

## 6. Routing specification (M2)

- Build a `networkx.DiGraph` (two directed edges for bidirectional, one for `one_way`). Closed edges and edges whose `access` excludes the requester's `user_class` are removed. Edge `kind` describes traversal `u -> v`; traversing `v -> u` of a stairs edge uses the opposite kind (`stairs_down <-> stairs_up`), while `corridor` and `door` are symmetric.
- Routing input is a per-zone `ZoneState(level_now, level_forecast=None, density_now=0.0, density_forecast=None)`. Edge level = `max(level_now, level_forecast)` when `level_forecast` is not `None`, else `level_now`; edge density = `max(density_now, density_forecast)` when `density_forecast` is not `None`, else `density_now`. Edges with `zone_id` null, or a zone missing from the states, have level 0, density 0, and no forecast (`None`).
- Cost: `length_m * (1 + penalty[level])` with `penalty = [0, 0.25, 0.75, 2.0, 6.0]` for levels 0–4 and fallback penalty `12.0` (`params.fallback_level5_penalty`) for level 5 (configurable constants). Level 5 edges are excluded in the strict pass; if no route exists, retry with `allow_severe=True` and add a distinct fallback warning.
- `RouteResult.warnings` must include a warning when the best candidate's max level (now or forecast) >= 3 (`HIGH`), naming the zone(s), and a distinct warning when the strict pass found no route and the fallback (level-5 edges allowed with `params.fallback_level5_penalty`) was used.
- Candidates: `nx.shortest_simple_paths` (Yen) on penalised cost, k default 3, returned with the plain shortest-distance route as `baseline`.
- Each candidate returns: nodes, edges, length_m, est_time_s, max_level_now, max_level_forecast, bottleneck zones, `delta_vs_baseline` (extra metres, level exposure reduction), `reasons[]`.
- Walking speed model (illustrative assumption, labelled as such in the report): `v = 1.34 m/s * factor`, factor by level `[1.0, 0.9, 0.75, 0.5, 0.25, 0.1]`.
- Edge flow capacity (from IMO MSC.1/Circ.1533 and Green Guide / Still): corridor/door 78 persons/m/min, stairs_down 66, stairs_up 52.8; `capacity = rate * width_m`. Used to flag entry-rate limits in recommendations.
- Exposure metric for evaluation: `sum(length_m * density(zone))` along the route.

## 7. Forecasting specification (M4)

Target: zone count at `t + h` (h in steps). Features:

- **lag-only set (universal, used on video-derived series):** lags 1..L (L=6), rolling mean/std over 3/6/12 steps, growth G, acceleration A.
- **context set (only where data has it):** hour sin/cos, day of week, weekend, holiday, temperature, semester flags.

Datasets and their honest roles:

| Dataset | Nature | Role |
|---|---|---|
| Campus Gym (Kaggle, ODbL) | True occupancy, ~10 min | Primary forecasting benchmark. Resample to a regular 10 min grid. Horizons 30 and 60 min (3 and 6 steps) |
| Melbourne Pedestrian Counting System (CC BY 4.0) | Hourly pedestrian FLOW through sensors (not occupancy) | Multi-zone method benchmark. Treat each sensor as a zone, normalise by sensor p95, horizons 1, 2, 3 h. Report as "pedestrian load" not occupancy |
| Mall dataset (ground-truth head points) | Fixed camera, 2000 frames, head GT | Zone-count series: train/evaluate on GT-derived series, then on vision-estimated series to quantify error propagation |

Models: persistence, Ridge, RandomForest, XGBoost. Splits: chronological 70/15/15 with a gap of at least `h` steps between segments; never shuffle. Metrics: MAE, RMSE, R^2, plus risk-band accuracy / macro-F1 at horizon. Prediction interval: split-conformal from validation residuals (alpha 0.2). Persist model + metrics + feature importance to `docs/`.

Note: Melbourne counts are flow, so do not convert to density in the demo. Use gym + Mall for any density/risk claims.

## 8. Vision specification (M3)

- `Counter.count(image) -> list[Point(x, y, conf)]`. Zones assign points by polygon containment.
- Backends: P2PNet (point output), YOLOv8n/s + SAHI tiling (bottom-centre of boxes), CLIP-EBC (count/density map; point-free, so supports total/grid counts only). Backend chosen via config.
- Bake-off on CPU: MOT20 train sequences (01, 02, 03, 05) subsampled every 25th frame against `gt.txt` counts, and the Mall dataset against `mall_gt.mat`. Report MAE, MAPE, seconds/frame. Pick the default by accuracy first, runtime second (budget: under 15 s per 1080p frame on the laptop; otherwise downscale or tile).
- Video ingestion samples one frame every `step_seconds`, runs the counter once, and caches `observations` rows. Never recompute cached frames.
- Image upload (O1) uses the same path with a user-given timestamp. Return per-zone counts and annotated overlay with points and zone polygons.
- Calibration: `area_m2` per zone is configured (homography helper optional; PETS 2009 calibration is the validation case). Demo areas are declared assumptions in the report.

## 9. API (FastAPI, OpenAPI auto-docs)

- `POST /venues`, `GET /venues/{id}`, `PUT /venues/{id}/zones`, `PUT /venues/{id}/graph` (validate graph connectivity and zone references)
- `POST /observations/image` (file, venue_id, camera_id, ts) -> zone counts + overlay
- `POST /observations/ingest-video` (background task), `GET /observations?venue_id&zone_id&from&to`
- `POST /forecast/run` (venue_id, horizon_steps) -> predictions with intervals
- `GET /risk/{venue_id}` -> per-zone assessments + reasons
- `POST /routes` (origin, destination, user_class, k, horizon) -> baseline + candidates
- `GET /recommendations`, `POST /recommendations/{id}/decision` (approve|reject)
- `GET /evaluation/forecast`, `GET /evaluation/predictions-vs-actuals`

## 10. Frontend (M6)

Pages: Overview (venue SVG map with zone heat shading and risk levels), Zone detail (history + forecast with interval, risk breakdown), Routes (pick origin/destination/user class, draw candidates on the map with reasons), Recommendations (approve/reject), Upload (image -> overlay + zone counts), Records (observations, predictions vs actuals, metrics). Loading and error states required. No auth in MVP beyond a simple operator name field.

## 11. Milestones, order, and cut rules

Order is chosen to de-risk early: pure-logic modules first, CPU-heavy vision after.

| # | Module | Budget | Done when |
|---|---|---|---|
| M0 | Scaffold, config schema, demo venue JSON, test harness | 0.5 d | `pytest` runs; config validates; 3x3 grid helper tested |
| M1 | Risk engine + recommendation rules | 1 d | Unit tests on every band edge, score curve, escalation flag, rule triggers |
| M2 | Venue graph + routing (O4/O5) | 2 d | Tests: closed edge never used; access-restricted edge never used by wrong class; congested edge avoided when an alternative exists; one-way respected; k candidates distinct; warning when no alternative |
| M3 | Vision counters + zones + bake-off | 2.5 d | Bake-off table produced; chosen default MAE reported; image endpoint works |
| M4 | Forecasting pipeline + evaluation | 2 d | Beats persistence on gym chronological test set, or the report says honestly that it does not |
| M5 | DB + API + ingestion + persistence | 1.5 d | All endpoints return valid data on demo scenarios; records survive restart |
| M6 | Dashboard | 3 d | Every page works against the real API with demo data |
| M7 | Scenarios, evaluation, report figures | 2 d | 3 scripted scenarios (calm, congested gate, forecast surge) + metrics tables |

Cut rules (apply without debate): if a module runs over 1.5x budget, ship the simplest version that passes its acceptance tests and log the rest as future work. Order of sacrifice: CLIP-EBC backend, OSM importer, dashboard polish, ETA-aware time-dependent routing. Never sacrifice: routing tests, chronological splits, caching, persistence of predictions.

## 12. Licences and limitations (copy into the report)

- Ultralytics YOLO is AGPL-3.0: keep the repo open-source if YOLO is used or hosted. P2PNet released weights: non-commercial research. MOT20: CC BY-NC-SA 3.0. Melbourne: CC BY 4.0 (attribute). Gym: ODbL. Mall/PETS: academic use.
- The demo venue is emulated: zones fed by dataset clips; areas are assumptions; walking-speed factors are illustrative.
- Forecasts are short-term and evaluated on public series; video-derived demonstration quantifies error propagation but is not a field validation.
- Melbourne data is flow, not occupancy.
