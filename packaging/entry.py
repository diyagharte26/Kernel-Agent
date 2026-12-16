"""Entry point of the standalone KernelAgent binary (PyInstaller)."""
import multiprocessing
import sys

from kernelagent.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
