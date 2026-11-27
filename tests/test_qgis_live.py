# -*- coding: utf-8 -*-
"""End-to-end test inside headless QGIS against the LIVE API (one real solve,
logged in the usage Sheet).  Stops are in EPSG:3857 to exercise reprojection.

Run (Linux):   QT_QPA_PLATFORM=offscreen python3 tests/test_qgis_live.py
Run (Windows): from the OSGeo4W Shell:  python-qgis-ltr tests\\test_qgis_live.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem,  # noqa: E402
                       QgsCoordinateTransform, QgsFeature, QgsGeometry, QgsPointXY,
                       QgsProject, QgsVectorLayer)

app = QgsApplication([], False)
app.initQgis()
sys.path.append(os.path.join(QgsApplication.pkgDataPath(), "python", "plugins"))
sys.path.append("/usr/share/qgis/python/plugins")
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402
Processing.initialize()

from fleet_route_optimizer.provider import FleetRouteProvider  # noqa: E402
PROVIDER = FleetRouteProvider()
assert QgsApplication.processingRegistry().addProvider(PROVIDER)

STOPS = [  # (label, lat, lon, demand, service, open, close)  - Cleveland area
    ("A", 41.70708, -81.25979, 40, 10, "09:00", "13:00"),
    ("B", 41.74619, -81.26962, 30, 10, "09:00", "13:00"),
    ("C", 41.70138, -81.36113, 20, 10, None, None),
    ("D", 41.65302, -81.43658, 60, 15, "10:00", "15:00"),
    ("E", 41.19725, -81.43082, 50, 10, None, None),
    ("F", 41.18686, -81.39472, 70, 10, None, None),
    ("A", 41.40000, -81.60000, 10, 5, None, None),   # duplicate label on purpose
    ("X", 41.50000, -81.70000, 10, 5, "00:00", "00:05"),  # impossible window -> unserved
]

to3857 = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"),
                                QgsCoordinateReferenceSystem("EPSG:3857"), QgsProject.instance())
lyr = QgsVectorLayer("Point?crs=EPSG:3857&field=name:string&field=qty:double&field=svc:integer"
                     "&field=open:string&field=close:string", "stops", "memory")
feats = []
for name, lat, lon, q, svc, o, c in STOPS:
    f = QgsFeature(lyr.fields())
    g = QgsGeometry.fromPointXY(QgsPointXY(lon, lat))
    g.transform(to3857)
    f.setGeometry(g)
    f.setAttributes([name, q, svc, o, c])
    feats.append(f)
lyr.dataProvider().addFeatures(feats)

veh = QgsVectorLayer("None?field=ID:string&field=Capacity:double&field=driver:string", "veh", "memory")
vf = []
for vid, cap, drv in (("Van 1", 150, "Ana"), ("Van 2", 150, "Bob")):
    f = QgsFeature(veh.fields())
    f.setAttributes([vid, cap, drv])
    vf.append(f)
veh.dataProvider().addFeatures(vf)

res = processing.run("fleetrouteoptimizer:optimizeroutes", {
    "STOPS": lyr, "DEPOT_POINT": "-81.65938,41.49837 [EPSG:4326]",
    "ID_FIELD": "name", "DEMAND_FIELD": "qty", "SERVICE_FIELD": "svc",
    "OPEN_FIELD": "open", "CLOSE_FIELD": "close", "VEHICLES": veh,
    "DEPOT_OPEN": "08:00", "TIME_LIMIT": 10, "ROAD_SHAPES": True,
    "OUT_STOPS": "memory:", "OUT_ROUTES": "memory:", "OUT_UNSERVED": "memory:",
})

ctx_layer = lambda v: v if isinstance(v, QgsVectorLayer) else QgsProject.instance().mapLayer(v)  # noqa: E731
from qgis.core import QgsProcessingContext  # noqa: E402,F401
stops = res["OUT_STOPS"]
routes = res["OUT_ROUTES"]
uns = res["OUT_UNSERVED"]
# processing.run returns layer objects for memory outputs
for name, L in (("stops", stops), ("routes", routes), ("unserved", uns)):
    print(name, L.featureCount(), [f.name() for f in L.fields()])
for f in routes.getFeatures():
    print("route", f["vehicle"], f["driver"], f["stops"], f["shape"], len(f.geometry().asPolyline()), f["route_min"])
for f in sorted(stops.getFeatures(), key=lambda f: (f["route_vehicle"], f["route_seq"])):
    print("  ", f["route_vehicle"], f["route_seq"], f["route_stop_id"], f["route_arrive"], f["route_load"])
for f in uns.getFeatures():
    print("unserved", f["route_stop_id"])

served = stops.featureCount()
assert served + uns.featureCount() == len(STOPS), "every stop must be served or unserved"
assert any(f["route_stop_id"] == "X" for f in uns.getFeatures()), "X should be unserved"
assert {f["route_stop_id"] for f in stops.getFeatures()} >= {"A", "A (2)"}, "duplicate labels kept apart"
assert all(f["shape"] == "road" for f in routes.getFeatures())
assert all(len(f.geometry().asPolyline()) > 50 for f in routes.getFeatures())
assert all(f["driver"] in ("Ana", "Bob") for f in routes.getFeatures())
assert stops.crs().authid() == "EPSG:4326"
# a served stop must sit where its input point was
src = {f["name"]: f for f in lyr.getFeatures()}
b = next(f for f in stops.getFeatures() if f["route_stop_id"] == "B")
assert abs(b.geometry().asPoint().y() - 41.74619) < 1e-5
print("LIVE TEST PASSED")
app.exitQgis()
