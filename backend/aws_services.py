import json
import mimetypes
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from config import Config, LOCAL_DATA_DIR

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


def _is_allowed_image(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def resolve_portfolio_image_url(image_url: str, image_key: str) -> str:
    """Return a readable URL for an S3 key (presigned or public) or local demo file."""
    if not image_key:
        return image_url

    if Config.AWS_MODE == "local":
        return f"/local-s3/{image_key}"

    if Config.S3_PUBLIC_BASE_URL:
        return f"{Config.S3_PUBLIC_BASE_URL}/{image_key}"

    if Config.S3_BUCKET_NAME:
        try:
            import boto3

            s3_client = boto3.client("s3", region_name=Config.AWS_REGION)
            return s3_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": Config.S3_BUCKET_NAME, "Key": image_key},
                ExpiresIn=604800,
            )
        except Exception:
            return image_url

    return image_url


def upload_portfolio_image(file_storage: Optional[FileStorage], owner_id: str) -> Tuple[str, str]:
    """
    Upload a photographer portfolio/profile image to Amazon S3 (or local S3 mirror in local mode).
    Returns (image_url, object_key).
    """
    if not file_storage or not file_storage.filename:
        return "", ""

    filename = secure_filename(file_storage.filename)
    if not _is_allowed_image(filename):
        raise ValueError("Only PNG, JPG, JPEG, and WEBP images are allowed.")

    ext = filename.rsplit(".", 1)[1].lower()
    object_key = f"photographers/{owner_id}/{uuid.uuid4().hex}.{ext}"
    content_type = file_storage.mimetype or mimetypes.guess_type(filename)[0] or "image/jpeg"

    if Config.AWS_MODE == "local":
        target_path = LOCAL_DATA_DIR / "s3_uploads" / object_key
        target_path.parent.mkdir(parents=True, exist_ok=True)
        file_storage.save(str(target_path))
        return f"/local-s3/{object_key}", object_key

    if not Config.S3_BUCKET_NAME:
        raise RuntimeError("S3_BUCKET_NAME is not configured in environment variables.")

    import boto3

    s3_client = boto3.client("s3", region_name=Config.AWS_REGION)
    extra_args: Dict[str, Any] = {"ContentType": content_type}
    if Config.S3_USE_PUBLIC_ACL:
        extra_args["ACL"] = "public-read"

    file_storage.stream.seek(0)
    s3_client.upload_fileobj(
        file_storage.stream,
        Config.S3_BUCKET_NAME,
        object_key,
        ExtraArgs=extra_args,
    )

    if Config.S3_PUBLIC_BASE_URL:
        url = f"{Config.S3_PUBLIC_BASE_URL}/{object_key}"
    elif Config.S3_USE_PUBLIC_ACL:
        url = f"https://{Config.S3_BUCKET_NAME}.s3.{Config.AWS_REGION}.amazonaws.com/{object_key}"
    else:
        url = resolve_portfolio_image_url("", object_key)

    return url, object_key


def publish_notification(subject: str, message: str, event_type: str = "general") -> Dict[str, Any]:
    """
    Publish an event notification to Amazon SNS (or write to local SNS log in local demo mode).
    """
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "subject": subject,
        "message": message,
    }

    if Config.AWS_MODE == "local":
        log_path = LOCAL_DATA_DIR / "sns_notifications.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload) + "\n")
        return {"delivered": True, "mode": "local", "subject": subject}

    if not Config.SNS_TOPIC_ARN:
        return {"delivered": False, "mode": "aws", "reason": "SNS_TOPIC_ARN not set"}

    try:
        import boto3

        sns_client = boto3.client("sns", region_name=Config.AWS_REGION)
        response = sns_client.publish(
            TopicArn=Config.SNS_TOPIC_ARN,
            Subject=subject[:100],
            Message=message,
        )
        return {
            "delivered": True,
            "mode": "aws",
            "message_id": response.get("MessageId"),
        }
    except Exception as exc:
        return {"delivered": False, "mode": "aws", "error": str(exc)}
