# -*- coding: utf-8 -*-
"""Processing algorithm: Optimize vehicle routes (multi-vehicle VRP with
time windows and capacities), solved by the free Fleet Route Optimizer API."""

import os

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature,
    QgsFeatureSink, QgsField, QgsFields, QgsGeometry, QgsPointXY,
    QgsProcessingAlgorithm, QgsProcessingException,
    QgsProcessingParameterBoolean, QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource, QgsProcessingParameterField,
    QgsProcessingParameterNumber, QgsProcessingParameterPoint,
    QgsProcessingParameterString, QgsSettings,
)
from qgis.PyQt.QtCore import QCoreApplication, QDate, QDateTime, QTime
from qgis.PyQt.QtGui import QIcon

from . import compat
from .api_client import (DEFAULT_BASE_URL, MAX_STOPS, MAX_VEHICLES, ApiError,
                         Canceled, RouteClient)
from .qgis_transport import make_transport

PLUGIN_VERSION = "0.1.0"
SETTINGS_KEY_API = "fleet_route_optimizer/api_key"
SETTINGS_KEY_URL = "fleet_route_optimizer/base_url"
VEHICLE_KEYS = ("id", "driver", "capacity", "capacity2", "capacity3", "fixed_cost",
                "max_route_minutes", "speed_factor", "service_factor")


def tr(s):
    return QCoreApplication.translate("FleetRouteOptimizer", s)


class OptimizeRoutesAlgorithm(QgsProcessingAlgorithm):
    STOPS = "STOPS"
    DEPOT_POINT = "DEPOT_POINT"
    DEPOT_LAYER = "DEPOT_LAYER"
    ID_FIELD = "ID_FIELD"
    DEMAND_FIELD = "DEMAND_FIELD"
    DEMAND2_FIELD = "DEMAND2_FIELD"
    DEMAND3_FIELD = "DEMAND3_FIELD"
    SERVICE_FIELD = "SERVICE_FIELD"
    SERVICE_DEFAULT = "SERVICE_DEFAULT"
    OPEN_FIELD = "OPEN_FIELD"
    CLOSE_FIELD = "CLOSE_FIELD"
    VEHICLE_COUNT = "VEHICLE_COUNT"
    VEHICLES = "VEHICLES"
    DEPOT_OPEN = "DEPOT_OPEN"
    DEPOT_CLOSE = "DEPOT_CLOSE"
    TIME_LIMIT = "TIME_LIMIT"
    ROAD_SHAPES = "ROAD_SHAPES"
    ACCESS_PARAM = "ACCESS"
    OUT_STOPS = "OUT_STOPS"
    OUT_ROUTES = "OUT_ROUTES"
    OUT_UNSERVED = "OUT_UNSERVED"

    # ------------------------------------------------------------ metadata
    def name(self):
        return "optimizeroutes"

    def displayName(self):
        return tr("Optimize vehicle routes")

    def group(self):
        return ""

    def groupId(self):
        return ""

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))

    def shortHelpString(self):
        return tr(
            "Plans routes for one or more vehicles from one depot: which stops each vehicle "
            "serves, in what order, and when it arrives. Solved with Google OR-Tools on real "
            "road driving times (OpenStreetMap / OSRM) by the free Fleet Route Optimizer "
            "service at https://routing.kindoflost.com. No sign-up or API key needed.\n\n"
            "Stops: a point layer, up to 200 points per run (selected features only if you "
            "tick that box). Optional fields: a label, up to three demands (counted against "
            "vehicle capacities), service minutes, and a time window. Window fields can be "
            "text such as 09:00 or 8:30 AM, a time field, or minutes after midnight. Clock "
            "numbers such as 800 and 1700 are read as HHMM when any value is over 1440 and "
            "all look like HHMM; with only values up to 1440 use 09:00-style text.\n\n"
            "Depot: click a point on the map, or give a layer (its first feature is used).\n\n"
            "Vehicles: a count of identical vehicles with unlimited capacity, or a table with "
            "one row per vehicle and any of these columns: id, driver, capacity, capacity2, "
            "capacity3, fixed_cost, max_route_minutes, speed_factor, service_factor (max 25).\n\n"
            "Outputs: the stops in visiting order (with vehicle, sequence and arrival time), "
            "one line per route following the roads, and the stops that could not be served.\n\n"
            "Coordinates of the stops are sent to the routing server and discarded within 15 "
            "minutes; see https://routing.kindoflost.com/privacy. Results are the best routes "
            "found in the time allowed, not a proof of optimality. Times are clock times on "
            "one day."
        )

    def helpUrl(self):
        return "https://routing.kindoflost.com/mcp-server"

    def createInstance(self):
        return OptimizeRoutesAlgorithm()

    # ---------------------------------------------------------- parameters
    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.STOPS, tr("Stops (point layer)"), [compat.TYPE_POINT]))
        self.addParameter(QgsProcessingParameterPoint(
            self.DEPOT_POINT, tr("Depot (click on map)"), optional=True))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.DEPOT_LAYER, tr("...or depot layer (first feature is used)"),
            [compat.TYPE_POINT], optional=True))

        def field(name, label, numeric=False):
            self.addParameter(QgsProcessingParameterField(
                name, label, parentLayerParameterName=self.STOPS,
                type=compat.FIELD_NUMERIC if numeric else compat.FIELD_ANY, optional=True))

        field(self.ID_FIELD, tr("Stop label field"))
        field(self.DEMAND_FIELD, tr("Demand field"), numeric=True)
        field(self.DEMAND2_FIELD, tr("Demand 2 field (e.g. weight)"), numeric=True)
        field(self.DEMAND3_FIELD, tr("Demand 3 field (e.g. pallets)"), numeric=True)
        field(self.SERVICE_FIELD, tr("Service minutes field"), numeric=True)
        self.addParameter(QgsProcessingParameterNumber(
            self.SERVICE_DEFAULT, tr("Service minutes per stop (when no field / empty)"),
            type=compat.NUM_DOUBLE, defaultValue=0, minValue=0, maxValue=1440))
        field(self.OPEN_FIELD, tr("Time window open field (earliest arrival)"))
        field(self.CLOSE_FIELD, tr("Time window close field (latest arrival)"))

        self.addParameter(QgsProcessingParameterNumber(
            self.VEHICLE_COUNT, tr("Number of vehicles (ignored if a vehicles table is given)"),
            type=compat.NUM_INTEGER, defaultValue=1, minValue=1, maxValue=MAX_VEHICLES))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.VEHICLES, tr("Vehicles table (optional)"), [compat.TYPE_VECTOR_ANY], optional=True))

        adv = []
        adv.append(QgsProcessingParameterString(
            self.DEPOT_OPEN, tr("Depot opens (earliest departure, e.g. 08:00)"), optional=True))
        adv.append(QgsProcessingParameterString(
            self.DEPOT_CLOSE, tr("Depot closes (latest return, e.g. 18:00)"), optional=True))
        adv.append(QgsProcessingParameterNumber(
            self.TIME_LIMIT, tr("Solver time limit (seconds)"), type=compat.NUM_INTEGER,
            defaultValue=30, minValue=5, maxValue=60))
        adv.append(QgsProcessingParameterBoolean(
            self.ROAD_SHAPES, tr("Draw routes along roads (otherwise straight lines)"),
            defaultValue=True))
        adv.append(QgsProcessingParameterString(
            self.ACCESS_PARAM, tr("API key (optional; blank = use the key from plugin settings, if any)"),
            optional=True))
        for p in adv:
            p.setFlags(p.flags() | compat.FLAG_ADVANCED)
            self.addParameter(p)

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUT_STOPS, tr("Ordered stops")))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUT_ROUTES, tr("Routes")))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUT_UNSERVED, tr("Unserved stops"), optional=True, createByDefault=True))

    # ------------------------------------------------------------- running
    def processAlgorithm(self, parameters, context, feedback):
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        stops_src = self.parameterAsSource(parameters, self.STOPS, context)
        if stops_src is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, self.STOPS))

        depot = self._depot(parameters, context, wgs84)
        stops, by_label = self._read_stops(parameters, context, stops_src, wgs84, feedback)
        if not stops:
            raise QgsProcessingException(tr("The stops layer has no points to route."))
        if len(stops) > MAX_STOPS:
            raise QgsProcessingException(tr(
                "%d stops is over the limit of %d per run. Select a subset (by area or day) "
                "and tick 'Selected features only', or use the web tool at "
                "https://routing.kindoflost.com, which has no stop cap.") % (len(stops), MAX_STOPS))
        vehicles = self._vehicles(parameters, context)

        payload = {
            "depot": depot,
            "stops": stops,
            "vehicles": vehicles,
            "geometry": self.parameterAsBoolean(parameters, self.ROAD_SHAPES, context),
            "parameters": {"SearchParametersTimeLimit":
                           self.parameterAsInt(parameters, self.TIME_LIMIT, context)},
        }

        settings = QgsSettings()
        api_key = (self.parameterAsString(parameters, self.ACCESS_PARAM, context) or "").strip() \
            or (settings.value(SETTINGS_KEY_API, "") or "").strip()
        base_url = (settings.value(SETTINGS_KEY_URL, "") or "").strip() or DEFAULT_BASE_URL
        client = RouteClient(
            make_transport(feedback), base_url=base_url, api_key=api_key,
            user_agent="QGIS-FleetRouteOptimizer/%s" % PLUGIN_VERSION,
            is_canceled=feedback.isCanceled, log=feedback.pushInfo)

        feedback.pushInfo(tr("Sending %d stops and %s vehicle(s) to %s ...")
                          % (len(stops), vehicles if isinstance(vehicles, int) else len(vehicles), base_url))
        feedback.setProgress(10)
        try:
            result = client.solve(payload)
        except Canceled:
            feedback.reportError(tr("Canceled."))
            return {}
        except ApiError as e:
            raise QgsProcessingException(str(e))
        feedback.setProgress(80)

        for w in result.get("warnings") or []:
            feedback.pushWarning(str(w)) if hasattr(feedback, "pushWarning") else feedback.reportError(str(w))
        if result.get("status") not in ("solved", None):
            msg = result.get("message") or result.get("error") or result.get("status")
            raise QgsProcessingException(tr("The routing server did not solve the problem: %s") % msg)

        out = self._write_outputs(parameters, context, stops_src, wgs84, depot, by_label, result, feedback)
        t = result.get("totals") or {}
        feedback.pushInfo(tr("Done: %s of %s vehicles used, %s stops served, %s unserved, %s route minutes. %s")
                          % (t.get("vehicles_used"), t.get("vehicles_available"), t.get("stops_served"),
                             t.get("stops_unserved"), t.get("route_minutes_total"), result.get("quality", "")))
        feedback.setProgress(100)
        return out

    # ------------------------------------------------------------- helpers
    def _depot(self, parameters, context, wgs84):
        if parameters.get(self.DEPOT_POINT):
            p = self.parameterAsPoint(parameters, self.DEPOT_POINT, context, wgs84)
            depot = {"id": "Depot", "lat": round(p.y(), 6), "lon": round(p.x(), 6)}
        else:
            src = self.parameterAsSource(parameters, self.DEPOT_LAYER, context)
            if src is None:
                raise QgsProcessingException(tr("Give a depot: click a point on the map or choose a depot layer."))
            xf = QgsCoordinateTransform(src.sourceCrs(), wgs84, context.transformContext())
            depot = None
            for f in src.getFeatures():
                pt = _point_of(f, xf)
                if pt is not None:
                    depot = {"id": "Depot", "lat": round(pt.y(), 6), "lon": round(pt.x(), 6)}
                    break
            if depot is None:
                raise QgsProcessingException(tr("The depot layer has no point."))
        o = (self.parameterAsString(parameters, self.DEPOT_OPEN, context) or "").strip()
        c = (self.parameterAsString(parameters, self.DEPOT_CLOSE, context) or "").strip()
        if o:
            depot["open"] = o
        if c:
            depot["close"] = c
        return depot

    def _read_stops(self, parameters, context, src, wgs84, feedback):
        f_id = self.parameterAsString(parameters, self.ID_FIELD, context) or None
        f_d1 = self.parameterAsString(parameters, self.DEMAND_FIELD, context) or None
        f_d2 = self.parameterAsString(parameters, self.DEMAND2_FIELD, context) or None
        f_d3 = self.parameterAsString(parameters, self.DEMAND3_FIELD, context) or None
        f_sv = self.parameterAsString(parameters, self.SERVICE_FIELD, context) or None
        f_op = self.parameterAsString(parameters, self.OPEN_FIELD, context) or None
        f_cl = self.parameterAsString(parameters, self.CLOSE_FIELD, context) or None
        sv_default = self.parameterAsDouble(parameters, self.SERVICE_DEFAULT, context)

        xf = QgsCoordinateTransform(src.sourceCrs(), wgs84, context.transformContext())
        stops, by_label, skipped = [], {}, 0
        for f in src.getFeatures():
            if feedback.isCanceled():
                break
            pt = _point_of(f, xf)
            if pt is None:
                skipped += 1
                continue
            label = None
            if f_id and not compat.is_null(f[f_id]) and str(f[f_id]).strip():
                label = str(f[f_id]).strip()
            if not label:
                label = "stop %s" % f.id()
            base, n = label, 2
            while label in by_label:
                label = "%s (%d)" % (base, n)
                n += 1
            s = {"id": label, "lat": round(pt.y(), 6), "lon": round(pt.x(), 6)}
            for key, fld in (("demand", f_d1), ("demand2", f_d2), ("demand3", f_d3)):
                v = _num(f[fld]) if fld else None
                if v is not None:
                    s[key] = v
            sv = _num(f[f_sv]) if f_sv else None
            sv = sv if sv is not None else sv_default
            if sv:
                s["service_minutes"] = sv
            for key, fld in (("window_open", f_op), ("window_close", f_cl)):
                v = _clock(f[fld]) if fld else None
                if v is not None:
                    s[key] = v
            stops.append(s)
            by_label[label] = (f, pt)
        if skipped:
            feedback.reportError(tr("%d stop(s) without a point geometry were skipped.") % skipped)
        return stops, by_label

    def _vehicles(self, parameters, context):
        src = self.parameterAsSource(parameters, self.VEHICLES, context)
        if src is None:
            return self.parameterAsInt(parameters, self.VEHICLE_COUNT, context)
        names = {fld.name().lower(): fld.name() for fld in src.fields()}
        found = [k for k in VEHICLE_KEYS if k in names]
        if not found:
            raise QgsProcessingException(tr(
                "The vehicles table has none of the expected columns (%s). Its columns are: %s.")
                % (", ".join(VEHICLE_KEYS), ", ".join(f.name() for f in src.fields())))
        out = []
        for i, f in enumerate(src.getFeatures(), 1):
            v = {}
            for k in found:
                val = f[names[k]]
                if compat.is_null(val) or str(val).strip() == "":
                    continue
                if k in ("id", "driver"):
                    v[k] = str(val).strip()
                else:
                    n = _num(val)
                    if n is None:
                        raise QgsProcessingException(tr("Vehicles table row %d: '%s' is not a number (%s).")
                                                     % (i, k, val))
                    v[k] = n
            v.setdefault("id", "Vehicle %d" % i)
            out.append(v)
        if not out:
            raise QgsProcessingException(tr("The vehicles table is empty."))
        if len(out) > MAX_VEHICLES:
            raise QgsProcessingException(tr("%d vehicles is over the limit of %d per run.") % (len(out), MAX_VEHICLES))
        return out

    def _write_outputs(self, parameters, context, src, wgs84, depot, by_label, result, feedback):
        src_fields = src.fields()

        stop_fields = QgsFields(src_fields)
        for name, typ in (("route_vehicle", compat.F_STRING), ("route_driver", compat.F_STRING),
                          ("route_seq", compat.F_INT), ("route_arrive", compat.F_STRING),
                          ("route_load", compat.F_DOUBLE), ("route_load2", compat.F_DOUBLE),
                          ("route_load3", compat.F_DOUBLE), ("route_stop_id", compat.F_STRING)):
            stop_fields.append(_unique_field(stop_fields, name, typ))
        stops_sink, stops_id = self.parameterAsSink(parameters, self.OUT_STOPS, context,
                                                    stop_fields, compat.WKB_POINT, wgs84)

        route_fields = QgsFields()
        for name, typ in (("vehicle", compat.F_STRING), ("driver", compat.F_STRING),
                          ("stops", compat.F_INT), ("leave_depot", compat.F_STRING),
                          ("back_at_depot", compat.F_STRING), ("route_min", compat.F_DOUBLE),
                          ("load", compat.F_DOUBLE), ("shape", compat.F_STRING),
                          ("driver_link", compat.F_STRING), ("google_maps", compat.F_STRING)):
            route_fields.append(QgsField(name, typ))
        routes_sink, routes_id = self.parameterAsSink(parameters, self.OUT_ROUTES, context,
                                                      route_fields, compat.WKB_LINESTRING, wgs84)
        if stops_sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUT_STOPS))
        if routes_sink is None:
            raise QgsProcessingException(self.invalidSinkError(parameters, self.OUT_ROUTES))

        unserved_fields = QgsFields(src_fields)
        unserved_fields.append(_unique_field(unserved_fields, "route_stop_id", compat.F_STRING))
        unserved_fields.append(_unique_field(unserved_fields, "reason", compat.F_STRING))
        uns_sink, uns_id = self.parameterAsSink(parameters, self.OUT_UNSERVED, context,
                                                unserved_fields, compat.WKB_POINT, wgs84)

        depot_pt = QgsPointXY(depot["lon"], depot["lat"])
        straight = 0
        for r in result.get("routes") or []:
            vehicle = str(r.get("vehicle", ""))
            driver = r.get("driver")
            pts = [depot_pt]
            for s in r.get("sequence") or []:
                label = str(s.get("stop"))
                hit = by_label.get(label)
                if hit is None:
                    feedback.reportError(tr("Server returned an unknown stop '%s'; skipped.") % label)
                    continue
                f, pt = hit
                pts.append(pt)
                nf = QgsFeature(stop_fields)
                nf.setGeometry(QgsGeometry.fromPointXY(pt))
                attrs = list(f.attributes()) + [vehicle, driver, s.get("n"), s.get("arrive"),
                                                s.get("load_so_far"), s.get("load2_so_far"),
                                                s.get("load3_so_far"), label]
                nf.setAttributes(attrs)
                stops_sink.addFeature(nf, QgsFeatureSink.Flag.FastInsert)
            pts.append(depot_pt)

            line, shape = None, "straight"
            g = r.get("geometry")
            if isinstance(g, dict) and g.get("type") == "LineString" and g.get("coordinates"):
                line = QgsGeometry.fromPolylineXY([QgsPointXY(c[0], c[1]) for c in g["coordinates"]])
                shape = "road"
            if line is None:
                straight += 1
                line = QgsGeometry.fromPolylineXY(pts)
            gm = r.get("google_maps")
            if isinstance(gm, list):
                gm = " ".join(gm)
            rf = QgsFeature(route_fields)
            rf.setGeometry(line)
            rf.setAttributes([vehicle, driver, r.get("stops"), r.get("leave_depot"),
                              r.get("back_at_depot"), r.get("route_minutes"), r.get("load"),
                              shape, r.get("driver_link"), gm])
            routes_sink.addFeature(rf, QgsFeatureSink.Flag.FastInsert)
        if straight and self.parameterAsBoolean(parameters, self.ROAD_SHAPES, context):
            feedback.reportError(tr("%d route(s) drawn as straight lines: the road shape could not be fetched.") % straight)

        for u in result.get("unserved") or []:
            label = str(u.get("stop") if isinstance(u, dict) else u)
            reason = (u.get("reason") if isinstance(u, dict) else None) or ""
            hit = by_label.get(label)
            if hit is None:
                continue
            f, pt = hit
            if uns_sink is not None:
                nf = QgsFeature(unserved_fields)
                nf.setGeometry(QgsGeometry.fromPointXY(pt))
                nf.setAttributes(list(f.attributes()) + [label, reason])
                uns_sink.addFeature(nf, QgsFeatureSink.Flag.FastInsert)
            feedback.reportError(tr("Not served: %s %s") % (label, reason))

        out = {self.OUT_STOPS: stops_id, self.OUT_ROUTES: routes_id}
        if uns_id:
            out[self.OUT_UNSERVED] = uns_id
        return out


# ---------------------------------------------------------------- utilities
def _point_of(feature, xf):
    g = feature.geometry()
    if g is None or g.isNull() or g.isEmpty():
        return None
    g = QgsGeometry(g)
    if g.isMultipart():
        parts = g.asMultiPoint()
        if not parts:
            return None
        g = QgsGeometry.fromPointXY(parts[0])
    try:
        g.transform(xf)
    except Exception:
        return None
    p = g.asPoint()
    return QgsPointXY(p.x(), p.y())


def _num(v):
    if compat.is_null(v):
        return None
    try:
        s = str(v).strip().replace(",", ".") if isinstance(v, str) else v
        if s == "":
            return None
        n = float(s)
        return int(n) if n.is_integer() else n
    except (TypeError, ValueError):
        return None


def _clock(v):
    """Field value -> what the API accepts: 'HH:MM' text or minutes after midnight."""
    if compat.is_null(v):
        return None
    if isinstance(v, QTime):
        return v.toString("HH:mm") if v.isValid() else None
    if isinstance(v, QDateTime):
        return v.time().toString("HH:mm") if v.isValid() else None
    if isinstance(v, QDate):
        return None
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip()
    return s or None


def _unique_field(fields, name, typ):
    n, i = name, 2
    while fields.indexOf(n) >= 0:
        n = "%s_%d" % (name, i)
        i += 1
    return QgsField(n, typ)
