import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import Config, LOCAL_DATA_DIR


class DuplicateEmailError(Exception):
    """Raised when attempting to register an already-used email address."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_item(item: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if item is None:
        return None
    normalized = dict(item)
    # Remove password_hash if callers accidentally serialize raw dict unless explicitly requested
    return normalized


class LocalDynamoStore:
    """
    DynamoDB-schema-compatible local JSON store for laptop demos before connecting AWS.
    Mirrors the exact partition keys and Global Secondary Indexes of the AWS DynamoDB tables.
    """

    def __init__(self, store_path: Path):
        self.store_path = store_path
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        if not self.store_path.exists():
            self._write_store({
                "users": {},
                "photographers": {},
                "bookings": {},
            })

    def _read_store(self) -> Dict[str, Dict[str, Any]]:
        with self.store_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _write_store(self, data: Dict[str, Dict[str, Any]]) -> None:
        with self.store_path.open("w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)

    def create_user(self, name: str, email: str, password_hash: str, role: str = "customer") -> Dict[str, Any]:
        email = email.strip().lower()
        with self._lock:
            data = self._read_store()
            for existing in data["users"].values():
                if existing.get("email") == email:
                    raise DuplicateEmailError("This email is already registered.")
            user_id = str(uuid.uuid4())
            item = {
                "user_id": user_id,
                "name": name,
                "username": "",
                "email": email,
                "phone": "",
                "address": "",
                "password_hash": password_hash,
                "role": role,
                "created_at": _utc_now_iso(),
            }
            data["users"][user_id] = item
            self._write_store(data)
            return dict(item)

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        email = email.strip().lower()
        with self._lock:
            data = self._read_store()
            for item in data["users"].values():
                if item.get("email") == email:
                    return dict(item)
        return None

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            item = data["users"].get(user_id)
            return dict(item) if item else None

    def update_user_profile(
        self, user_id: str, name: str, username: str = "", phone: str = "", address: str = ""
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            item = data["users"].get(user_id)
            if not item:
                return None
            item["name"] = name
            item["username"] = username
            item["phone"] = phone
            item["address"] = address
            self._write_store(data)
            return dict(item)

    def update_user_password(self, user_id: str, password_hash: str) -> bool:
        with self._lock:
            data = self._read_store()
            item = data["users"].get(user_id)
            if not item:
                return False
            item["password_hash"] = password_hash
            self._write_store(data)
            return True

    def create_photographer(
        self,
        user_id: str,
        name: str,
        email: str,
        account_type: str,
        studio_name: str,
        specialization: str,
        experience: str,
        bio: str,
        portfolio_url: str,
        portfolio_image_url: str = "",
        portfolio_image_key: str = "",
        gallery_images: Optional[List[Dict[str, str]]] = None,
        approval_status: str = "Pending",
    ) -> Dict[str, Any]:
        with self._lock:
            data = self._read_store()
            photographer_id = str(uuid.uuid4())
            item = {
                "photographer_id": photographer_id,
                "user_id": user_id,
                "name": name,
                "email": email.strip().lower(),
                "account_type": account_type,
                "studio_name": studio_name,
                "specialization": specialization,
                "experience": experience,
                "bio": bio,
                "portfolio_url": portfolio_url,
                "portfolio_image_url": portfolio_image_url,
                "portfolio_image_key": portfolio_image_key,
                "gallery_images": list(gallery_images or []),
                "approval_status": approval_status,
                "created_at": _utc_now_iso(),
            }
            data["photographers"][photographer_id] = item
            self._write_store(data)
            return dict(item)

    def get_photographer_by_user_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            for item in data["photographers"].values():
                if item.get("user_id") == user_id:
                    return dict(item)
        return None

    def get_photographer_by_id(self, photographer_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            item = data["photographers"].get(photographer_id)
            return dict(item) if item else None

    def list_photographers(self, include_pending: bool = True) -> List[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            items = list(data["photographers"].values())
        if not include_pending:
            items = [i for i in items if i.get("approval_status") == "Approved"]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def update_photographer_portfolio(
        self, photographer_id: str, portfolio_image_url: str, portfolio_image_key: str
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            item = data["photographers"].get(photographer_id)
            if not item:
                return None
            item["portfolio_image_url"] = portfolio_image_url
            item["portfolio_image_key"] = portfolio_image_key
            self._write_store(data)
            return dict(item)

    def add_photographer_gallery_images(
        self, photographer_id: str, new_images: List[Dict[str, str]]
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            item = data["photographers"].get(photographer_id)
            if not item:
                return None
            gallery = item.setdefault("gallery_images", [])
            gallery.extend(new_images)
            self._write_store(data)
            return dict(item)

    def create_booking(
        self,
        user_id: str,
        service: str,
        booking_date: str,
        booking_time: str,
        customer_name: str,
        customer_email: str,
        photographer_id: str = "",
        photographer_name: str = "",
        notes: str = "",
    ) -> Dict[str, Any]:
        with self._lock:
            data = self._read_store()
            booking_id = str(uuid.uuid4())
            item = {
                "booking_id": booking_id,
                "user_id": user_id,
                "photographer_id": photographer_id or "UNASSIGNED",
                "photographer_name": photographer_name,
                "service": service,
                "booking_date": booking_date,
                "booking_time": booking_time,
                "customer_name": customer_name,
                "customer_email": customer_email.strip().lower(),
                "notes": notes,
                "status": "Pending",
                "created_at": _utc_now_iso(),
            }
            data["bookings"][booking_id] = item
            self._write_store(data)
            return dict(item)

    def list_bookings_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            items = [
                dict(item)
                for item in data["bookings"].values()
                if item.get("user_id") == user_id
            ]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def list_bookings_for_photographer(self, photographer_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            items = [
                dict(item)
                for item in data["bookings"].values()
                if item.get("photographer_id") in (photographer_id, "UNASSIGNED", "", None)
            ]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def update_booking_status(
        self, booking_id: str, status: str, photographer_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            data = self._read_store()
            item = data["bookings"].get(booking_id)
            if not item:
                return None
            item["status"] = status
            if photographer_id and item.get("photographer_id") in ("UNASSIGNED", "", None):
                item["photographer_id"] = photographer_id
            self._write_store(data)
            return dict(item)


class DynamoDatabase:
    """AWS DynamoDB data access layer using boto3."""

    def __init__(self):
        import boto3
        from boto3.dynamodb.conditions import Key

        self._Key = Key
        kwargs: Dict[str, Any] = {"region_name": Config.AWS_REGION}
        if Config.DYNAMODB_ENDPOINT_URL:
            kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL

        self.dynamodb = boto3.resource("dynamodb", **kwargs)
        self.users_table = self.dynamodb.Table(Config.DYNAMODB_USERS_TABLE)
        self.photographers_table = self.dynamodb.Table(Config.DYNAMODB_PHOTOGRAPHERS_TABLE)
        self.bookings_table = self.dynamodb.Table(Config.DYNAMODB_BOOKINGS_TABLE)

    def create_user(self, name: str, email: str, password_hash: str, role: str = "customer") -> Dict[str, Any]:
        email = email.strip().lower()
        if self.get_user_by_email(email):
            raise DuplicateEmailError("This email is already registered.")

        user_id = str(uuid.uuid4())
        item = {
            "user_id": user_id,
            "name": name,
            "username": "",
            "email": email,
            "phone": "",
            "address": "",
            "password_hash": password_hash,
            "role": role,
            "created_at": _utc_now_iso(),
        }
        self.users_table.put_item(Item=item)
        return item

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        email = email.strip().lower()
        response = self.users_table.query(
            IndexName="email-index",
            KeyConditionExpression=self._Key("email").eq(email),
            Limit=1,
        )
        items = response.get("Items", [])
        return _normalize_item(items[0]) if items else None

    def get_user_by_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        response = self.users_table.get_item(Key={"user_id": user_id})
        return _normalize_item(response.get("Item"))

    def update_user_profile(
        self, user_id: str, name: str, username: str = "", phone: str = "", address: str = ""
    ) -> Optional[Dict[str, Any]]:
        response = self.users_table.update_item(
            Key={"user_id": user_id},
            UpdateExpression="SET #nm = :name, username = :username, phone = :phone, address = :address",
            ExpressionAttributeNames={"#nm": "name"},
            ExpressionAttributeValues={
                ":name": name,
                ":username": username,
                ":phone": phone,
                ":address": address,
            },
            ReturnValues="ALL_NEW",
        )
        return _normalize_item(response.get("Attributes"))

    def update_user_password(self, user_id: str, password_hash: str) -> bool:
        self.users_table.update_item(
            Key={"user_id": user_id},
            UpdateExpression="SET password_hash = :ph",
            ExpressionAttributeValues={":ph": password_hash},
        )
        return True

    def create_photographer(
        self,
        user_id: str,
        name: str,
        email: str,
        account_type: str,
        studio_name: str,
        specialization: str,
        experience: str,
        bio: str,
        portfolio_url: str,
        portfolio_image_url: str = "",
        portfolio_image_key: str = "",
        gallery_images: Optional[List[Dict[str, str]]] = None,
        approval_status: str = "Pending",
    ) -> Dict[str, Any]:
        photographer_id = str(uuid.uuid4())
        item = {
            "photographer_id": photographer_id,
            "user_id": user_id,
            "name": name,
            "email": email.strip().lower(),
            "account_type": account_type,
            "studio_name": studio_name,
            "specialization": specialization,
            "experience": experience,
            "bio": bio,
            "portfolio_url": portfolio_url,
            "portfolio_image_url": portfolio_image_url,
            "portfolio_image_key": portfolio_image_key,
            "gallery_images": list(gallery_images or []),
            "approval_status": approval_status,
            "created_at": _utc_now_iso(),
        }
        self.photographers_table.put_item(Item=item)
        return item

    def get_photographer_by_user_id(self, user_id: str) -> Optional[Dict[str, Any]]:
        response = self.photographers_table.query(
            IndexName="user_id-index",
            KeyConditionExpression=self._Key("user_id").eq(user_id),
            Limit=1,
        )
        items = response.get("Items", [])
        return _normalize_item(items[0]) if items else None

    def get_photographer_by_id(self, photographer_id: str) -> Optional[Dict[str, Any]]:
        response = self.photographers_table.get_item(Key={"photographer_id": photographer_id})
        return _normalize_item(response.get("Item"))

    def list_photographers(self, include_pending: bool = True) -> List[Dict[str, Any]]:
        response = self.photographers_table.scan()
        items = response.get("Items", [])
        while "LastEvaluatedKey" in response:
            response = self.photographers_table.scan(
                ExclusiveStartKey=response["LastEvaluatedKey"]
            )
            items.extend(response.get("Items", []))

        if not include_pending:
            items = [i for i in items if i.get("approval_status") == "Approved"]
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def update_photographer_portfolio(
        self, photographer_id: str, portfolio_image_url: str, portfolio_image_key: str
    ) -> Optional[Dict[str, Any]]:
        response = self.photographers_table.update_item(
            Key={"photographer_id": photographer_id},
            UpdateExpression="SET portfolio_image_url = :url, portfolio_image_key = :key",
            ExpressionAttributeValues={
                ":url": portfolio_image_url,
                ":key": portfolio_image_key,
            },
            ReturnValues="ALL_NEW",
        )
        return _normalize_item(response.get("Attributes"))

    def add_photographer_gallery_images(
        self, photographer_id: str, new_images: List[Dict[str, str]]
    ) -> Optional[Dict[str, Any]]:
        if not new_images:
            return self.get_photographer_by_id(photographer_id)
        response = self.photographers_table.update_item(
            Key={"photographer_id": photographer_id},
            UpdateExpression="SET gallery_images = list_append(if_not_exists(gallery_images, :empty), :new)",
            ExpressionAttributeValues={
                ":empty": [],
                ":new": new_images,
            },
            ReturnValues="ALL_NEW",
        )
        return _normalize_item(response.get("Attributes"))

    def create_booking(
        self,
        user_id: str,
        service: str,
        booking_date: str,
        booking_time: str,
        customer_name: str,
        customer_email: str,
        photographer_id: str = "",
        photographer_name: str = "",
        notes: str = "",
    ) -> Dict[str, Any]:
        booking_id = str(uuid.uuid4())
        item = {
            "booking_id": booking_id,
            "user_id": user_id,
            "photographer_id": photographer_id or "UNASSIGNED",
            "photographer_name": photographer_name,
            "service": service,
            "booking_date": booking_date,
            "booking_time": booking_time,
            "customer_name": customer_name,
            "customer_email": customer_email.strip().lower(),
            "notes": notes,
            "status": "Pending",
            "created_at": _utc_now_iso(),
        }
        self.bookings_table.put_item(Item=item)
        return item

    def list_bookings_by_user(self, user_id: str) -> List[Dict[str, Any]]:
        response = self.bookings_table.query(
            IndexName="user_id-index",
            KeyConditionExpression=self._Key("user_id").eq(user_id),
        )
        items = response.get("Items", [])
        items.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return items

    def list_bookings_for_photographer(self, photographer_id: str) -> List[Dict[str, Any]]:
        assigned = self.bookings_table.query(
            IndexName="photographer_id-index",
            KeyConditionExpression=self._Key("photographer_id").eq(photographer_id),
        ).get("Items", [])
        unassigned = self.bookings_table.query(
            IndexName="photographer_id-index",
            KeyConditionExpression=self._Key("photographer_id").eq("UNASSIGNED"),
        ).get("Items", [])
        combined = assigned + unassigned
        combined.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return combined

    def update_booking_status(
        self, booking_id: str, status: str, photographer_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        existing = self.bookings_table.get_item(Key={"booking_id": booking_id}).get("Item")
        if not existing:
            return None

        update_expr = "SET #st = :status"
        attr_names = {"#st": "status"}
        attr_values: Dict[str, Any] = {":status": status}

        if photographer_id and existing.get("photographer_id") in ("UNASSIGNED", "", None):
            update_expr += ", photographer_id = :pid"
            attr_values[":pid"] = photographer_id

        response = self.bookings_table.update_item(
            Key={"booking_id": booking_id},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=attr_names,
            ExpressionAttributeValues=attr_values,
            ReturnValues="ALL_NEW",
        )
        return _normalize_item(response.get("Attributes"))

    def add_photographer_gallery_images(
        self, photographer_id: str, new_images: List[Dict[str, str]]
    ) -> Optional[Dict[str, Any]]:
        if not new_images:
            return self.get_photographer_by_id(photographer_id)
        response = self.photographers_table.update_item(
            Key={"photographer_id": photographer_id},
            UpdateExpression="SET gallery_images = list_append(if_not_exists(gallery_images, :empty), :new)",
            ExpressionAttributeValues={
                ":empty": [],
                ":new": new_images,
            },
            ReturnValues="ALL_NEW",
        )
        return _normalize_item(response.get("Attributes"))


def get_database():
    if Config.AWS_MODE == "local":
        return LocalDynamoStore(LOCAL_DATA_DIR / "dynamodb_store.json")
    return DynamoDatabase()
