# -*- coding: utf-8 -*-
import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithm import OptimizeRoutesAlgorithm


class FleetRouteProvider(QgsProcessingProvider):
    def loadAlgorithms(self):
        self.addAlgorithm(OptimizeRoutesAlgorithm())

    def id(self):
        return "fleetrouteoptimizer"

    def name(self):
        return "Fleet Route Optimizer"

    def longName(self):
        return "Fleet Route Optimizer (routing.kindoflost.com)"

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))
