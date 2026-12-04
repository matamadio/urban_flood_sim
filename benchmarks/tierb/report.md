# Tier B inputs against LiDAR: EA Test 8A, Glasgow

Run 2026-12-04 with LiDAR from Zenodo 10.5281/zenodo.6907286, 4-Glasgow.zip (CC-BY-4.0); Tier B terrain from Copernicus GLO-30 (ground filter window 142 m); buildings from Overture 2026-11-18.0 (204 footprints, 10.2% of the area). Method: `src/urbanflood/benchmarks/tierb.py`.

## Terrain, away from buildings

| Layer | Bias (m) | RMSE (m) | Spread (m) | 95% of |error − bias| below (m) | Correlation |
|---|---|---|---|---|---|
| Tier B ground (filtered) | +0.06 | 1.16 | 1.16 | 2.55 | 0.954 |
| GLO-30 surface (unfiltered) | +0.51 | 1.40 | 1.30 | 2.81 | 0.944 |


The bias includes the gap between Ordnance Datum Newlyn and the EGM2008 geoid. Depths in a closed domain do not depend on it; the spread is the error that moves water.

## Water balance and cost

| Run | Wall time (s) | Rain + inflow (m³) | Residual (%) |
|---|---|---|---|
| LiDAR DTM (the 8A benchmark) | 96 | 11950 | -0.013 |
| LiDAR DTM + Overture buildings | 94 | 11967 | -0.224 |
| Tier B ground | 102 | 11966 | +0.001 |
| Tier B ground + Overture buildings (the pipeline) | 97 | 11962 | +0.001 |


## LiDAR DTM + Overture buildings vs LiDAR DTM (the 8A benchmark)

Maximum depth map: RMSE 0.068 m over cells wet in either run; area deeper than 0.1 m: critical success index 0.74, area ratio 0.99.

| Point | Peak depth, ref (m) | Peak depth diff (m) | Peak time diff (min) |
|---|---|---|---|
| 1 | 0.561 | +0.018 | -0.5 |
| 2 | 0.208 | +0.007 | +1.0 |
| 3 | 0.710 | +0.075 | +0.5 |
| 4 | 0.176 | +0.027 | +1.0 |
| 5 | 0.275 | +0.075 | +0.5 |
| 6 | 0.063 | +0.035 | +0.5 |
| 7 | 0.269 | +0.001 | +0.5 |
| 8 | 0.096 | +0.041 | +2.5 |
| 9 | 0.170 | +0.029 | +2.0 |


## Tier B ground vs LiDAR DTM (the 8A benchmark)

Maximum depth map: RMSE 0.179 m over cells wet in either run; area deeper than 0.1 m: critical success index 0.17, area ratio 0.80.

| Point | Peak depth, ref (m) | Peak depth diff (m) | Peak time diff (min) |
|---|---|---|---|
| 1 | 0.561 | -0.119 | -1.5 |
| 2 | 0.208 | -0.201 | -38.0 |
| 3 | 0.710 | -0.703 | -288.5 |
| 4 | 0.176 | -0.164 | -43.5 |
| 5 | 0.275 | -0.001 | +7.5 |
| 6 | 0.063 | +0.158 | +3.0 |
| 7 | 0.269 | -0.262 | -35.5 |
| 8 | 0.096 | -0.092 | -39.0 |
| 9 | 0.170 | -0.160 | -42.5 |


## Tier B ground + Overture buildings (the pipeline) vs LiDAR DTM + Overture buildings

Maximum depth map: RMSE 0.188 m over cells wet in either run; area deeper than 0.1 m: critical success index 0.20, area ratio 0.87.

| Point | Peak depth, ref (m) | Peak depth diff (m) | Peak time diff (min) |
|---|---|---|---|
| 1 | 0.579 | -0.115 | -1.5 |
| 2 | 0.215 | -0.208 | -39.0 |
| 3 | 0.785 | -0.779 | -290.0 |
| 4 | 0.203 | -0.190 | -44.5 |
| 5 | 0.350 | -0.033 | +7.0 |
| 6 | 0.098 | +0.148 | +3.0 |
| 7 | 0.270 | -0.263 | -36.0 |
| 8 | 0.137 | -0.132 | -41.0 |
| 9 | 0.199 | -0.189 | -44.5 |


## Tier B ground + Overture buildings (the pipeline) vs LiDAR DTM (the 8A benchmark)

Maximum depth map: RMSE 0.186 m over cells wet in either run; area deeper than 0.1 m: critical success index 0.17, area ratio 0.86.

| Point | Peak depth, ref (m) | Peak depth diff (m) | Peak time diff (min) |
|---|---|---|---|
| 1 | 0.561 | -0.097 | -2.0 |
| 2 | 0.208 | -0.201 | -38.0 |
| 3 | 0.710 | -0.704 | -290.0 |
| 4 | 0.176 | -0.163 | -43.5 |
| 5 | 0.275 | +0.042 | +7.0 |
| 6 | 0.063 | +0.183 | +3.0 |
| 7 | 0.269 | -0.262 | -35.5 |
| 8 | 0.096 | -0.091 | -38.5 |
| 9 | 0.170 | -0.160 | -42.5 |


![Depth at the output points](gauges.png)


![Maximum depth](max_depth.png)
