# Farman Institute: Dame de Brassempouy

This directory contains the raw `Dame de Brassempouy` point-cloud sweeps from
the Farman Institute 3D Point Sets dataset and Scan2CAD intake records for each
sweep. Coordinates remain unchanged and are in millimeters.

## Attribution and license

Julie Digne, Nicolas Audfray, Claire Lartigue, Charyar Mehdi-Souzani, and
Jean-Michel Morel, “Farman Institute 3D Point Sets - High Precision 3D Data
Sets,” *Image Processing On Line*, 1 (2011),
[doi:10.5201/ipol.2011.dalmm_ps](https://doi.org/10.5201/ipol.2011.dalmm_ps).

The supplementary dataset states **Creative Commons Attribution 3.0 (CC BY
3.0)**. Attribution is included here. The unchanged upstream archive and its
README are retained in `source/`.

- Dataset page: <https://www.ipol.im/pub/art/2011/dalmm_ps/>
- Direct archive: <https://www.ipol.im/data/algo/d_point_cloud_data/farman_brassempouy.tar.gz>
- CC BY 3.0: <https://creativecommons.org/licenses/by/3.0/>

## Acquisition and scale provenance

The published method describes a Kreon Zephyr KZ25 laser-plane sensor mounted
on a CMM with a Renishaw PH10M indexing head. The sensor is calibrated against
a certified 15.993 mm sphere whose diameter and position are reported with
uncertainty below 0.001 mm. Published coordinates are expressed in the common
CMM coordinate frame and millimeters. The physical sphere is used by the
calibration chain; it is not present in the individual object sweep files.

The intake records use a conservative 0.001 mm scale uncertainty bound and a
1.0 mm/mm unit conversion. The cited publication documents the reference; it
is not the sphere's calibration certificate. No certificate
copy or independent contact-probe CMM measurements of the scanned figurine
were supplied. Every record therefore remains `real-unmeasured`, with
`cmm.status = NOT_SUPPLIED` and `acceptance.status = NOT_RUN`. These files do
not establish CMM acceptance or certified Scan2CAD accuracy.

## Contents

- `source/farman_brassempouy.tar.gz`: unchanged upstream archive.
- `dataset_manifest.json`: source archive hash and all imported sweep records.
- `scans/<scan-id>/`: one unchanged raw `.asc` sweep and its intake manifest per
  orientation/sweep.
