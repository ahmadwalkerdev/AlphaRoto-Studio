"""Tema gelap bersih minimalis (tanpa border berlebihan)."""

STYLESHEET = """
* { font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; color: #e8eaed; }
QMainWindow, QWidget { background: #17191d; }
QWidget#panel { background: #1e2126; border-radius: 10px; }
QLabel#title { font-size: 17px; font-weight: 700; color: #ffffff; }
QLabel#subtitle { color: #9aa3ad; font-size: 12px; }
QLabel#section { font-weight: 700; color: #ffffff; margin-top: 10px; }
QLabel#hint { color: #9aa3ad; font-size: 11px; }
QPushButton {
    background: #2a2f36; border: none; border-radius: 8px; padding: 7px 12px;
}
QPushButton:hover { background: #343b44; }
QPushButton:pressed { background: #3d454f; }
QPushButton:disabled { background: #22262c; color: #6b7480; }
QPushButton#primary { background: #2f7cf6; color: white; font-weight: 700; }
QPushButton#primary:hover { background: #4a8df7; }
QPushButton#danger { background: #8c2f39; color: white; }
QPushButton:checked { background: #2f7cf6; color: white; }
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {
    background: #262b32; border: none; border-radius: 8px; padding: 6px 8px;
}
QComboBox::drop-down { border: none; width: 18px; }
QSlider::groove:horizontal { height: 4px; background: #333a43; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; background: #2f7cf6;
}
QTableWidget { background: #1e2126; border: none; border-radius: 10px; gridline-color: #262b32; }
QHeaderView::section { background: #1e2126; color: #9aa3ad; border: none; padding: 6px; }
QTableWidget::item:selected { background: #2b3a4d; }
QPlainTextEdit {
    background: #121418; border: none; border-radius: 10px;
    font-family: Consolas, monospace; font-size: 11px; color: #c9d1d9;
}
QProgressBar { background: #262b32; border: none; border-radius: 6px; height: 12px; text-align: center; }
QProgressBar::chunk { background: #2f7cf6; border-radius: 6px; }
QCheckBox { spacing: 8px; }
QScrollArea { border: none; }
QToolTip { background: #2a2f36; color: #e8eaed; border: none; padding: 6px; }
"""
