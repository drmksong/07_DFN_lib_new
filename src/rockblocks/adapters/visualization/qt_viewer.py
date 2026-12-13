"""Optional PyQt6 + pyvistaqt 3D viewer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from rockblocks.adapters.visualization.export import (
    VisualizationMeshBundle,
    VisualizationMeshLayer,
)
from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import BlockLineageEntry
from rockblocks.domain.results import OperationResult
import numpy as np

@dataclass(frozen=True, slots=True)
class QtViewerHandle:
    application: object
    window: object
    plotter: object


def _missing_dependency(code: str, package: str) -> OperationResult:
    return OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code=code,
                severity=Severity.ERROR,
                stage="adapters.visualization.qt_viewer",
                message=(
                    f"Optional Qt 3D viewer dependency is unavailable: {package}. "
                    "Install PyQt6 and pyvistaqt for the in-app viewer."
                ),
            ),
        ),
    )


def _numeric_scalar_name(layer: VisualizationMeshLayer) -> str | None:
    preferred = {
        "blocks": "block_volume_m3",
        "boundary_interfaces": "boundary_role_code",
        "fracture_patches": "fracture_patch_role_code",
    }
    candidate = preferred.get(layer.name)
    if candidate is not None and candidate in layer.cell_scalars:
        values = layer.cell_scalars[candidate]
        if values and all(isinstance(value, (int, float)) for value in values):
            return candidate
    for scalar_name, values in layer.cell_scalars.items():
        if values and all(isinstance(value, (int, float)) for value in values):
            return scalar_name
    return None


def launch_qt_viewer(
    bundle: VisualizationMeshBundle,
    *,
    show: bool = True,
    run_app: bool = True,
    window_title: str = "RockBlocks 3D Viewer",
) -> OperationResult[QtViewerHandle]:
    """Lazy-load optional Qt/PyVista packages and open a 3D viewer."""
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import (
            QApplication,
            QCheckBox,
            QComboBox,
            QHBoxLayout,
            QLabel,
            QMainWindow,
            QSlider,
            QVBoxLayout,
            QWidget,
        )
    except ImportError as exc:
        return _missing_dependency(
            "QT_DEPENDENCY_MISSING",
            f"PyQt6 ({exc})",
        )

    try:
        from pyvistaqt import QtInteractor
    except ImportError as exc:
        return _missing_dependency(
            "PYVISTAQT_DEPENDENCY_MISSING",
            f"pyvistaqt ({exc})",
        )

    try:
        import pyvista as pv
    except ImportError as exc:
        return _missing_dependency(
            "PYVISTA_DEPENDENCY_MISSING",
            f"pyvista ({exc})",
        )

    application = QApplication.instance() or QApplication([])

    class ViewerWindow(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle(window_title)
            central = QWidget()
            layout = QVBoxLayout(central)

            controls = QHBoxLayout()
            controls.addWidget(QLabel("Colormap"))
            colormap = QComboBox()
            colormap.addItems(
                ("viridis", "turbo", "jet", "coolwarm", "gray")
            )
            controls.addWidget(colormap)
            controls.addWidget(QLabel("Opacity"))
            opacity_slider = QSlider(Qt.Orientation.Horizontal)
            opacity_slider.setRange(5, 100)
            opacity_slider.setValue(100)
            opacity_slider.setFixedWidth(140)
            opacity_label = QLabel("100%")
            controls.addWidget(opacity_slider)
            controls.addWidget(opacity_label)
            controls_widget = QWidget()
            controls_widget.setLayout(controls)
            layout.addWidget(controls_widget)

            self.plotter = QtInteractor(self)
            layout.addWidget(self.plotter.interactor)
            central.setLayout(layout)
            self.setCentralWidget(central)

            self._actors: dict[str, object] = {}
            self._checkboxes: dict[str, QCheckBox] = {}
            self._colormap = colormap
            self._opacity_slider = opacity_slider
            self._opacity_label = opacity_label

            for layer in bundle.layers:
                checkbox = QCheckBox(layer.name)
                checkbox.setChecked(True)
                checkbox.toggled.connect(
                    lambda checked, layer_name=layer.name: self._set_visible(
                        layer_name,
                        checked,
                    )
                )
                layout.insertWidget(
                    layout.count() - 1,
                    checkbox,
                )
                self._checkboxes[layer.name] = checkbox

            colormap.currentTextChanged.connect(
                lambda _: self._refresh_colors()
            )
            opacity_slider.valueChanged.connect(self._on_opacity_changed)
            self._layers = {
                layer.name: layer
                for layer in bundle.layers
            }
            self._refresh_colors(reset_camera=True)

        def _polydata(self, layer: VisualizationMeshLayer) -> object:
            if len(layer.triangles) == 0:
                return pv.PolyData()
            flat_faces = [
                component
                for triangle in layer.triangles
                for component in (3, triangle[0], triangle[1], triangle[2])
            ]
            faces = np.asarray(flat_faces, dtype=np.int64)
            polydata = pv.PolyData(
                np.asarray(layer.points, dtype=np.float64),
                faces,
            )
            scalar_name = _numeric_scalar_name(layer)
            if scalar_name is not None:
                values = layer.cell_scalars[scalar_name]
                numeric_values = np.asarray(values, dtype=np.float64)
                polydata.cell_data.set_scalars(
                    numeric_values,
                    scalar_name,
                )
            return polydata

        def _opacity(self) -> float:
            return float(self._opacity_slider.value()) / 100.0

        def _on_opacity_changed(self, value: int) -> None:
            self._opacity_label.setText(f"{value}%")
            opacity = float(value) / 100.0
            for actor in self._actors.values():
                if hasattr(actor, "GetProperty"):
                    actor.GetProperty().SetOpacity(opacity)
            self.plotter.render()

        def _add_layer_actor(self, layer_name: str) -> None:
            existing = self._actors.pop(layer_name, None)
            if existing is not None:
                self.plotter.remove_actor(existing)
            layer = self._layers.get(layer_name)
            if layer is None:
                return
            polydata = self._polydata(layer)
            if polydata.n_cells == 0:
                return
            scalar_name = _numeric_scalar_name(layer)
            actor = self.plotter.add_mesh(
                polydata,
                scalars=scalar_name,
                cmap=self._colormap.currentText(),
                show_edges=True,
                opacity=self._opacity(),
            )
            self._actors[layer_name] = actor

        def _set_visible(self, layer_name: str, visible: bool) -> None:
            existing = self._actors.pop(layer_name, None)
            if existing is not None:
                self.plotter.remove_actor(existing)
            if visible:
                self._add_layer_actor(layer_name)
            self.plotter.render()

        def _refresh_colors(self, *, reset_camera: bool = False) -> None:
            for layer_name, checkbox in self._checkboxes.items():
                if checkbox.isChecked():
                    self._add_layer_actor(layer_name)
            if reset_camera:
                self.plotter.reset_camera()
            self.plotter.render()

        def closeEvent(self, event: object) -> None:
            self.plotter.close()
            super().closeEvent(event)

    window = ViewerWindow()
    if show:
        window.show()
    handle = QtViewerHandle(
        application=application,
        window=window,
        plotter=window.plotter,
    )
    if run_app:
        application.exec()
    return OperationResult.ok(handle)


def build_qt_viewer_bundle(
    system: CandidateBlockSystem | ValidatedBlockSystem,
    *,
    embedding: FractureEmbeddingResult | None = None,
    lineage: Sequence[BlockLineageEntry] = (),
) -> VisualizationMeshBundle:
    from rockblocks.adapters.visualization.export import (
        build_visualization_mesh_bundle,
    )

    return build_visualization_mesh_bundle(
        system,
        embedding=embedding,
        lineage=lineage,
    )
