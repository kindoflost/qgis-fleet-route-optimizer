# -*- coding: utf-8 -*-
"""Headless QGIS tests that need no network: plugin load/unload, settings
dialog, and input-validation errors raised before any request is sent.

Run (Linux):   QT_QPA_PLATFORM=offscreen python3 tests/test_qgis_offline.py
Run (Windows): from the OSGeo4W Shell:  python-qgis-ltr tests\\test_qgis_offline.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from qgis.core import (QgsApplication, QgsFeature, QgsGeometry,  # noqa: E402
                       QgsPointXY, QgsProcessingException, QgsVectorLayer)

app = QgsApplication([], True)
app.initQgis()
sys.path.append(os.path.join(QgsApplication.pkgDataPath(), "python", "plugins"))
sys.path.append("/usr/share/qgis/python/plugins")
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402
Processing.initialize()

import fleet_route_optimizer  # noqa: E402
from fleet_route_optimizer import api_client  # noqa: E402
from qgis.PyQt.QtWidgets import QMainWindow  # noqa: E402


class FakeIface:
    def __init__(self):
        self.win = QMainWindow()
        self.menu, self.tool = [], []

    def mainWindow(self):
        return self.win

    def addPluginToMenu(self, m, a):
        self.menu.append(a)

    def removePluginMenu(self, m, a):
        self.menu.remove(a)

    def addToolBarIcon(self, a):
        self.tool.append(a)

    def removeToolBarIcon(self, a):
        self.tool.remove(a)


# 1. plugin load / unload through classFactory (what QGIS does)
iface = FakeIface()
plugin = fleet_route_optimizer.classFactory(iface)
plugin.initGui()
reg = QgsApplication.processingRegistry()
assert reg.algorithmById("fleetrouteoptimizer:optimizeroutes") is not None
assert len(iface.menu) == 2 and len(iface.tool) == 1
print("ok plugin loads, algorithm registered")

# 2. settings dialog builds
from fleet_route_optimizer.settings_dialog import SettingsDialog  # noqa: E402
d = SettingsDialog(iface.win)
assert d.key.text() == "" or isinstance(d.key.text(), str)
print("ok settings dialog")

# 3. guard: no network call may happen in the error cases below
def _no_network(*a, **k):
    raise AssertionError("network must not be called")
import fleet_route_optimizer.algorithm as alg_mod  # noqa: E402
alg_mod.make_transport = lambda feedback=None: _no_network


def points(n):
    lyr = QgsVectorLayer("Point?crs=EPSG:4326&field=name:string", "s", "memory")
    fs = []
    for i in range(n):
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(-81.5 + i * 1e-3, 41.5)))
        f.setAttributes(["s%d" % i])
        fs.append(f)
    lyr.dataProvider().addFeatures(fs)
    return lyr


def expect_error(params, needle):
    base = {"OUT_STOPS": "memory:", "OUT_ROUTES": "memory:", "OUT_UNSERVED": "memory:"}
    base.update(params)
    try:
        processing.run("fleetrouteoptimizer:optimizeroutes", base)
    except QgsProcessingException as e:
        assert needle in str(e), (needle, str(e))
        print("ok error:", str(e)[:90])
        return
    raise AssertionError("expected error containing %r" % needle)


expect_error({"STOPS": points(3)}, "Give a depot")
expect_error({"STOPS": points(api_client.MAX_STOPS + 1), "DEPOT_POINT": "-81.6,41.5 [EPSG:4326]"},
             "over the limit of 200")
bad_veh = QgsVectorLayer("None?field=foo:string", "v", "memory")
f = QgsFeature(bad_veh.fields()); f.setAttributes(["x"]); bad_veh.dataProvider().addFeatures([f])
expect_error({"STOPS": points(3), "DEPOT_POINT": "-81.6,41.5 [EPSG:4326]", "VEHICLES": bad_veh},
             "none of the expected columns")
nan_veh = QgsVectorLayer("None?field=capacity:string", "v", "memory")
f = QgsFeature(nan_veh.fields()); f.setAttributes(["lots"]); nan_veh.dataProvider().addFeatures([f])
expect_error({"STOPS": points(3), "DEPOT_POINT": "-81.6,41.5 [EPSG:4326]", "VEHICLES": nan_veh},
             "is not a number")

plugin.unload()
assert reg.algorithmById("fleetrouteoptimizer:optimizeroutes") is None
assert not iface.menu and not iface.tool
print("ok unload")
print("OFFLINE TESTS PASSED")
app.exitQgis()
