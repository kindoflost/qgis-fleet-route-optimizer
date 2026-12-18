# Fleet Route Optimizer for QGIS

Multi-vehicle route optimization (VRP with time windows and capacities) inside QGIS, on real road driving times. Free, with no sign-up and no API key.

Choose a layer of stops, a depot and some vehicles. The plugin works out which stops each vehicle serves, in what order, and when it gets to each one. It runs as a **Processing algorithm**, so it works in the background, can be canceled, and runs in Model Builder and batch mode.

The routes are solved with Google OR-Tools on OpenStreetMap / OSRM driving times by the free Fleet Route Optimizer service at <https://routing.kindoflost.com>. This repository is the QGIS client only.

## Install

QGIS → *Plugins → Manage and Install Plugins* → search **Fleet Route Optimizer**.

Requires QGIS 3.34 or later, including QGIS 4 (Qt6).

## Use

*Processing Toolbox → Fleet Route Optimizer → Optimize vehicle routes*, or use the toolbar button.

| Input | Notes |
|---|---|
| Stops | Point layer in any CRS, up to 200 points per run (*Selected features only* is supported) |
| Depot | Click a point on the map, or use the first feature of a layer |
| Fields (optional) | Label, demand 1–3, service minutes, time window open/close (`09:00`, `8:30 AM`, a time field, minutes after midnight, or clock numbers like `1700`: when any value is over 1440 and all look like HHMM, all are read as HHMM) |
| Vehicles | A count of identical vehicles, or a table (up to 25 rows) with any of these columns: `id, driver, capacity, capacity2, capacity3, fixed_cost, max_route_minutes, speed_factor, service_factor` |

| Output | Contents |
|---|---|
| Ordered stops | Your stop attributes plus `route_vehicle, route_seq, route_arrive, route_load…` |
| Routes | One line per vehicle along the roads, with times, load, a driver phone link and a Google Maps link |
| Unserved stops | Stops that no vehicle could reach within its window or capacity |

## API key (optional)

No key is needed. Without one, runs are limited per IP address. If many people share your IP address (an office or a university), ask for a free key at mario@kindoflost.com and enter it under *Plugins → Fleet Route Optimizer → Settings*.

## Privacy

Stop coordinates are sent to routing.kindoflost.com and discarded within 15 minutes. Details: <https://routing.kindoflost.com/privacy>.

## Limits

- One depot.
- Deliveries only.
- One trip per vehicle.
- Times are clock times on one day.
- Results are the best routes found within the time limit, not a proof of optimality.

## Development

```
python tests/test_api_client.py                       # offline, no QGIS
QT_QPA_PLATFORM=offscreen python3 tests/test_qgis_offline.py
QT_QPA_PLATFORM=offscreen python3 tests/test_qgis_live.py   # one real solve
python make_zip.py                                    # dist/fleet_route_optimizer-<ver>.zip
```

On Windows, run the two QGIS tests from the OSGeo4W Shell.

## License

GPL v2 or later. See [LICENSE](LICENSE).
