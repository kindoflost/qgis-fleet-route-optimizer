# -*- coding: utf-8 -*-
"""HTTP transport through QGIS's network stack (respects the user's QGIS
proxy / SSL settings, safe from a Processing background thread)."""

from qgis.core import QgsBlockingNetworkRequest
from qgis.PyQt.QtCore import QByteArray, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from .api_client import ApiError

try:  # Qt6 scoped enum, also accepted by PyQt5 >= 5.11
    _STATUS_ATTR = QNetworkRequest.Attribute.HttpStatusCodeAttribute
except AttributeError:  # pragma: no cover
    _STATUS_ATTR = QNetworkRequest.HttpStatusCodeAttribute

_WANTED_HEADERS = (b"Retry-After", b"Content-Type")


def make_transport(feedback=None):
    def transport(method, url, headers, body):
        req = QNetworkRequest(QUrl(url))
        for k, v in headers.items():
            req.setRawHeader(k.encode("ascii"), v.encode("utf-8"))
        br = QgsBlockingNetworkRequest()
        if method == "GET":
            br.get(req, True, feedback)
        else:
            br.post(req, QByteArray(body or b""), True, feedback)
        reply = br.reply()
        status = reply.attribute(_STATUS_ATTR)
        if status is None or (hasattr(status, "isNull") and status.isNull()):
            raise ApiError("Could not reach %s: %s" % (url, br.errorMessage() or "network error"))
        out_headers = {}
        for name in _WANTED_HEADERS:
            if reply.hasRawHeader(name):
                out_headers[name.decode().lower()] = bytes(reply.rawHeader(name)).decode("latin-1")
        return int(status), out_headers, bytes(reply.content())
    return transport
