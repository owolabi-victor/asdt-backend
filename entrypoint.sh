#!/bin/sh
# Create tables if they do not exist, then serve. init_db() is idempotent, so a
# restart or a redeploy is safe.
set -e
python -c "
import sys; sys.path.insert(0, '/app')
from database.connection import init_db
init_db()
print('schema ready')
"
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
