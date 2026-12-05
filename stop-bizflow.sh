#!/bin/bash
# stop-bizflow.sh - Stop the BizFlow ERP application services

echo "=== Stopping BizFlow ERP services ==="

# Stop any running uvicorn processes
if pgrep -f "uvicorn app.main:app" > /dev/null 2>&1; then
    echo "Stopping uvicorn backend server..."
    pkill -f "uvicorn app.main:app"
    echo "✓ Uvicorn stopped."
else
    echo "Uvicorn is not running."
fi

# Stop any running vite processes
if pgrep -f "vite" > /dev/null 2>&1; then
    echo "Stopping Vite frontend server..."
    pkill -f "vite"
    echo "✓ Vite stopped."
else
    echo "Vite is not running."
fi

# Verify everything is stopped
echo "Verifying services are stopped..."

if pgrep -f "uvicorn" > /dev/null 2>&1; then
    echo "✗ Uvicorn still running, forcing stop..."
    pkill -9 -f "uvicorn"
fi

if pgrep -f "vite" > /dev/null 2>&1; then
    echo "✗ Vite still running, forcing stop..."
    pkill -9 -f "vite"
fi

echo "=== All services stopped ==="