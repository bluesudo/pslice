"""PSlice — a property list editor.

Usage:  python pslice.py [file.plist]
"""
import faulthandler
import sys

from PySide6.QtWidgets import QApplication

from lib.window import APP_NAME, MainWindow


def main(argv: list[str]) -> int:
    faulthandler.enable()
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)

    window = MainWindow()
    window.show()
    files = [a for a in argv[1:] if not a.startswith("-")]
    if files:
        window.open_path(files[0])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
