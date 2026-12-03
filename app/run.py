# SPDX-FileCopyrightText: © 2026 Idiap Research Institute <contact@idiap.ch>
# SPDX-License-Identifier: MIT
"""Launch the Abducer demonstration on this machine.

    abducer-demo                 # installed command
    python -m app.run --port N   # from the repository root
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Allow ``python app/run.py`` from a checkout as well as the installed command.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('GRADIO_ANALYTICS_ENABLED', 'False')


def main() -> None:
    parser = argparse.ArgumentParser(description='Abducer demonstration: recorded inquiries, live runtime.')
    parser.add_argument('--port', type=int, default=7860)
    parser.add_argument('--no-browser', action='store_true', help='do not open a browser window')
    args = parser.parse_args()
    from app.demo.app import launch
    print(f'Abducer demonstration: http://127.0.0.1:{args.port}  (Ctrl+C to stop)')
    launch(port=args.port, open_browser=not args.no_browser)


if __name__ == '__main__':
    main()
