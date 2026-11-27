# -*- coding: utf-8 -*-
"""Fleet Route Optimizer - QGIS plugin entry point."""


def classFactory(iface):  # noqa: N802 (QGIS API name)
    from .plugin import FleetRouteOptimizerPlugin
    return FleetRouteOptimizerPlugin(iface)
