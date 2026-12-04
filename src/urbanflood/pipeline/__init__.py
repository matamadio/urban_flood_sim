"""Build a model's inputs for any area from global open data, with every source and licence recorded.

Tier B (screening) data, available worldwide:
- terrain: Copernicus GLO-30 DSM, with a simple ground filter in built-up and tree cells;
- buildings: Overture Maps footprints (OpenStreetMap, Microsoft, Google and others);
- land cover: ESA WorldCover 10 m, which sets Manning's n and the runoff share;
- design rainfall: PXR-4 (ERA5-based GEV scaling, 0.25°), low-biased at short durations.

Any layer can be replaced by better local data (Tier A): a LiDAR DTM, official footprints, a national IDF.
"""
