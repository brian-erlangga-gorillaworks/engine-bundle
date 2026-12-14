#!/usr/bin/env python3
"""Old name of scripts/gwstack.py, kept so runs and scripts started as bstack keep working."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gwstack import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
