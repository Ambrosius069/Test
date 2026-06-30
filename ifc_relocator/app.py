"""PySide6 graphical interface for the IFC relocator.

The window lets the user:

* pick the model to relocate (the *target*),
* pick the model to read the location from (the *reference*),
* review / edit the location and rotation that will be applied,
* choose where to write the relocated model, and
* run the relocation.

Launch with ``python -m ifc_relocator`` or ``python -m ifc_relocator.app``.
"""

from __future__ import annotations

import os
import sys
import traceback
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QDoubleValidator, QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import core

IFC_FILTER = "IFC files (*.ifc);;All files (*)"


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------


class RelocateWorker(QThread):
    """Runs :func:`core.relocate_file` off the GUI thread."""

    succeeded = Signal(object)  # core.RelocationResult
    failed = Signal(str)

    def __init__(
        self,
        target_path: str,
        output_path: str,
        override: core.Georeference,
        include_true_north: bool,
        include_crs: bool,
        parent=None,
    ):
        super().__init__(parent)
        self._target_path = target_path
        self._output_path = output_path
        self._override = override
        self._include_true_north = include_true_north
        self._include_crs = include_crs

    def run(self) -> None:  # noqa: D401
        try:
            result = core.relocate_file(
                self._target_path,
                "",
                self._output_path,
                override=self._override,
                include_true_north=self._include_true_north,
                include_crs=self._include_crs,
            )
            self.succeeded.emit(result)
        except Exception:  # noqa: BLE001
            self.failed.emit(traceback.format_exc())


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


class RelocatorWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("IFC Relocator")
        self.resize(720, 760)
        self._worker: Optional[RelocateWorker] = None

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(10)

        layout.addWidget(self._build_files_group())
        layout.addWidget(self._build_location_group())
        layout.addWidget(self._build_crs_group())
        layout.addWidget(self._build_output_group())
        layout.addWidget(self._build_actions())
        layout.addWidget(self._build_log(), stretch=1)

        self._log("Select a model to relocate and a model to read the location from.")

    # -- widget construction -------------------------------------------------

    def _build_files_group(self) -> QGroupBox:
        box = QGroupBox("1. Input models")
        grid = QGridLayout(box)

        # Target (model to relocate)
        grid.addWidget(QLabel("Model to relocate:"), 0, 0)
        self.target_edit = QLineEdit()
        self.target_edit.setPlaceholderText("IFC file whose location will be changed")
        grid.addWidget(self.target_edit, 0, 1)
        target_btn = QPushButton("Browse…")
        target_btn.clicked.connect(self._browse_target)
        grid.addWidget(target_btn, 0, 2)
        self.target_info = QLabel("")
        self.target_info.setStyleSheet("color: gray;")
        grid.addWidget(self.target_info, 1, 1, 1, 2)

        # Reference (read location from)
        grid.addWidget(QLabel("Read location from:"), 2, 0)
        self.reference_edit = QLineEdit()
        self.reference_edit.setPlaceholderText("IFC file that holds the desired location")
        grid.addWidget(self.reference_edit, 2, 1)
        ref_btn = QPushButton("Browse…")
        ref_btn.clicked.connect(self._browse_reference)
        grid.addWidget(ref_btn, 2, 2)
        self.reference_info = QLabel("")
        self.reference_info.setStyleSheet("color: gray;")
        grid.addWidget(self.reference_info, 3, 1, 1, 2)

        grid.setColumnStretch(1, 1)
        return box

    def _build_location_group(self) -> QGroupBox:
        box = QGroupBox("2. Location and rotation to apply")
        outer = QVBoxLayout(box)

        hint = QLabel(
            "Read from the reference model. You may edit these values before "
            "relocating."
        )
        hint.setStyleSheet("color: gray;")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        grid = QGridLayout()

        def make_field(decimals_hint: str) -> QLineEdit:
            edit = QLineEdit("0.0")
            edit.setValidator(QDoubleValidator())
            edit.setPlaceholderText(decimals_hint)
            return edit

        self.eastings_edit = make_field("X / Easting")
        self.northings_edit = make_field("Y / Northing")
        self.height_edit = make_field("Z / Height")
        self.rotation_edit = make_field("degrees, anticlockwise +")
        self.scale_edit = make_field("1.0")
        self.scale_edit.setText("1.0")
        self.truenorth_edit = make_field("degrees, anticlockwise +")

        grid.addWidget(QLabel("Eastings (X):"), 0, 0)
        grid.addWidget(self.eastings_edit, 0, 1)
        grid.addWidget(QLabel("Northings (Y):"), 0, 2)
        grid.addWidget(self.northings_edit, 0, 3)

        grid.addWidget(QLabel("Height (Z):"), 1, 0)
        grid.addWidget(self.height_edit, 1, 1)
        grid.addWidget(QLabel("Scale:"), 1, 2)
        grid.addWidget(self.scale_edit, 1, 3)

        grid.addWidget(QLabel("Grid rotation (°):"), 2, 0)
        grid.addWidget(self.rotation_edit, 2, 1)

        self.truenorth_check = QCheckBox("True north (°):")
        self.truenorth_check.setChecked(True)
        self.truenorth_check.toggled.connect(self.truenorth_edit.setEnabled)
        grid.addWidget(self.truenorth_check, 2, 2)
        grid.addWidget(self.truenorth_edit, 2, 3)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        outer.addLayout(grid)
        return box

    def _build_crs_group(self) -> QGroupBox:
        box = QGroupBox("3. Projected CRS (optional)")
        outer = QVBoxLayout(box)

        self.crs_check = QCheckBox("Copy the projected CRS onto the relocated model")
        self.crs_check.setChecked(True)
        outer.addWidget(self.crs_check)

        form = QFormLayout()
        self.crs_name_edit = QLineEdit()
        self.crs_name_edit.setPlaceholderText("e.g. EPSG:25832")
        self.crs_datum_edit = QLineEdit()
        self.crs_datum_edit.setPlaceholderText("e.g. ETRS89")
        self.crs_vdatum_edit = QLineEdit()
        self.crs_projection_edit = QLineEdit()
        self.crs_projection_edit.setPlaceholderText("e.g. UTM")
        self.crs_zone_edit = QLineEdit()
        self.crs_zone_edit.setPlaceholderText("e.g. 32N")
        form.addRow("Name:", self.crs_name_edit)
        form.addRow("Geodetic datum:", self.crs_datum_edit)
        form.addRow("Vertical datum:", self.crs_vdatum_edit)
        form.addRow("Map projection:", self.crs_projection_edit)
        form.addRow("Map zone:", self.crs_zone_edit)
        outer.addLayout(form)

        self.crs_check.toggled.connect(self._toggle_crs_fields)
        return box

    def _build_output_group(self) -> QGroupBox:
        box = QGroupBox("4. Output")
        grid = QGridLayout(box)
        grid.addWidget(QLabel("Save relocated model as:"), 0, 0)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Destination .ifc file")
        grid.addWidget(self.output_edit, 0, 1)
        out_btn = QPushButton("Browse…")
        out_btn.clicked.connect(self._browse_output)
        grid.addWidget(out_btn, 0, 2)
        grid.setColumnStretch(1, 1)
        return box

    def _build_actions(self) -> QWidget:
        wrap = QFrame()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        self.relocate_btn = QPushButton("Relocate")
        self.relocate_btn.setMinimumHeight(36)
        font = QFont()
        font.setBold(True)
        self.relocate_btn.setFont(font)
        self.relocate_btn.clicked.connect(self._relocate)
        row.addStretch(1)
        row.addWidget(self.relocate_btn)
        return wrap

    def _build_log(self) -> QGroupBox:
        box = QGroupBox("Log")
        layout = QVBoxLayout(box)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(QFont("monospace"))
        layout.addWidget(self.log_view)
        return box

    # -- browsing ------------------------------------------------------------

    def _browse_target(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select model to relocate", "", IFC_FILTER)
        if path:
            self.target_edit.setText(path)
            self._on_target_chosen(path)

    def _browse_reference(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select reference model", "", IFC_FILTER)
        if path:
            self.reference_edit.setText(path)
            self._on_reference_chosen(path)

    def _browse_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save relocated model", "", IFC_FILTER)
        if path:
            if not path.lower().endswith(".ifc"):
                path += ".ifc"
            self.output_edit.setText(path)

    # -- reactions to file selection ----------------------------------------

    def _on_target_chosen(self, path: str) -> None:
        if not self.output_edit.text().strip():
            base, ext = os.path.splitext(path)
            self.output_edit.setText(f"{base}_relocated{ext or '.ifc'}")
        try:
            geo = core.read_georeference_from_path(path)
        except Exception as exc:  # noqa: BLE001
            self.target_info.setText("Could not read file.")
            self._log(f"ERROR reading target: {exc}")
            return
        self.target_info.setText(self._one_line(geo, "current location"))
        self._log(f"Loaded target '{os.path.basename(path)}'.")
        self._log(geo.summary())

    def _on_reference_chosen(self, path: str) -> None:
        try:
            geo = core.read_georeference_from_path(path)
        except Exception as exc:  # noqa: BLE001
            self.reference_info.setText("Could not read file.")
            self._log(f"ERROR reading reference: {exc}")
            return
        self.reference_info.setText(self._one_line(geo, "location"))
        self._populate_from_geo(geo)
        self._log(f"Read location from '{os.path.basename(path)}'.")
        self._log(geo.summary())
        if not geo.is_located():
            self._log(
                "Note: this model is not formally georeferenced; the values "
                "above are a best-effort fallback."
            )

    def _populate_from_geo(self, geo: core.Georeference) -> None:
        self.eastings_edit.setText(_fmt(geo.eastings))
        self.northings_edit.setText(_fmt(geo.northings))
        self.height_edit.setText(_fmt(geo.orthogonal_height))
        self.rotation_edit.setText(_fmt(geo.rotation))
        self.scale_edit.setText(_fmt(geo.scale))
        if geo.true_north is not None:
            self.truenorth_check.setChecked(True)
            self.truenorth_edit.setText(_fmt(geo.true_north))
        else:
            self.truenorth_check.setChecked(False)
        self.crs_name_edit.setText(geo.crs.name or "")
        self.crs_datum_edit.setText(geo.crs.geodetic_datum or "")
        self.crs_vdatum_edit.setText(geo.crs.vertical_datum or "")
        self.crs_projection_edit.setText(geo.crs.map_projection or "")
        self.crs_zone_edit.setText(geo.crs.map_zone or "")

    # -- relocation ----------------------------------------------------------

    def _collect_override(self) -> Optional[core.Georeference]:
        try:
            eastings = _parse_float(self.eastings_edit.text())
            northings = _parse_float(self.northings_edit.text())
            height = _parse_float(self.height_edit.text())
            rotation = _parse_float(self.rotation_edit.text())
            scale = _parse_float(self.scale_edit.text(), default=1.0)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid value", f"Please check the location fields:\n{exc}")
            return None

        true_north = None
        if self.truenorth_check.isChecked():
            try:
                true_north = _parse_float(self.truenorth_edit.text())
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid value", f"Please check true north:\n{exc}")
                return None

        crs = core.ProjectedCRS()
        if self.crs_check.isChecked():
            crs = core.ProjectedCRS(
                name=self.crs_name_edit.text().strip() or None,
                geodetic_datum=self.crs_datum_edit.text().strip() or None,
                vertical_datum=self.crs_vdatum_edit.text().strip() or None,
                map_projection=self.crs_projection_edit.text().strip() or None,
                map_zone=self.crs_zone_edit.text().strip() or None,
            )

        return core.Georeference.from_rotation(
            eastings=eastings,
            northings=northings,
            orthogonal_height=height,
            rotation=rotation,
            scale=scale,
            true_north=true_north,
            crs=crs,
        )

    def _relocate(self) -> None:
        target = self.target_edit.text().strip()
        output = self.output_edit.text().strip()
        if not target or not os.path.isfile(target):
            QMessageBox.warning(self, "Missing target", "Please select a valid model to relocate.")
            return
        if not output:
            QMessageBox.warning(self, "Missing output", "Please choose where to save the result.")
            return
        if os.path.abspath(output) == os.path.abspath(target):
            QMessageBox.warning(
                self, "Same file",
                "The output must be different from the model being relocated.",
            )
            return

        override = self._collect_override()
        if override is None:
            return

        self.relocate_btn.setEnabled(False)
        self._log("\n--- Relocating ---")
        self._worker = RelocateWorker(
            target_path=target,
            output_path=output,
            override=override,
            include_true_north=self.truenorth_check.isChecked(),
            include_crs=self.crs_check.isChecked(),
        )
        self._worker.succeeded.connect(self._on_success)
        self._worker.failed.connect(self._on_failure)
        self._worker.finished.connect(lambda: self.relocate_btn.setEnabled(True))
        self._worker.start()

    def _on_success(self, result: core.RelocationResult) -> None:
        for message in result.messages:
            self._log(message)
        self._log("\nRelocated model location:")
        self._log(result.after.summary())
        self._log("--- Done ---")
        QMessageBox.information(
            self, "Relocation complete",
            f"Saved relocated model to:\n{result.output_path}",
        )

    def _on_failure(self, tb: str) -> None:
        self._log("ERROR during relocation:")
        self._log(tb)
        QMessageBox.critical(self, "Relocation failed", "See the log for details.")

    # -- helpers -------------------------------------------------------------

    def _toggle_crs_fields(self, enabled: bool) -> None:
        for widget in (
            self.crs_name_edit, self.crs_datum_edit, self.crs_vdatum_edit,
            self.crs_projection_edit, self.crs_zone_edit,
        ):
            widget.setEnabled(enabled)

    def _one_line(self, geo: core.Georeference, label: str) -> str:
        if not geo.is_located():
            return "No georeferencing found (treated as origin)."
        return (
            f"{label}: E={geo.eastings:.3f}  N={geo.northings:.3f}  "
            f"H={geo.orthogonal_height:.3f}  rot={geo.rotation:.3f}°  [{geo.source}]"
        )

    def _log(self, text: str) -> None:
        self.log_view.appendPlainText(text)


def _fmt(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".") if value else "0"


def _parse_float(text: str, default: Optional[float] = None) -> float:
    text = text.strip().replace(",", ".")
    if not text:
        if default is not None:
            return default
        raise ValueError("a number is required")
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"'{text}' is not a number") from None


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    window = RelocatorWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
