"""Start GETOUT!:  python main.py"""

import sys

if sys.version_info < (3, 11):
    sys.exit("GETOUT! needs Python 3.11 or later (found %d.%d)." % sys.version_info[:2])

try:
    import tkinter
except ImportError:
    sys.exit("GETOUT! needs Tkinter. See 'Supported systems' in spec.md for how to install it.")

if tkinter.TkVersion < 8.6:
    sys.exit(f"GETOUT! needs Tk 8.6 or later (found {tkinter.TkVersion}).")

from getout.ui.app import run

if __name__ == "__main__":
    run()
