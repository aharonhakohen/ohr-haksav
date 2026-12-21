# -*- coding: utf-8 -*-
"""
TorahNotesOCR - Document Image Viewer (v1.6)
QGraphicsView supporting:
- Inviting empty-state drag-and-drop prompt when no page is loaded
- Ctrl+Wheel zoom (plain Wheel scrolls naturally!)
- Escape-to-cancel Region-of-Interest lasso selection
- Pan, zoom, fit-to-window, fit-to-width, 90-degree rotations, Ink contrast enhancement
- Synchronized OCR line bounding box overlays
"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QGraphicsView, QGraphicsScene, QLabel, QMenu, QVBoxLayout, QWidget
)
from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import (
    QAction, QPixmap, QImage, QPainter, QColor, QPen, QBrush,
    QWheelEvent, QMouseEvent, QKeyEvent
)
from PIL import Image, ImageEnhance, ImageOps

from core.ocr_engine import to_rgb_white_bg
from ui.i18n import t


class DocumentViewer(QGraphicsView):
    zoom_changed = pyqtSignal(float)
    line_clicked = pyqtSignal(int)
    remove_line_requested = pyqtSignal(int)
    region_selected = pyqtSignal(tuple)       # (x, y, w, h) in displayed image pixels
    selection_mode_changed = pyqtSignal(bool) # notifies toolbar checkable button

    MIN_ZOOM = 0.10
    MAX_ZOOM = 12.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)

        # Rendering options
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        # State
        self.current_pil_img = None
        self.preview_override_img = None
        self.pixmap_item = None
        self.rotation_angle = 0
        self.contrast_enhanced = False
        self.bounding_boxes = []
        self.box_metadata = []
        self.rect_items = []
        self._selected_line_idx = -1
        self._current_zoom = 1.0

        # ROI Lasso Selection State
        self._selection_mode = False
        self._sel_origin = None
        self._sel_rect_item = None

        # Inviting Empty-State Overlay (mouse-transparent so drag-and-drop passes right through!)
        self._empty_overlay = QWidget(self.viewport())
        self._empty_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._empty_overlay.setStyleSheet("background: transparent;")
        ov_lay = QVBoxLayout(self._empty_overlay)
        ov_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_lay.setSpacing(6)

        self._lbl_empty_icon = QLabel("📄")
        self._lbl_empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_empty_icon.setStyleSheet("font-size: 40px; background: transparent;")
        ov_lay.addWidget(self._lbl_empty_icon)

        self._lbl_empty_title = QLabel(t("viewer_empty_title"))
        self._lbl_empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_empty_title.setProperty("role", "heading")
        self._lbl_empty_title.setWordWrap(True)
        ov_lay.addWidget(self._lbl_empty_title)

        self._lbl_empty_sub = QLabel(t("viewer_empty_sub"))
        self._lbl_empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lbl_empty_sub.setProperty("role", "muted")
        self._lbl_empty_sub.setWordWrap(True)
        ov_lay.addWidget(self._lbl_empty_sub)

        self._update_empty_overlay()

    def retranslate_ui(self):
        self._lbl_empty_title.setText(t("viewer_empty_title"))
        self._lbl_empty_sub.setText(t("viewer_empty_sub"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._empty_overlay.setGeometry(self.viewport().rect())

    def _update_empty_overlay(self):
        has_img = self.pixmap_item is not None
        self._empty_overlay.setVisible(not has_img)
        if not has_img:
            self._empty_overlay.setGeometry(self.viewport().rect())

    def clear_image(self):
        """Resets viewer to the inviting empty state."""
        self.set_selection_mode(False)
        self.current_pil_img = None
        self.preview_override_img = None
        self.pixmap_item = None
        self.rotation_angle = 0
        self.contrast_enhanced = False
        self.bounding_boxes = []
        self.box_metadata = []
        self.rect_items.clear()
        self._selected_line_idx = -1
        self._sel_rect_item = None
        self.scene.clear()
        self.resetTransform()
        self._current_zoom = 1.0
        self.zoom_changed.emit(self._current_zoom)
        self._update_empty_overlay()

    def set_selection_mode(self, enabled: bool):
        """Enables or disables lasso region-of-interest drawing mode."""
        new_val = bool(enabled)
        changed = (self._selection_mode != new_val)
        self._selection_mode = new_val
        if self._selection_mode:
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
            self.setFocus()
        else:
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.viewport().unsetCursor()
            self._clear_sel_rect()
        if changed:
            self.selection_mode_changed.emit(self._selection_mode)

    def is_selection_mode(self) -> bool:
        return self._selection_mode

    def _clear_sel_rect(self):
        if self._sel_rect_item is not None:
            try:
                self.scene.removeItem(self._sel_rect_item)
            except Exception:
                pass
            self._sel_rect_item = None
        self._sel_origin = None

    def load_image(self, pil_image: Image.Image, rotation: int = 0):
        """Loads a PIL image into the graphics scene."""
        self.set_selection_mode(False)
        self.current_pil_img = ImageOps.exif_transpose(pil_image).copy()
        self.preview_override_img = None
        self.rotation_angle = rotation
        self.contrast_enhanced = False
        self.bounding_boxes = []
        self.box_metadata = []
        self._selected_line_idx = -1
        self._update_display()
        self.fit_to_window()

    def set_preview_override(self, pil_image):
        """Displays an already-oriented temporary cleaned preview without losing raw image or boxes."""
        self.preview_override_img = pil_image.copy() if pil_image is not None else None
        self._update_display()

    def _update_display(self):
        """Applies rotation, contrast, and converts PIL to QPixmap."""
        if self.current_pil_img is None:
            self._update_empty_overlay()
            return

        if self.preview_override_img is not None:
            img = self.preview_override_img.copy()
        else:
            img = self.current_pil_img.copy()
            if self.rotation_angle % 360 != 0:
                img = img.rotate(-self.rotation_angle, expand=True)

        if self.contrast_enhanced:
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(1.6)
            sharpener = ImageEnhance.Sharpness(img)
            img = sharpener.enhance(1.3)

        if img.mode != "RGB":
            img = to_rgb_white_bg(img)
        data = img.tobytes("raw", "RGB")
        qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()
        pixmap = QPixmap.fromImage(qimg)

        self.scene.clear()
        self.rect_items.clear()
        self._sel_rect_item = None
        self.pixmap_item = self.scene.addPixmap(pixmap)
        self.scene.setSceneRect(QRectF(pixmap.rect()))
        self._update_empty_overlay()

        self._render_bounding_boxes()

    def rotate_cw(self):
        self.rotation_angle = (self.rotation_angle + 90) % 360
        self._update_display()

    def rotate_ccw(self):
        self.rotation_angle = (self.rotation_angle - 90) % 360
        self._update_display()

    def toggle_contrast(self) -> bool:
        self.contrast_enhanced = not self.contrast_enhanced
        self._update_display()
        return self.contrast_enhanced

    def fit_to_window(self):
        if self.pixmap_item is None:
            return
        self.resetTransform()
        rect = self.scene.sceneRect()
        if rect.width() > 0 and rect.height() > 0:
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
            self._current_zoom = self.transform().m11()
            self.zoom_changed.emit(self._current_zoom)

    def fit_to_width(self):
        if self.pixmap_item is None:
            return
        self.resetTransform()
        rect = self.scene.sceneRect()
        vw = self.viewport().width() - 20
        if rect.width() > 0 and vw > 0:
            factor = max(self.MIN_ZOOM, min(self.MAX_ZOOM, vw / rect.width()))
            self.scale(factor, factor)
            self._current_zoom = factor
            self.zoom_changed.emit(self._current_zoom)

    def _apply_zoom_factor(self, factor: float):
        if self.pixmap_item is None:
            return
        cur = self.transform().m11()
        target = max(self.MIN_ZOOM, min(self.MAX_ZOOM, cur * factor))
        actual_factor = target / max(cur, 1e-6)
        self.scale(actual_factor, actual_factor)
        self._current_zoom = self.transform().m11()
        self.zoom_changed.emit(self._current_zoom)

    def zoom_in(self):
        self._apply_zoom_factor(1.25)

    def zoom_out(self):
        self._apply_zoom_factor(0.8)

    def wheelEvent(self, event: QWheelEvent):
        """Ctrl+Wheel zooms anchored at cursor; plain Wheel scrolls vertically."""
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 0.87
            self._apply_zoom_factor(factor)
            event.accept()
        else:
            super().wheelEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Escape and self._selection_mode:
            self.set_selection_mode(False)
            event.accept()
            return
        super().keyPressEvent(event)

    @staticmethod
    def _is_low_conf_meta(meta: dict) -> bool:
        conf = float(meta.get("confidence", 1.0))
        lang = str(meta.get("language", "he") or "he")
        cutoff = 0.55 if lang == "en" else 0.75
        return conf < cutoff

    def _default_box_style(self, idx: int):
        meta = self.box_metadata[idx] if 0 <= idx < len(self.box_metadata) else {}
        if self._is_low_conf_meta(meta):
            pen = QPen(QColor(217, 85, 6, 240), 2, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            brush = QBrush(QColor(245, 130, 11, 30))
            return pen, brush
        pen = QPen(QColor(37, 99, 235, 185), 2)
        pen.setCosmetic(True)
        brush = QBrush(QColor(59, 130, 246, 20))
        return pen, brush

    def set_bounding_boxes(self, boxes: list):
        clean_boxes = []
        clean_meta = []
        for b in boxes:
            if isinstance(b, dict):
                if "box" in b and isinstance(b["box"], dict):
                    clean_boxes.append(b["box"])
                    clean_meta.append({
                        "confidence": float(b.get("confidence", 1.0)),
                        "language": b.get("language", "he"),
                    })
                elif "x" in b and "y" in b:
                    clean_boxes.append(b)
                    clean_meta.append({"confidence": 1.0, "language": "he"})
        self.bounding_boxes = clean_boxes
        self.box_metadata = clean_meta
        self._selected_line_idx = -1
        self._render_bounding_boxes()

    def _render_bounding_boxes(self):
        for item in self.rect_items:
            try:
                self.scene.removeItem(item)
            except Exception:
                pass
        self.rect_items.clear()

        for idx, box in enumerate(self.bounding_boxes):
            if isinstance(box, dict):
                x = box.get("x", 0)
                y = box.get("y", 0)
                w = box.get("w", 0)
                h = box.get("h", 0)
                pen, brush = self._default_box_style(idx)
                rect_item = self.scene.addRect(QRectF(x, y, w, h), pen, brush)
                meta = self.box_metadata[idx] if idx < len(self.box_metadata) else {}
                conf_pct = int(round(float(meta.get("confidence", 1.0)) * 100))
                uncertain_tag = " [Uncertain]" if self._is_low_conf_meta(meta) else ""
                rect_item.setToolTip(
                    f"Line {idx + 1} ({conf_pct}%){uncertain_tag} — Click to jump · Right-click to remove"
                )
                self.rect_items.append(rect_item)

    def highlight_line(self, line_index: int):
        self._selected_line_idx = line_index if 0 <= line_index < len(self.rect_items) else -1
        for idx, item in enumerate(self.rect_items):
            if idx == line_index:
                sel_pen = QPen(QColor(234, 88, 12, 255), 3)
                sel_pen.setCosmetic(True)
                item.setPen(sel_pen)
                item.setBrush(QBrush(QColor(251, 146, 60, 68)))
                self.centerOn(item)
            else:
                pen, brush = self._default_box_style(idx)
                item.setPen(pen)
                item.setBrush(brush)

    def mousePressEvent(self, event: QMouseEvent):
        if self._selection_mode and event.button() == Qt.MouseButton.LeftButton and self.pixmap_item is not None:
            self._clear_sel_rect()
            self._sel_origin = self.mapToScene(event.pos())
            pen = QPen(QColor(16, 185, 129, 255), 3, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            brush = QBrush(QColor(16, 185, 129, 45))
            self._sel_rect_item = self.scene.addRect(QRectF(self._sel_origin, self._sel_origin), pen, brush)
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton and self.rect_items and not self._selection_mode:
            scene_pos = self.mapToScene(event.pos())
            for idx, item in enumerate(self.rect_items):
                if item.rect().contains(scene_pos):
                    self.highlight_line(idx)
                    self.line_clicked.emit(idx)
                    menu = QMenu(self)
                    act_del = QAction(t("btn_remove_line"), menu)
                    act_del.triggered.connect(lambda checked=False, i=idx: self.remove_line_requested.emit(i))
                    menu.addAction(act_del)
                    menu.exec(event.globalPosition().toPoint())
                    event.accept()
                    return

        if event.button() == Qt.MouseButton.LeftButton and self.rect_items:
            scene_pos = self.mapToScene(event.pos())
            for idx, item in enumerate(self.rect_items):
                if item.rect().contains(scene_pos):
                    self.highlight_line(idx)
                    self.line_clicked.emit(idx)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._selection_mode and self._sel_origin is not None and self._sel_rect_item is not None:
            cur_pos = self.mapToScene(event.pos())
            rect = QRectF(self._sel_origin, cur_pos).normalized()
            self._sel_rect_item.setRect(rect)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._selection_mode and event.button() == Qt.MouseButton.LeftButton and self._sel_origin is not None:
            cur_pos = self.mapToScene(event.pos())
            rect = QRectF(self._sel_origin, cur_pos).normalized()
            self.set_selection_mode(False)
            if rect.width() >= 15 and rect.height() >= 10:
                self.region_selected.emit((int(rect.x()), int(rect.y()), int(rect.width()), int(rect.height())))
            event.accept()
            return
        super().mouseReleaseEvent(event)
