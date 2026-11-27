# -*- coding: utf-8 -*-
from qgis.core import QgsSettings
from qgis.PyQt.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QLabel,
                                 QLineEdit, QVBoxLayout)

from .algorithm import SETTINGS_KEY_API

try:
    _OK_CANCEL = QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    _PASSWORD = QLineEdit.EchoMode.Password
except AttributeError:  # pragma: no cover - very old PyQt5
    _OK_CANCEL = QDialogButtonBox.Ok | QDialogButtonBox.Cancel
    _PASSWORD = QLineEdit.Password


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fleet Route Optimizer - Settings")
        info = QLabel(
            "No key is needed: without one, runs are limited per IP address.<br>"
            "If you share an IP with many users (office, university) and hit the limit, "
            "ask for a free key at <a href='mailto:mario@kindoflost.com'>mario@kindoflost.com</a>.")
        info.setWordWrap(True)
        info.setOpenExternalLinks(True)
        self.key = QLineEdit(QgsSettings().value(SETTINGS_KEY_API, "") or "")
        self.key.setEchoMode(_PASSWORD)
        self.key.setPlaceholderText("optional")
        form = QFormLayout()
        form.addRow("API key", self.key)
        buttons = QDialogButtonBox(_OK_CANCEL)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(info)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _save(self):
        QgsSettings().setValue(SETTINGS_KEY_API, self.key.text().strip())
        self.accept()
