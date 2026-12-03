"""Write the inputs of the synthetic example: a 400 x 300 m grid of streets at 2 m, with buildings, a park
and an underpass, in UTM zone 30N. Synthetic on purpose: it exercises the whole chain without any data download."""
from pathlib import Path

import numpy as np

from urbanflood.raster import Grid, write_geotiff

HERE = Path(__file__).parent
CRS = "EPSG:32630"
cell, rows, cols = 2.0, 150, 200
y, x = (np.mgrid[0:rows, 0:cols] + 0.5) * cell
ground = 20.0 - 0.01 * x - 0.004 * y                        # falls to the south-east
ground -= 1.5 * np.exp(-(((x - 250) / 30) ** 2 + ((y - 150) / 12) ** 2))  # underpass

block = ((x % 80) > 16) & ((y % 60) > 14)                    # blocks between 16 m and 14 m streets
park = (x > 96) & (x < 160) & (y > 74) & (y < 120)
buildings = block & ~park
runoff = np.where(park, 0.3, 0.9)

xll, yll = 440000.0, 4470000.0
write_geotiff(Grid(ground, xll, yll, cell, CRS), HERE / "dem.tif", "ground elevation (m)")
write_geotiff(Grid(buildings.astype(float), xll, yll, cell, CRS), HERE / "buildings.tif", "1 where a building stands")
write_geotiff(Grid(runoff, xll, yll, cell, CRS), HERE / "runoff.tif", "runoff share")
print("wrote dem.tif, buildings.tif and runoff.tif")
