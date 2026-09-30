"""
Standalone Tool fuer das SkipTo OctoPrint Plugin.

Erlaubt das Modifizieren von G-Code Dateien, um Layer zu ueberspringen
und bietet eine 3D-Vorschau.
"""
from standalone_skipto.ui_app import SkipToApp


def main() -> None:
    """Entry-Point der Standalone-Anwendung."""
    app = SkipToApp()
    app.mainloop()


if __name__ == "__main__":
    main()
