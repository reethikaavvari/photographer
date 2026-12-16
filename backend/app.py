from datetime import date
from pathlib import Path
from functools import wraps

from flask import Flask, jsonify, request, send_from_directory
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from aws_services import (
    _is_allowed_image,
    publish_notification,
    resolve_portfolio_image_url,
    upload_portfolio_image,
)
from config import BASE_DIR, Config, LOCAL_DATA_DIR
from database import DuplicateEmailError, get_database

FRONTEND_DIR = BASE_DIR.parent / "frontend"

app = Flask(__name__)
app.secret_key = Config.SECRET_KEY

db = get_database()
token_serializer = URLSafeTimedSerializer(Config.SECRET_KEY)

# Enable CORS via flask-cors when installed, with clean header fallback
try:
    from flask_cors import CORS

    origins = (
        "*"
        if Config.CORS_ALLOWED_ORIGINS == "*"
        else [o.strip() for o in Config.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]
    )
    CORS(app, resources={r"/api/*": {"origins": origins}}, supports_credentials=False)
except ImportError:
    @app.after_request
    def add_cors_headers(response):
        origin = request.headers.get("Origin")
        if Config.CORS_ALLOWED_ORIGINS == "*":
            response.headers["Access-Control-Allow-Origin"] = "*"
        elif origin:
            allowed = [o.strip() for o in Config.CORS_ALLOWED_ORIGINS.split(",")]
            if origin in allowed:
                response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Requested-With"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, PUT, DELETE, OPTIONS"
        return response


def create_auth_token(user: dict) -> str:
    return token_serializer.dumps({
        "user_id": user["user_id"],
        "email": user["email"],
        "name": user["name"],
        "role": user["role"],
    })


def get_current_user():
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        return None
    try:
        return token_serializer.loads(token, max_age=Config.TOKEN_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None


def require_auth(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"success": False, "message": "Please log in to continue."}), 401
            if role and user.get("role") != role:
                return jsonify({"success": False, "message": f"Requires {role} account."}), 403
            return fn(user, *args, **kwargs)
        return wrapper
    return decorator


def _get_payload():
    if request.is_json:
        return request.get_json(silent=True) or {}
    return request.form


def _format_photographer(item: dict) -> dict:
    raw_gallery = item.get("gallery_images") or []
    gallery_images = [
        {
            "url": resolve_portfolio_image_url(g.get("url", ""), g.get("key", "")),
            "key": g.get("key", ""),
        }
        for g in raw_gallery
        if g.get("url") or g.get("key")
    ]
    return {
        "photographer_id": item["photographer_id"],
        "name": item.get("name", ""),
        "account_type": item.get("account_type", "individual"),
        "studio_name": item.get("studio_name", ""),
        "specialization": item.get("specialization", ""),
        "experience": item.get("experience", ""),
        "bio": item.get("bio", ""),
        "portfolio_url": item.get("portfolio_url", ""),
        "portfolio_image_url": resolve_portfolio_image_url(
            item.get("portfolio_image_url", ""),
            item.get("portfolio_image_key", ""),
        ),
        "gallery_images": gallery_images,
        "approval_status": item.get("approval_status", "Pending"),
    }


def _validate_image_files(files):
    for f in files:
        if f and f.filename and not _is_allowed_image(f.filename):
            return False
    return True


def _upload_image_files(files, owner_id: str):
    uploaded = []
    for f in files:
        if f and f.filename:
            url, key = upload_portfolio_image(f, owner_id)
            if url or key:
                uploaded.append({"url": url, "key": key})
    return uploaded


# ---------------- HEALTH ----------------

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "success": True,
        "service": "CaptureMoments API",
        "aws_mode": Config.AWS_MODE,
        "region": Config.AWS_REGION,
        "tables": {
            "users": Config.DYNAMODB_USERS_TABLE,
            "photographers": Config.DYNAMODB_PHOTOGRAPHERS_TABLE,
            "bookings": Config.DYNAMODB_BOOKINGS_TABLE,
        },
        "s3_configured": bool(Config.S3_BUCKET_NAME) or Config.AWS_MODE == "local",
        "sns_configured": bool(Config.SNS_TOPIC_ARN) or Config.AWS_MODE == "local",
    })


# ---------------- CUSTOMER REGISTRATION ----------------

@app.route("/api/register", methods=["POST"])
def register():
    data = _get_payload()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    confirm = str(data.get("confirm_password", ""))

    if not all([name, email, password, confirm]):
        return jsonify({"success": False, "message": "Please fill in all fields."}), 400

    if password != confirm:
        return jsonify({"success": False, "message": "Passwords do not match."}), 400

    if len(password) < 8:
        return jsonify({"success": False, "message": "Password must contain at least 8 characters."}), 400

    try:
        user = db.create_user(
            name=name,
            email=email,
            password_hash=generate_password_hash(password),
            role="customer",
        )
        publish_notification(
            subject="New CaptureMoments Customer Signup",
            message=f"Customer {name} ({email}) registered on CaptureMoments.",
            event_type="customer_registered",
        )
        return jsonify({
            "success": True,
            "message": "Account created successfully! Please log in.",
            "user_id": user["user_id"],
        }), 201
    except DuplicateEmailError:
        return jsonify({"success": False, "message": "This email is already registered."}), 409


# ---------------- PHOTOGRAPHER / STUDIO REGISTRATION ----------------

@app.route("/api/photographer/register", methods=["POST"])
def photographer_register():
    data = _get_payload()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    confirm = str(data.get("confirm_password", ""))

    account_type = str(data.get("account_type", "")).strip().lower()
    studio_name = str(data.get("studio_name", "")).strip()
    specialization = str(data.get("specialization", "")).strip()
    experience = str(data.get("experience", "")).strip()
    bio = str(data.get("bio", "")).strip()
    portfolio_url = str(data.get("portfolio_url", "")).strip()

    if not all([name, email, password, confirm, account_type, specialization]):
        return jsonify({"success": False, "message": "Please fill in all required fields."}), 400

    if account_type not in ["individual", "studio"]:
        return jsonify({"success": False, "message": "Choose a valid account type."}), 400

    if account_type == "studio" and not studio_name:
        return jsonify({"success": False, "message": "Please enter your studio name."}), 400

    if password != confirm:
        return jsonify({"success": False, "message": "Passwords do not match."}), 400

    if len(password) < 8:
        return jsonify({"success": False, "message": "Password must contain at least 8 characters."}), 400

    portfolio_file = request.files.get("portfolio_image")
    gallery_files = [f for f in request.files.getlist("gallery_images") if f and f.filename]
    files_to_validate = ([portfolio_file] if portfolio_file and portfolio_file.filename else []) + gallery_files
    if not _validate_image_files(files_to_validate):
        return jsonify({
            "success": False,
            "message": "Only PNG, JPG, JPEG, and WEBP images are allowed.",
        }), 400

    try:
        user = db.create_user(
            name=name,
            email=email,
            password_hash=generate_password_hash(password),
            role="photographer",
        )
    except DuplicateEmailError:
        return jsonify({"success": False, "message": "This email is already registered."}), 409

    portfolio_image_url = ""
    portfolio_image_key = ""
    uploaded_gallery = []
    try:
        if portfolio_file and portfolio_file.filename:
            portfolio_image_url, portfolio_image_key = upload_portfolio_image(
                portfolio_file, user["user_id"]
            )
        if gallery_files:
            uploaded_gallery = _upload_image_files(gallery_files, user["user_id"])
            if not portfolio_image_url and uploaded_gallery:
                portfolio_image_url = uploaded_gallery[0]["url"]
                portfolio_image_key = uploaded_gallery[0]["key"]
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    except Exception as exc:
        return jsonify({"success": False, "message": f"S3 upload failed: {exc}"}), 500

    approval_status = "Approved" if Config.AUTO_APPROVE_PHOTOGRAPHERS else "Pending"

    photographer = db.create_photographer(
        user_id=user["user_id"],
        name=name,
        email=email,
        account_type=account_type,
        studio_name=studio_name,
        specialization=specialization,
        experience=experience,
        bio=bio,
        portfolio_url=portfolio_url,
        portfolio_image_url=portfolio_image_url,
        portfolio_image_key=portfolio_image_key,
        gallery_images=uploaded_gallery,
        approval_status=approval_status,
    )

    publish_notification(
        subject="New Photographer Registration",
        message=(
            f"Photographer {name} ({email}) registered as {account_type} "
            f"specializing in {specialization}."
        ),
        event_type="photographer_registered",
    )

    return jsonify({
        "success": True,
        "message": "Photographer registration submitted successfully!",
        "photographer": _format_photographer(photographer),
    }), 201


# ---------------- LOGIN & PROFILE ----------------

def _format_user(user: dict) -> dict:
    return {
        "user_id": user["user_id"],
        "name": user.get("name", ""),
        "username": user.get("username", ""),
        "email": user.get("email", ""),
        "phone": user.get("phone", ""),
        "address": user.get("address", ""),
        "role": user.get("role", "customer"),
    }


@app.route("/api/login", methods=["POST"])
def login():
    data = _get_payload()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"success": False, "message": "Please enter email and password."}), 400

    user = db.get_user_by_email(email)
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"success": False, "message": "Invalid email or password."}), 401

    token = create_auth_token(user)
    response_payload = {
        "success": True,
        "message": f"Welcome back, {user['name']}!",
        "token": token,
        "user": _format_user(user),
    }

    if user["role"] == "photographer":
        photographer = db.get_photographer_by_user_id(user["user_id"])
        status = photographer["approval_status"] if photographer else "Pending"
        response_payload["user"]["approval_status"] = status
        response_payload["user"]["photographer_id"] = (
            photographer["photographer_id"] if photographer else None
        )

    return jsonify(response_payload)


@app.route("/api/me", methods=["GET"])
@require_auth()
def me(current_user):
    user = db.get_user_by_id(current_user["user_id"])
    if not user:
        return jsonify({"success": False, "message": "User not found."}), 404
    profile = _format_user(user)
    if user["role"] == "photographer":
        photographer = db.get_photographer_by_user_id(user["user_id"])
        if photographer:
            profile["photographer"] = _format_photographer(photographer)
    return jsonify({"success": True, "user": profile})


@app.route("/api/profile", methods=["PATCH"])
@require_auth()
def update_profile(current_user):
    data = _get_payload()
    name = str(data.get("name", "")).strip()
    username = str(data.get("username", "")).strip()
    phone = str(data.get("phone", "")).strip()
    address = str(data.get("address", "")).strip()

    if not name:
        return jsonify({"success": False, "message": "Full name is required."}), 400

    updated = db.update_user_profile(
        user_id=current_user["user_id"],
        name=name,
        username=username,
        phone=phone,
        address=address,
    )
    if not updated:
        return jsonify({"success": False, "message": "User not found."}), 404

    return jsonify({
        "success": True,
        "message": "Profile updated successfully!",
        "user": _format_user(updated),
    })


@app.route("/api/change-password", methods=["POST"])
@require_auth()
def change_password(current_user):
    data = _get_payload()
    current_password = str(data.get("current_password", ""))
    new_password = str(data.get("new_password", ""))
    confirm_password = str(data.get("confirm_password", ""))

    if not all([current_password, new_password, confirm_password]):
        return jsonify({"success": False, "message": "Please fill in all password fields."}), 400

    if new_password != confirm_password:
        return jsonify({"success": False, "message": "New passwords do not match."}), 400

    if len(new_password) < 8:
        return jsonify({"success": False, "message": "New password must be at least 8 characters."}), 400

    user = db.get_user_by_id(current_user["user_id"])
    if not user or not check_password_hash(user["password_hash"], current_password):
        return jsonify({"success": False, "message": "Current password is incorrect."}), 401

    db.update_user_password(current_user["user_id"], generate_password_hash(new_password))
    return jsonify({"success": True, "message": "Password changed successfully!"})


# ---------------- PHOTOGRAPHERS LIST & S3 UPLOAD ----------------

@app.route("/api/photographers", methods=["GET"])
def list_photographers():
    items = db.list_photographers(include_pending=False)
    return jsonify({
        "success": True,
        "photographers": [_format_photographer(item) for item in items],
    })


@app.route("/api/photographer/portfolio-image", methods=["POST"])
@require_auth(role="photographer")
def upload_photographer_image(current_user):
    photographer = db.get_photographer_by_user_id(current_user["user_id"])
    if not photographer:
        return jsonify({"success": False, "message": "Photographer profile not found."}), 404

    portfolio_file = request.files.get("portfolio_image")
    if not portfolio_file or not portfolio_file.filename:
        return jsonify({"success": False, "message": "Please select an image file."}), 400

    try:
        image_url, image_key = upload_portfolio_image(portfolio_file, current_user["user_id"])
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    except Exception as exc:
        return jsonify({"success": False, "message": f"Image upload failed: {exc}"}), 500

    updated = db.update_photographer_portfolio(
        photographer["photographer_id"], image_url, image_key
    )
    return jsonify({
        "success": True,
        "message": "Portfolio image uploaded successfully!",
        "photographer": _format_photographer(updated),
    })


@app.route("/api/photographer/gallery", methods=["POST"])
@require_auth(role="photographer")
def upload_photographer_gallery(current_user):
    photographer = db.get_photographer_by_user_id(current_user["user_id"])
    if not photographer:
        return jsonify({"success": False, "message": "Photographer profile not found."}), 404

    gallery_files = [f for f in request.files.getlist("gallery_images") if f and f.filename]
    if not gallery_files:
        return jsonify({"success": False, "message": "Please select one or more images."}), 400

    if not _validate_image_files(gallery_files):
        return jsonify({
            "success": False,
            "message": "Only PNG, JPG, JPEG, and WEBP images are allowed.",
        }), 400

    try:
        uploaded_gallery = _upload_image_files(gallery_files, current_user["user_id"])
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    except Exception as exc:
        return jsonify({"success": False, "message": f"Gallery upload failed: {exc}"}), 500

    updated = db.add_photographer_gallery_images(
        photographer["photographer_id"], uploaded_gallery
    )
    return jsonify({
        "success": True,
        "message": f"Uploaded {len(uploaded_gallery)} gallery photo(s) successfully!",
        "photographer": _format_photographer(updated),
    })


# ---------------- BOOKINGS (DYNAMODB + SNS) ----------------

@app.route("/api/book", methods=["POST"])
@require_auth(role="customer")
def book(current_user):
    data = _get_payload()
    service = str(data.get("service", "")).strip()
    booking_date = str(data.get("date", "")).strip()
    booking_time = str(data.get("time", "")).strip()
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    photographer_id = str(data.get("photographer_id", "")).strip()
    photographer_name = str(data.get("photographer_name", "")).strip()
    notes = str(data.get("notes", "")).strip()

    if not all([service, booking_date, booking_time, name, email]):
        return jsonify({"success": False, "message": "Please fill in all booking details."}), 400

    try:
        selected_date = date.fromisoformat(booking_date)
    except ValueError:
        return jsonify({"success": False, "message": "Please select a valid date."}), 400

    if selected_date < date.today():
        return jsonify({"success": False, "message": "You cannot book a date in the past."}), 400

    if photographer_id and not photographer_name:
        p = db.get_photographer_by_id(photographer_id)
        if p:
            photographer_name = p.get("studio_name") or p.get("name", "")

    booking = db.create_booking(
        user_id=current_user["user_id"],
        service=service,
        booking_date=booking_date,
        booking_time=booking_time,
        customer_name=name,
        customer_email=email,
        photographer_id=photographer_id,
        photographer_name=photographer_name,
        notes=notes,
    )

    sns_result = publish_notification(
        subject="New Photography Booking Submitted",
        message=(
            f"Booking ID: {booking['booking_id']}\n"
            f"Service: {service}\n"
            f"Date & Time: {booking_date} at {booking_time}\n"
            f"Customer: {name} ({email})"
        ),
        event_type="booking_created",
    )

    return jsonify({
        "success": True,
        "message": "Your booking has been submitted successfully!",
        "booking": booking,
        "notification": sns_result,
    }), 201


@app.route("/api/my-bookings", methods=["GET"])
@require_auth(role="customer")
def my_bookings(current_user):
    bookings = db.list_bookings_by_user(current_user["user_id"])
    return jsonify({"success": True, "bookings": bookings})


@app.route("/api/photographer/bookings", methods=["GET"])
@require_auth(role="photographer")
def photographer_bookings(current_user):
    photographer = db.get_photographer_by_user_id(current_user["user_id"])
    if not photographer:
        return jsonify({"success": False, "message": "Photographer profile not found."}), 404

    if photographer.get("approval_status") != "Approved":
        return jsonify({
            "success": False,
            "message": "Your photographer account is not approved yet.",
        }), 403

    bookings = db.list_bookings_for_photographer(photographer["photographer_id"])
    return jsonify({"success": True, "bookings": bookings})


@app.route("/api/photographer/bookings/<booking_id>/status", methods=["PATCH"])
@require_auth(role="photographer")
def update_booking_status(current_user, booking_id):
    photographer = db.get_photographer_by_user_id(current_user["user_id"])
    if not photographer or photographer.get("approval_status") != "Approved":
        return jsonify({"success": False, "message": "Approved photographer required."}), 403

    data = _get_payload()
    new_status = str(data.get("status", "")).strip()
    if new_status not in {"Pending", "Confirmed", "Completed", "Cancelled"}:
        return jsonify({"success": False, "message": "Invalid booking status."}), 400

    updated = db.update_booking_status(
        booking_id=booking_id,
        status=new_status,
        photographer_id=photographer["photographer_id"],
    )
    if not updated:
        return jsonify({"success": False, "message": "Booking not found."}), 404

    publish_notification(
        subject=f"Booking {new_status} - CaptureMoments",
        message=(
            f"Booking {booking_id} ({updated.get('service')}) for {updated.get('customer_name')} "
            f"is now {new_status}."
        ),
        event_type="booking_status_updated",
    )

    return jsonify({
        "success": True,
        "message": f"Booking marked as {new_status}.",
        "booking": updated,
    })


# ---------------- LOCAL DEMO S3 & FRONTEND SERVING ----------------

@app.route("/local-s3/<path:object_key>")
def serve_local_s3(object_key):
    if Config.AWS_MODE != "local":
        return jsonify({"success": False, "message": "Not found."}), 404
    return send_from_directory(LOCAL_DATA_DIR / "s3_uploads", object_key)


if Config.SERVE_FRONTEND and FRONTEND_DIR.exists():
    @app.route("/")
    def serve_index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.route("/<path:filename>")
    def serve_frontend_files(filename):
        if filename.startswith("api/"):
            return jsonify({"success": False, "message": "Endpoint not found."}), 404
        target = FRONTEND_DIR / filename
        if target.is_file():
            return send_from_directory(FRONTEND_DIR, filename)
        # Support clean route paths without .html extension
        html_target = FRONTEND_DIR / f"{filename}.html"
        if html_target.is_file():
            return send_from_directory(FRONTEND_DIR, f"{filename}.html")
        return jsonify({"success": False, "message": "Page not found."}), 404


if __name__ == "__main__":
    import os
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    print(f"CaptureMoments running in AWS_MODE={Config.AWS_MODE}")
    print(f"Local URL: http://127.0.0.1:{port} | LAN: http://0.0.0.0:{port}")
    app.run(host=host, port=port, debug=True)
