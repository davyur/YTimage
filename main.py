import sys
import os
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QPushButton, QFileDialog, QLabel,
                             QScrollArea, QGridLayout, QMenu, QAction,
                             QMessageBox, QInputDialog, QSizePolicy)
from PyQt5.QtGui import (QPixmap, QImage, QPainter, QFont, QColor)
from PyQt5.QtCore import (Qt, QSize, QThread, pyqtSignal, QMimeData, QUrl)
from PIL import Image
from pathlib import Path


# ============================================================
#  ПОТОКИ ЗАГРУЗКИ
# ============================================================

class ThumbnailLoader(QThread):
    """Загрузка миниатюры в отдельном потоке."""
    image_loaded = pyqtSignal(str, QPixmap)

    def __init__(self, file_path, size):
        super().__init__()
        self.file_path = file_path
        self.size = size

    def run(self):
        if self.isInterruptionRequested():
            return
        try:
            pixmap = QPixmap(self.file_path)
            if not pixmap.isNull() and not self.isInterruptionRequested():
                scaled = pixmap.scaled(self.size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.image_loaded.emit(self.file_path, scaled)
        except Exception as e:
            print(f"Thumbnail error {self.file_path}: {e}")


class FullImageLoader(QThread):
    """Загрузка полноразмерного фото."""
    image_loaded = pyqtSignal(str, QPixmap)

    def __init__(self, file_path):
        super().__init__()
        self.file_path = file_path

    def run(self):
        if self.isInterruptionRequested():
            return
        try:
            pixmap = QPixmap(self.file_path)
            if not self.isInterruptionRequested():
                self.image_loaded.emit(self.file_path, pixmap)
        except Exception as e:
            print(f"Full image error {self.file_path}: {e}")


# ============================================================
#  CANVAS — рисует фото в paintEvent, НЕ влияет на размер окна
# ============================================================

class ImageCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = None
        self._text = "⏳ Загрузка изображения..."
        self._cache = None
        self._cache_size = QSize()
        self.setMinimumSize(1, 1)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

    def set_pixmap(self, pixmap):
        self._pixmap = pixmap
        self._cache = None
        self.update()

    def set_text(self, text):
        self._text = text
        self._pixmap = None
        self._cache = None
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#1e1e1e"))

        if self._pixmap is None or self._pixmap.isNull():
            painter.setPen(QColor("#888888"))
            f = QFont()
            f.setPointSize(14)
            painter.setFont(f)
            painter.drawText(self.rect(), Qt.AlignCenter, self._text)
            return

        if self._cache is None or self._cache_size != self.size():
            self._cache = self._pixmap.scaled(
                self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self._cache_size = self.size()

        x = (self.width() - self._cache.width()) // 2
        y = (self.height() - self._cache.height()) // 2
        painter.drawPixmap(x, y, self._cache)


# ============================================================
#  ОКНО ПРОСМОТРА (отдельное окно)
# ============================================================

class ImageViewer(QWidget):
    def __init__(self, image_path, all_images, current_index):
        super().__init__(None)  # parent=None -> независимое окно
        self.all_images = all_images
        self.current_index = current_index
        self.image_path = image_path
        self._loaders = []

        self.setWindowTitle("YTimage")
        self.resize(1200, 800)
        self.setStyleSheet("""
            QWidget { background-color: #1e1e1e; }
            QLabel { color: #ffffff; font-size: 15px; padding: 8px; background: transparent; }
            QPushButton {
                background-color: #2d2d2d; color: white; border: none;
                padding: 10px 18px; border-radius: 6px; font-size: 14px;
            }
            QPushButton:hover { background-color: #3d3d3d; }
            QPushButton:pressed { background-color: #0078d4; }
            QPushButton#navButton {
                background-color: #2a2a2a; border-radius: 32px;
                font-size: 22px; font-weight: bold; padding: 0;
            }
            QPushButton#navButton:hover { background-color: #0078d4; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- верхняя панель ---
        top = QHBoxLayout()
        self.file_label = QLabel()
        top.addWidget(self.file_label, stretch=1)
        close_btn = QPushButton("✕ Закрыть")
        close_btn.clicked.connect(self.close)
        top.addWidget(close_btn)
        root.addLayout(top)

        # --- центр: ◀ [фото] ▶ ---
        center = QHBoxLayout()
        center.setContentsMargins(12, 8, 12, 12)
        center.setSpacing(12)

        self.prev_btn = QPushButton("◀")
        self.prev_btn.setObjectName("navButton")
        self.prev_btn.setFixedSize(64, 64)
        self.prev_btn.setFocusPolicy(Qt.NoFocus)
        self.prev_btn.clicked.connect(self.prev_image)
        center.addWidget(self.prev_btn, alignment=Qt.AlignVCenter)

        self.canvas = ImageCanvas()
        center.addWidget(self.canvas, stretch=1)

        self.next_btn = QPushButton("▶")
        self.next_btn.setObjectName("navButton")
        self.next_btn.setFixedSize(64, 64)
        self.next_btn.setFocusPolicy(Qt.NoFocus)
        self.next_btn.clicked.connect(self.next_image)
        center.addWidget(self.next_btn, alignment=Qt.AlignVCenter)

        root.addLayout(center, stretch=1)

        self.setFocusPolicy(Qt.StrongFocus)
        self.load_image()

    # ---------- загрузка ----------
    def load_image(self):
        if not self.all_images:
            self.canvas.set_text("Нет изображений")
            return

        self.current_index %= len(self.all_images)
        self.image_path = self.all_images[self.current_index]
        self.file_label.setText(
            f"{Path(self.image_path).name}   ({self.current_index + 1}/{len(self.all_images)})"
        )
        self.canvas.set_text("⏳ Загрузка изображения...")

        single = len(self.all_images) == 1
        self.prev_btn.setEnabled(not single)
        self.next_btn.setEnabled(not single)

        loader = FullImageLoader(self.image_path)
        loader.image_loaded.connect(self.on_image_loaded)
        loader.finished.connect(lambda l=loader: self._loaders.remove(l) if l in self._loaders else None)
        self._loaders.append(loader)
        loader.start()

    def on_image_loaded(self, path, pixmap):
        if path != self.image_path:
            return
        if pixmap.isNull():
            self.canvas.set_text("⚠️ Не удалось открыть файл")
        else:
            self.canvas.set_pixmap(pixmap)

    # ---------- навигация ----------
    def next_image(self):
        self.current_index = (self.current_index + 1) % len(self.all_images)
        self.load_image()

    def prev_image(self):
        self.current_index = (self.current_index - 1) % len(self.all_images)
        self.load_image()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Right, Qt.Key_Space, Qt.Key_Down):
            self.next_image()
        elif event.key() in (Qt.Key_Left, Qt.Key_Up):
            self.prev_image()
        elif event.key() == Qt.Key_Escape:
            self.close()
        elif event.key() == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        for loader in list(self._loaders):
            loader.requestInterruption()
        for loader in list(self._loaders):
            loader.wait(2000)
        self._loaders.clear()
        super().closeEvent(event)


# ============================================================
#  ГЛАВНОЕ ОКНО
# ============================================================

class GalleryWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.images = []
        self.current_folder = None
        self.loaders = []
        self.viewer_window = None

        self.setWindowTitle("Галерея Фото")
        self.setGeometry(100, 100, 1200, 800)

        self.setStyleSheet("""
            QMainWindow { background-color: #1e1e1e; }
            QPushButton {
                background-color: #0078d4; color: white; border: none;
                padding: 12px 24px; border-radius: 6px;
                font-size: 14px; font-weight: bold;
            }
            QPushButton:hover { background-color: #005a9e; }
            QPushButton:pressed { background-color: #004578; }
            QScrollArea { border: none; background-color: #2d2d2d; }
            QLabel {
                background-color: #3d3d3d; border-radius: 8px;
                border: 2px solid transparent;
            }
            QLabel:hover { border: 2px solid #0078d4; }
        """)

        self.init_ui()

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(20, 20, 20, 20)

        header = QLabel("📷 Галерея Фото")
        header.setStyleSheet("""
            color: #00a8ff; font-size: 28px; font-weight: bold;
            padding: 10px; background-color: transparent;
        """)
        main_layout.addWidget(header)

        button_layout = QHBoxLayout()

        folder_btn = QPushButton("📁 Выбрать папку")
        folder_btn.clicked.connect(self.select_folder)
        button_layout.addWidget(folder_btn)

        files_btn = QPushButton("🖼️ Выбрать файлы")
        files_btn.clicked.connect(self.select_files)
        button_layout.addWidget(files_btn)

        button_layout.addStretch()

        self.count_label = QLabel("Фото: 0")
        self.count_label.setStyleSheet("color: white; font-size: 16px; background-color: transparent;")
        button_layout.addWidget(self.count_label)

        main_layout.addLayout(button_layout)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.gallery_widget = QWidget()
        self.gallery_layout = QGridLayout(self.gallery_widget)
        self.gallery_layout.setSpacing(10)
        self.gallery_layout.setContentsMargins(10, 10, 10, 10)

        scroll.setWidget(self.gallery_widget)
        main_layout.addWidget(scroll)

    # ---------- выбор файлов ----------
    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку с фото")
        if folder:
            self.current_folder = folder
            self.load_images_from_folder(folder)

    def select_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Выберите фото", "",
            "Изображения (*.jpg *.jpeg *.png *.bmp *.gif *.webp *.tiff);;Все файлы (*)"
        )
        if files:
            self.images = files
            self.display_images()

    def load_images_from_folder(self, folder):
        supported_formats = {'.jpg', '.jpeg', '.png', '.bmp', '.gif', '.webp', '.tiff', '.tif'}
        self.images = []

        for root, dirs, files in os.walk(folder):
            for file in files:
                if Path(file).suffix.lower() in supported_formats:
                    self.images.append(os.path.join(root, file))

        self.display_images()

    # ---------- отображение стены фото ----------
    def display_images(self):
        for i in reversed(range(self.gallery_layout.count())):
            widget = self.gallery_layout.itemAt(i).widget()
            if widget:
                widget.deleteLater()

        row, col = 0, 0
        max_cols = 6

        for idx, image_path in enumerate(self.images):
            label = QLabel()
            label.setFixedSize(180, 180)
            label.setAlignment(Qt.AlignCenter)
            label.setCursor(Qt.PointingHandCursor)
            label.setProperty("image_path", image_path)
            label.setProperty("image_index", idx)

            self.load_thumbnail(label, image_path)

            label.setContextMenuPolicy(Qt.CustomContextMenu)
            label.customContextMenuRequested.connect(self.show_context_menu)

            # ВАЖНО: открываем фото только по ЛКМ, ПКМ - только меню
            label.mousePressEvent = lambda event, lbl=label: self.on_tile_click(event, lbl)

            self.gallery_layout.addWidget(label, row, col)

            col += 1
            if col >= max_cols:
                col = 0
                row += 1

        self.count_label.setText(f"Фото: {len(self.images)}")

    def on_tile_click(self, event, label):
        """Обработка клика по плитке - открываем только при ЛКМ"""
        if event.button() == Qt.LeftButton:
            self.open_image(label)

    def load_thumbnail(self, label, image_path):
        loader = ThumbnailLoader(image_path, QSize(180, 180))
        loader.image_loaded.connect(
            lambda path, pixmap, lbl=label: self.update_thumbnail(lbl, path, pixmap)
        )
        self.loaders.append(loader)
        loader.start()

    def update_thumbnail(self, label, path, pixmap):
        if label.property("image_path") == path:
            label.setPixmap(pixmap)

    # ---------- контекстное меню ----------
    def show_context_menu(self, pos):
        label = self.sender()
        image_path = label.property("image_path")
        image_index = label.property("image_index")

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #2c2c2c; border: 1px solid #444;
                border-radius: 6px; padding: 5px;
            }
            QMenu::item {
                color: white; padding: 10px 30px; border-radius: 4px;
            }
            QMenu::item:selected { background-color: #0078d4; }
        """)

        info_action = menu.addAction("ℹ️ Информация")
        open_action = menu.addAction("👁️ Открыть")
        menu.addSeparator()
        rename_action = menu.addAction("✏️ Переименовать")
        copy_action = menu.addAction("📋 Копировать")
        menu.addSeparator()
        delete_action = menu.addAction("🗑️ Удалить")

        action = menu.exec_(label.mapToGlobal(pos))

        if action == info_action:
            self.show_info(image_path)
        elif action == open_action:
            self.open_image(label)
        elif action == rename_action:
            self.rename_image(image_path, label)
        elif action == copy_action:
            self.copy_image(image_path)
        elif action == delete_action:
            self.delete_image(image_path, image_index, label)

    # ---------- действия ----------
    def open_image(self, label):
        image_path = label.property("image_path")
        image_index = label.property("image_index")

        if self.viewer_window is not None:
            try:
                self.viewer_window.close()
            except RuntimeError:
                pass

        self.viewer_window = ImageViewer(image_path, self.images, image_index)
        self.viewer_window.showMaximized()
        self.viewer_window.raise_()
        self.viewer_window.activateWindow()

    def show_info(self, image_path):
        file_info = Path(image_path)
        size_kb = file_info.stat().st_size / 1024

        try:
            with Image.open(image_path) as img:
                width, height = img.size
                format_name = img.format
        except Exception:
            width, height, format_name = "N/A", "N/A", "N/A"

        info = f"""
Имя файла: {file_info.name}
Путь: {file_info.parent}
Размер: {size_kb:.2f} КБ
Разрешение: {width} x {height}
Формат: {format_name}
        """.strip()

        QMessageBox.information(self, "Информация о файле", info)

    def rename_image(self, image_path, label):
        old_path = Path(image_path)
        new_name, ok = QInputDialog.getText(
            self, "Переименовать", "Новое имя файла:",
            text=old_path.name
        )

        if ok and new_name:
            new_path = old_path.parent / new_name
            try:
                old_path.rename(new_path)
                idx = self.images.index(image_path)
                self.images[idx] = str(new_path)
                label.setProperty("image_path", str(new_path))
                QMessageBox.information(self, "Успех", "Файл переименован")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Не удалось переименовать: {e}")

    def copy_image(self, image_path):
        try:
            image = QImage(image_path)
            if image.isNull():
                QMessageBox.warning(self, "Ошибка", "Не удалось загрузить изображение")
                return

            mime_data = QMimeData()
            mime_data.setImageData(image)
            mime_data.setUrls([QUrl.fromLocalFile(image_path)])

            clipboard = QApplication.clipboard()
            clipboard.setMimeData(mime_data)

            QMessageBox.information(self, "Успех", "Изображение скопировано в буфер обмена")
        except Exception as e:
            QMessageBox.critical(self, "Ошибка", f"Не удалось скопировать: {str(e)}")

    def delete_image(self, image_path, image_index, label):
        reply = QMessageBox.question(
            self, "Подтверждение",
            f"Удалить файл {Path(image_path).name}?",
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            try:
                os.remove(image_path)
                self.images.pop(image_index)
                label.deleteLater()
                self.count_label.setText(f"Фото: {len(self.images)}")
            except Exception as e:
                QMessageBox.critical(self, "Ошибка", f"Не удалось удалить: {e}")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)


# ============================================================
#  ТОЧКА ВХОДА
# ============================================================

def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')

    window = GalleryWindow()
    window.show()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()