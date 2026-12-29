"""!
********************************************************************************
@file   dialog_payment_match.py
@brief  Dialog for confirming bank transactions that can not be matched reliably with a receipt.
********************************************************************************
"""

import logging
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from Source.Model.payment_matching import PaymentMatch, get_match_text
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)


class PaymentMatchDialog(QDialog):
    """!
    @brief Dialog for selecting the matches that shall be used. Nothing is selected by default.
    @param ui : main window
    @param matches : matches to confirm
    @param parent : parent window of the dialog
    """

    def __init__(self, ui: "MainWindow", matches: list[PaymentMatch], parent: QWidget | None = None) -> None:
        super().__init__(parent or ui)
        self.matches = matches
        self.setWindowTitle("Unsichere Zahlungen prüfen")
        self.resize(800, 400)
        ui.model.theme_manager.apply_dialog_theme(self)

        lbl_info = QLabel("Bei diesen Ausgaben passt der Betrag, aber Rechnungsnummer oder Handelspartner und Zeitraum nicht eindeutig.\n"
                          "Wählen Sie die Zahlungen aus, die zur Ausgabe gehören. Alle anderen bleiben unbezahlt.")
        lbl_info.setWordWrap(True)
        self.list_matches = QListWidget()
        self.list_matches.setWordWrap(True)
        for match in matches:
            item = QListWidgetItem(get_match_text(match))
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.list_matches.addItem(item)
        button_box = QDialogButtonBox()
        button_box.addButton("Ausgewählte zuordnen", QDialogButtonBox.ButtonRole.AcceptRole)
        button_box.addButton("Keine zuordnen", QDialogButtonBox.ButtonRole.RejectRole)
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(lbl_info)
        layout.addWidget(self.list_matches)
        layout.addWidget(button_box)

    def get_selected_matches(self) -> list[PaymentMatch]:
        """!
        @brief Show the dialog and get the selected matches.
        @return selected matches or an empty list if the dialog was canceled.
        """
        selected_matches = []
        if self.exec() == QDialog.DialogCode.Accepted:
            for i, match in enumerate(self.matches):
                item = self.list_matches.item(i)
                if (item is not None) and (item.checkState() == Qt.CheckState.Checked):
                    selected_matches.append(match)
        return selected_matches
