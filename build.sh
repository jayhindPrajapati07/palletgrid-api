#!/usr/bin/env bash
# Build step for the hosted deployment (Render). Idempotent: safe on every deploy.
set -o errexit

pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py seed_demo
