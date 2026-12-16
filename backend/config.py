import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOCAL_DATA_DIR = BASE_DIR / "local_data"


def _load_env_file(env_path: Path) -> None:
    """Load key=value pairs from .env without requiring external packages."""
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(env_path)
        return
    except ImportError:
        pass

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_env_file(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "capturemoments-dev-secret-change-in-ec2")
    AWS_MODE = os.environ.get("AWS_MODE", "aws").strip().lower()
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1").strip()

    # DynamoDB tables
    DYNAMODB_USERS_TABLE = os.environ.get("DYNAMODB_USERS_TABLE", "capturemoments_users").strip()
    DYNAMODB_PHOTOGRAPHERS_TABLE = os.environ.get(
        "DYNAMODB_PHOTOGRAPHERS_TABLE", "capturemoments_photographers"
    ).strip()
    DYNAMODB_BOOKINGS_TABLE = os.environ.get(
        "DYNAMODB_BOOKINGS_TABLE", "capturemoments_bookings"
    ).strip()
    DYNAMODB_ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "").strip() or None

    # S3 configuration
    S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "").strip()
    S3_PUBLIC_BASE_URL = os.environ.get("S3_PUBLIC_BASE_URL", "").strip().rstrip("/")
    S3_USE_PUBLIC_ACL = os.environ.get("S3_USE_PUBLIC_ACL", "false").strip().lower() == "true"

    # SNS configuration
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "").strip()

    # CORS & frontend serving
    CORS_ALLOWED_ORIGINS = os.environ.get("CORS_ALLOWED_ORIGINS", "*").strip()
    SERVE_FRONTEND = os.environ.get("SERVE_FRONTEND", "true").strip().lower() == "true"
    TOKEN_MAX_AGE_SECONDS = int(os.environ.get("TOKEN_MAX_AGE_SECONDS", "604800"))

    # Photographer registration defaults
    AUTO_APPROVE_PHOTOGRAPHERS = (
        os.environ.get("AUTO_APPROVE_PHOTOGRAPHERS", "false").strip().lower() == "true"
    )
