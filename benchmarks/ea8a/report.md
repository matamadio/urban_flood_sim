# EA Test 8A: rainfall and point source in Glasgow

Run 2026-12-03 with LISFLOOD-FP 8.3 (cpu build). Inputs: Zenodo 10.5281/zenodo.6907286, 4-Glasgow.zip (CC-BY-4.0).

There is no exact solution. The local inertial scheme the tool uses is compared with LISFLOOD-FP's full shallow water solver (FV1) on the same 2 m grid (the 0.5 m run was not made; see --coarse-only). Differences are test minus reference.

## Water balance and cost

| Run | Cells | Wall time (s) | Rain + inflow (m³) | Stored at 5 h (m³) | Residual (%) |
|---|---|---|---|---|---|
| local inertial θ 0.85, 2 m (the tool's default) | 95719 | 61 | 11950 | 11951 | -0.013 |
| FV1 full shallow water, 2 m (reference) | 95719 | 104 | 11962 | 11961 | +0.006 |
| local inertial θ 1 (LISFLOOD-FP default), 2 m | 95719 | 59 | 11957 | 12697 | -6.187 |


## local inertial θ 0.85, 2 m (the tool's default) vs FV1 full shallow water, 2 m (reference)

| Point | Peak depth, ref (m) | Peak depth diff (m) | Peak time diff (min) | Depth RMSE (m) | Peak speed, ref (m/s) | Peak speed diff (m/s) |
|---|---|---|---|---|---|---|
| 1 | 0.560 | +0.001 | -2.0 | 0.008 | 0.24 | -0.06 |
| 2 | 0.254 | -0.046 | -0.5 | 0.013 | 0.90 | +0.11 |
| 3 | 0.710 | +0.000 | -4.0 | 0.006 | 0.27 | -0.02 |
| 4 | 0.177 | -0.001 | -1.5 | 0.010 | 0.61 | +0.05 |
| 5 | 0.275 | +0.000 | -4.5 | 0.003 | 0.35 | +0.04 |
| 6 | 0.053 | +0.009 | -2.5 | 0.004 | 0.90 | +0.31 |
| 7 | 0.255 | +0.014 | -1.5 | 0.007 | 1.37 | +0.01 |
| 8 | 0.099 | -0.003 | -2.5 | 0.005 | 0.99 | -0.09 |
| 9 | 0.185 | -0.015 | -2.0 | 0.007 | 0.77 | +0.41 |


Maximum depth map: RMSE 0.013 m over cells wet in either run; area deeper than 0.1 m matches with a critical success index of 0.922 (area ratio 0.979).


## local inertial θ 1 (LISFLOOD-FP default), 2 m vs FV1 full shallow water, 2 m (reference)

| Point | Peak depth, ref (m) | Peak depth diff (m) | Peak time diff (min) | Depth RMSE (m) | Peak speed, ref (m/s) | Peak speed diff (m/s) |
|---|---|---|---|---|---|---|
| 1 | 0.560 | -0.007 | -2.5 | 0.010 | 0.24 | -0.05 |
| 2 | 0.254 | -0.049 | -1.0 | 0.014 | 0.90 | +0.23 |
| 3 | 0.710 | +0.034 | -126.0 | 0.033 | 0.27 | -0.02 |
| 4 | 0.177 | +0.018 | -7.0 | 0.017 | 0.61 | +0.39 |
| 5 | 0.275 | +0.032 | +3.0 | 0.030 | 0.35 | -0.01 |
| 6 | 0.053 | +0.036 | -9.5 | 0.006 | 0.90 | +0.60 |
| 7 | 0.255 | +0.007 | -0.5 | 0.008 | 1.37 | +0.03 |
| 8 | 0.099 | +0.029 | -5.0 | 0.008 | 0.99 | +0.20 |
| 9 | 0.185 | +0.045 | -8.0 | 0.013 | 0.77 | +0.77 |


Maximum depth map: RMSE 0.040 m over cells wet in either run; area deeper than 0.1 m matches with a critical success index of 0.848 (area ratio 1.082).


![Depth at the output points](gauges.png)
