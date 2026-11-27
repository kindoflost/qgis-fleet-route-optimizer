# -*- coding: utf-8 -*-
import os

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
try:  # Qt6: QAction lives in QtGui
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5
    from qgis.PyQt.QtWidgets import QAction

from .provider import FleetRouteProvider

MENU = "&Fleet Route Optimizer"
ALG_ID = "fleetrouteoptimizer:optimizeroutes"


class FleetRouteOptimizerPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.actions = []

    def initProcessing(self):  # noqa: N802 (QGIS API name)
        self.provider = FleetRouteProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):  # noqa: N802
        self.initProcessing()
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))
        run = QAction(icon, "Optimize vehicle routes...", self.iface.mainWindow())
        run.triggered.connect(self.run)
        settings = QAction("Settings...", self.iface.mainWindow())
        settings.triggered.connect(self.settings)
        for a in (run, settings):
            self.iface.addPluginToMenu(MENU, a)
            self.actions.append(a)
        self.iface.addToolBarIcon(run)

    def unload(self):
        for a in self.actions:
            self.iface.removePluginMenu(MENU, a)
        if self.actions:
            self.iface.removeToolBarIcon(self.actions[0])
        self.actions = []
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def run(self):
        import processing
        processing.execAlgorithmDialog(ALG_ID, {})

    def settings(self):
        from .settings_dialog import SettingsDialog
        SettingsDialog(self.iface.mainWindow()).exec()
