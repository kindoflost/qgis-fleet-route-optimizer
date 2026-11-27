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

try:
    _HTTP2_ATTR = QNetworkRequest.Attribute.Http2AllowedAttribute
except AttributeError:  # pragma: no cover
    _HTTP2_ATTR = getattr(QNetworkRequest, "Http2AllowedAttribute", None)

_WANTED_HEADERS = (b"Retry-After", b"Content-Type")


def make_transport(feedback=None):
    def send(method, url, headers, body):
        req = QNetworkRequest(QUrl(url))
        # Qt6 turns HTTP/2 on by default; a reused HTTP/2 connection after a
        # long-held request failed on Windows (QGIS 4.2.3) with "HTTP/2
        # protocol error". HTTP/1.1 is all this API needs.
        if _HTTP2_ATTR is not None:
            req.setAttribute(_HTTP2_ATTR, False)
        for k, v in headers.items():
            req.setRawHeader(k.encode("ascii"), v.encode("utf-8"))
        br = QgsBlockingNetworkRequest()
        if method == "GET":
            br.get(req, True, feedback)
        else:
            br.post(req, QByteArray(body or b""), True, feedback)
        return br

    def transport(method, url, headers, body):
        br = send(method, url, headers, body)
        reply = br.reply()
        status = reply.attribute(_STATUS_ATTR)
        if (status is None or (hasattr(status, "isNull") and status.isNull())) and method == "GET" \
                and not (feedback is not None and feedback.isCanceled()):
            br = send(method, url, headers, body)  # polls are safe to repeat once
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
