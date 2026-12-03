# EA Test 4: flood wave over a flat floodplain, 5 m

Run 2026-12-03 with LISFLOOD-FP 8.3 (cpu build) on the published inputs. References: outputs published with LISFLOOD-FP 8.0, Zenodo 10.5281/zenodo.4661888, ea4.zip (CC-BY-4.0). Depth and speed at the six output points over 5 h.

| Test | Reference | Max depth diff (m) | Depth RMSE (m) | Max speed diff (m/s) | Speed RMSE (m/s) |
|---|---|---|---|---|---|
| ours acc | published acc | 0.0055 | 0.0003 | 0.041 | 0.0013 |
| ours fv1 | published fv1 | 0.0028 | 0.0001 | 0.008 | 0.0003 |
| ours acc | published dg2 | 0.0166 | 0.0011 | 0.091 | 0.0106 |
| published acc | published dg2 | 0.0168 | 0.0011 | 0.093 | 0.0107 |
| published fv1 | published dg2 | 0.0377 | 0.0047 | 0.088 | 0.0260 |
