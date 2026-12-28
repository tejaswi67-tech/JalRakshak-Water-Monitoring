#!/usr/bin/env bash
# Launch JalRakshak Web (backend serves the frontend too)
cd "$(dirname "$0")/backend"
pip install -r requirements.txt
python app.py
