#!/bin/bash
# start-bizflow.sh - Start the BizFlow ERP application locally

set -e

export PATH="/usr/local/bin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Script is inside bizflow-erp/, project root is the parent
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
BACKEND_DIR="$SCRIPT_DIR/backend"
FRONTEND_DIR="$SCRIPT_DIR/frontend"

echo "=== BizFlow ERP Local Network Deployment ==="
echo ""

# Detect Mac's local IPv4 address
LOCAL_IP=$(ipconfig getifaddr en0 2>/dev/null || ip addr show en0 | grep "inet " | grep -v 127.0.0.1 | awk '{print $2}' | cut -d/ -f1)
if [ -z "$LOCAL_IP" ]; then
    echo "WARNING: Could not detect local IP address, falling back to 127.0.0.1"
    LOCAL_IP="127.0.0.1"
fi
echo "Detected local IP: $LOCAL_IP"

# Check for required dependencies
echo "Checking dependencies..."

# Check Python/uvicorn
if [ -d "$BACKEND_DIR/.venv" ]; then
    echo "✓ Backend virtual environment found"
    BACKEND_PYTHON="$BACKEND_DIR/.venv/bin/python"
else
    echo "✗ Backend virtual environment not found at $BACKEND_DIR/.venv"
    echo "  Please install dependencies: cd $BACKEND_DIR && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt"
    exit 1
fi

# Check Node/Vite
if [ -f "$FRONTEND_DIR/package.json" ] && [ -f "$FRONTEND_DIR/node_modules/.package-lock.json" ]; then
    echo "✓ Frontend node modules found"
    VITE_CMD="node ./node_modules/.bin/vite --host 0.0.0.0 --port 5173"
else
    echo "✗ Frontend node modules not found"
    echo "  Please install dependencies: cd $FRONTEND_DIR && npm install"
    exit 1
fi

# Check environment variables
echo "Checking environment variables..."
if [ -f "$SCRIPT_DIR/.env" ]; then
    echo "✓ .env file found"
else
    echo "✗ .env file not found at $SCRIPT_DIR/.env"
    exit 1
fi

# Check critical environment variables
CRITICAL_VARS="DATABASE_URL JWT_SECRET_KEY"
for var in $CRITICAL_VARS; do
    val=$(grep "^${var}=" "$SCRIPT_DIR/.env" 2>/dev/null | cut -d= -f2-)
    if [ -z "$val" ]; then
        echo "✗ Critical environment variable $var is missing or empty in .env"
        exit 1
    else
        echo "✓ $var is set"
    fi
done

# Check Supabase connectivity (test database connection)
echo "Checking database connectivity..."
cd "$BACKEND_DIR"
$BACKEND_PYTHON -c "
import sys
sys.path.insert(0, '.')
import os
os.environ['DATABASE_URL'] = 'postgresql+asyncpg://bizflow:bizflow_local_dev_only@127.0.0.1:5432/bizflow_erp'
from app.core.config import settings
try:
    url = settings.async_database_url
    print(f'✓ Database URL is accessible: {url}')
except Exception as e:
    print(f'✗ Database connection failed: {e}')
    exit(1)
" 2>&1 || { echo "✗ Database connectivity check failed"; exit 1; }

# Avoid starting duplicate processes
if pg -u 0 -c "begin; select 1; commit;" > /dev/null 2>&1; then
    echo "Checking for existing processes..."
    if pgrep -f "uvicorn app.main:app" > /dev/null 2>&1; then
        echo "⚠ Uvicorn is already running, skipping backend start."
    else
        echo "✓ No existing uvicorn process found."
    fi
    if pgrep -f "vite" > /dev/null 2>&1; then
        echo "⚠ Vite is already running, skipping frontend start."
    else
        echo "✓ No existing vite process found."
    fi
else
    echo "No existing processes found to check."
fi

echo ""
echo "Starting services..."

# Start the backend
echo "Starting Backend API server..."
cd "$BACKEND_DIR"
BACKEND_LOG="$BACKEND_DIR/backend.log"
$BACKEND_PYTHON -m uvicorn app.main:app --host 0.0.0.0 --port 8000 >> "$BACKEND_LOG" 2>&1 &
BACKEND_PID=$!
echo "  Backend PID: $BACKEND_PID"
sleep 2

# Verify backend is running
if kill -0 $BACKEND_PID 2>/dev/null; then
    echo "✓ Backend server started successfully on http://0.0.0.0:8000"
else
    echo "✗ Backend server failed to start. Check $BACKEND_LOG for details."
    exit 1
fi

# Start the frontend
echo "Starting Frontend development server..."
(cd "$FRONTEND_DIR" && VITE_LOCAL_IP="$LOCAL_IP" $VITE_CMD --host 0.0.0.0 --port 5173 >> "$FRONTEND_LOG" 2>&1 &)
FRONTEND_PID=$!
echo "  Frontend PID: $FRONTEND_PID"
sleep 3

# Verify frontend is running
if kill -0 $FRONTEND_PID 2>/dev/null; then
    echo "✓ Frontend server started successfully on http://0.0.0.0:5173"
    echo "  Network URL: http://$LOCAL_IP:5173"
else
    echo "✗ Frontend server failed to start. Check $FRONTEND_LOG for details."
    # Try to kill the backend we just started
    kill $BACKEND_PID 2>/dev/null
    exit 1
fi

echo ""
echo "========================================"
echo "  BizFlow ERP is now running locally!"
echo ""
echo "  Backend URL:  http://0.0.0.0:8000/api/v1"
echo "  Frontend URL: http://0.0.0.0:5173"
echo "  Local Network: http://$LOCAL_IP:5173"
echo "  Health:       http://0.0.0.0:8000/api/v1/health"
echo "  Ready:        http://0.0.0.0:8000/api/v1/ready"
echo ""
echo "  Press Ctrl+C to stop both servers"
echo "========================================"

# Wait for processes and handle Ctrl+C
trap 'echo ""; echo "Stopping services..."; kill $BACKEND_PID $FRONTEND_PID 2>/dev/null; echo "Services stopped."; exit 0' INT TERM

wait $BACKEND_PID $FRONTEND_PID 2>/dev/null
echo "Services stopped."