#!/bin/bash
cd "$(dirname "$0")/.."
source .venv/bin/activate
mkdir -p logs docs downloads
python app.py
