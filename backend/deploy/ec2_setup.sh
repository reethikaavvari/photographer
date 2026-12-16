#!/usr/bin/env bash
set -e

echo "=== CaptureMoments EC2 Backend Setup ==="
cd "$(dirname "$0")/.."

python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Edit .env with your AWS bucket/SNS ARN if needed."
fi

echo "Provisioning DynamoDB tables, S3 bucket, and SNS topic..."
python3 aws_setup.py

echo "Starting Gunicorn on 0.0.0.0:5000..."
exec gunicorn --workers 3 --bind 0.0.0.0:5000 app:app
