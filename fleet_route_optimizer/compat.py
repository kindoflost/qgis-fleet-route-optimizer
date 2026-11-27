# -*- coding: utf-8 -*-
"""Enum shims so one codebase runs on QGIS 3.34 LTR (Qt5) and QGIS 4 (Qt6).

QGIS 3.36+ moved many enums to `Qgis.*`; QGIS 4 drops the old spellings.
Qt6 / PyQt6 drops `QVariant.Type`, so field types use QMetaType where QGIS
accepts it (3.38+).
"""

from qgis.core import Qgis, QgsProcessing, QgsProcessingParameterDefinition, \
    QgsProcessingParameterField, QgsProcessingParameterNumber, QgsWkbTypes


def _pick(new, old_owner, old_name):
    """Return `new()` if it resolves, else getattr(old_owner, old_name)."""
    try:
        return new()
    except AttributeError:
        return getattr(old_owner, old_name)


# Processing source types
TYPE_POINT = _pick(lambda: Qgis.ProcessingSourceType.VectorPoint, QgsProcessing, "TypeVectorPoint")
TYPE_VECTOR_ANY = _pick(lambda: Qgis.ProcessingSourceType.Vector, QgsProcessing, "TypeVector")

# Parameter flags / types
FLAG_ADVANCED = _pick(lambda: Qgis.ProcessingParameterFlag.Advanced,
                      QgsProcessingParameterDefinition, "FlagAdvanced")
NUM_INTEGER = _pick(lambda: Qgis.ProcessingNumberParameterType.Integer,
                    QgsProcessingParameterNumber, "Integer")
NUM_DOUBLE = _pick(lambda: Qgis.ProcessingNumberParameterType.Double,
                   QgsProcessingParameterNumber, "Double")
FIELD_ANY = _pick(lambda: Qgis.ProcessingFieldParameterDataType.Any,
                  QgsProcessingParameterField, "Any")
FIELD_NUMERIC = _pick(lambda: Qgis.ProcessingFieldParameterDataType.Numeric,
                      QgsProcessingParameterField, "Numeric")

# Geometry types
WKB_POINT = _pick(lambda: Qgis.WkbType.Point, QgsWkbTypes, "Point")
WKB_LINESTRING = _pick(lambda: Qgis.WkbType.LineString, QgsWkbTypes, "LineString")

# Field types
if Qgis.QGIS_VERSION_INT >= 33800:
    from qgis.PyQt.QtCore import QMetaType
    F_STRING = QMetaType.Type.QString
    F_INT = QMetaType.Type.Int
    F_DOUBLE = QMetaType.Type.Double
else:
    from qgis.PyQt.QtCore import QVariant
    F_STRING = QVariant.String
    F_INT = QVariant.Int
    F_DOUBLE = QVariant.Double


def is_null(value):
    """True for None and for QGIS NULL (a null QVariant under Qt5)."""
    if value is None:
        return True
    is_null_fn = getattr(value, "isNull", None)
    if callable(is_null_fn) and type(value).__name__ == "QVariant":
        return is_null_fn()
    return False
