"""Storage abstraction supporting Amazon DynamoDB and local JSON persistence."""

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from .tariff import get_default_tariff


def _to_decimal(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _to_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_decimal(v) for v in obj]
    return obj


def _from_decimal(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        if obj == int(obj):
            return int(obj)
        return float(obj)
    if isinstance(obj, dict):
        return {k: _from_decimal(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_decimal(v) for v in obj]
    return obj


class LocalJsonStore:
    """File-backed store for local hackathon development without AWS credentials."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        default_path = Path(__file__).resolve().parent.parent / "local_data.json"
        self.path = Path(db_path or os.environ.get("METER_MITRA_LOCAL_DB", str(default_path)))
        if not self.path.exists():
            self._write({"users": {}, "readings": {}, "tariffs": {}})

    def _read(self) -> Dict[str, Any]:
        with self.path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _write(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        return self._read()["users"].get(user_id)

    def list_users(self) -> List[Dict[str, Any]]:
        return [
            u for u in self._read()["users"].values()
            if u.get("recordType") != "ACCOUNT"
        ]

    def get_account(self, account_id: str) -> Optional[Dict[str, Any]]:
        return self._read()["users"].get(f"acct#{account_id}")

    def put_account(self, account: Dict[str, Any]) -> Dict[str, Any]:
        data = self._read()
        data["users"][f"acct#{account['accountId']}"] = {
            **account,
            "userId": f"acct#{account['accountId']}",
            "recordType": "ACCOUNT",
        }
        self._write(data)
        return account

    def list_meters_for_account(self, account_id: str) -> List[Dict[str, Any]]:
        prefix = f"{account_id}::"
        meters = [
            u for uid, u in self._read()["users"].items()
            if uid.startswith(prefix) and u.get("recordType") != "ACCOUNT"
        ]
        return sorted(meters, key=lambda m: m.get("createdAt", m.get("updatedAt", "")))

    def put_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        data = self._read()
        data["users"][user["userId"]] = user
        self._write(data)
        return user

    def delete_user(self, user_id: str) -> None:
        data = self._read()
        data.get("users", {}).pop(user_id, None)
        self._write(data)

    def add_reading(self, reading: Dict[str, Any]) -> Dict[str, Any]:
        data = self._read()
        uid = reading["userId"]
        items = data["readings"].get(uid, [])
        items.append(reading)
        items.sort(key=lambda r: r["timestamp"])
        data["readings"][uid] = items
        self._write(data)
        return reading

    def list_readings(self, user_id: str) -> List[Dict[str, Any]]:
        items = self._read()["readings"].get(user_id, [])
        return sorted(items, key=lambda r: r["timestamp"])

    def clear_readings(self, user_id: str) -> None:
        data = self._read()
        data.get("readings", {}).pop(user_id, None)
        self._write(data)

    def delete_reading(self, user_id: str, reading_id: str) -> bool:
        data = self._read()
        items = data.get("readings", {}).get(user_id, [])
        remaining = [item for item in items if item.get("readingId") != reading_id]
        if len(remaining) == len(items):
            return False
        data["readings"][user_id] = remaining
        self._write(data)
        return True

    def get_tariff(self, connection_type: str = "SINGLE_PHASE") -> Dict[str, Any]:
        conn = (connection_type or "SINGLE_PHASE").upper()
        key = get_default_tariff(conn)["tariffId"]
        tariffs = self._read().get("tariffs", {})
        if key in tariffs:
            return tariffs[key]
        return get_default_tariff(conn)

    def put_tariff(self, tariff: Dict[str, Any]) -> Dict[str, Any]:
        data = self._read()
        data.setdefault("tariffs", {})[tariff["tariffId"]] = tariff
        self._write(data)
        return tariff


class DynamoStore:
    """DynamoDB-backed store for AWS deployment."""

    def __init__(self) -> None:
        import boto3  # type: ignore

        region = os.environ.get("AWS_REGION", "ap-south-1")
        ddb = boto3.resource("dynamodb", region_name=region)
        self.users_table = ddb.Table(os.environ["USERS_TABLE"])
        self.readings_table = ddb.Table(os.environ["READINGS_TABLE"])
        self.tariffs_table = ddb.Table(os.environ["TARIFFS_TABLE"])

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        resp = self.users_table.get_item(Key={"userId": user_id})
        item = resp.get("Item")
        return _from_decimal(item) if item else None

    def list_users(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        scan_kwargs: Dict[str, Any] = {}
        while True:
            resp = self.users_table.scan(**scan_kwargs)
            for item in resp.get("Items", []):
                decoded = _from_decimal(item)
                if decoded.get("recordType") != "ACCOUNT":
                    items.append(decoded)
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key
        return items

    def get_account(self, account_id: str) -> Optional[Dict[str, Any]]:
        resp = self.users_table.get_item(Key={"userId": f"acct#{account_id}"})
        item = resp.get("Item")
        return _from_decimal(item) if item else None

    def put_account(self, account: Dict[str, Any]) -> Dict[str, Any]:
        record = {
            **account,
            "userId": f"acct#{account['accountId']}",
            "recordType": "ACCOUNT",
        }
        self.users_table.put_item(Item=_to_decimal(record))
        return account

    def list_meters_for_account(self, account_id: str) -> List[Dict[str, Any]]:
        from boto3.dynamodb.conditions import Attr  # type: ignore

        prefix = f"{account_id}::"
        meters: List[Dict[str, Any]] = []
        scan_kwargs: Dict[str, Any] = {
            "FilterExpression": Attr("userId").begins_with(prefix)
        }
        while True:
            resp = self.users_table.scan(**scan_kwargs)
            for item in resp.get("Items", []):
                decoded = _from_decimal(item)
                if decoded.get("recordType") != "ACCOUNT":
                    meters.append(decoded)
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            scan_kwargs["ExclusiveStartKey"] = last_key
        return sorted(meters, key=lambda m: m.get("createdAt", m.get("updatedAt", "")))

    def put_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        self.users_table.put_item(Item=_to_decimal(user))
        return user

    def delete_user(self, user_id: str) -> None:
        self.users_table.delete_item(Key={"userId": user_id})

    def add_reading(self, reading: Dict[str, Any]) -> Dict[str, Any]:
        self.readings_table.put_item(Item=_to_decimal(reading))
        return reading

    def list_readings(self, user_id: str) -> List[Dict[str, Any]]:
        from boto3.dynamodb.conditions import Key  # type: ignore

        resp = self.readings_table.query(
            KeyConditionExpression=Key("userId").eq(user_id),
            ScanIndexForward=True,
        )
        return [_from_decimal(i) for i in resp.get("Items", [])]

    def clear_readings(self, user_id: str) -> None:
        items = self.list_readings(user_id)
        if not items:
            return
        with self.readings_table.batch_writer() as batch:
            for item in items:
                batch.delete_item(Key={"userId": user_id, "timestamp": item["timestamp"]})

    def delete_reading(self, user_id: str, reading_id: str) -> bool:
        items = self.list_readings(user_id)
        for item in items:
            if item.get("readingId") == reading_id:
                self.readings_table.delete_item(
                    Key={"userId": user_id, "timestamp": item["timestamp"]}
                )
                return True
        return False

    def get_tariff(self, connection_type: str = "SINGLE_PHASE") -> Dict[str, Any]:
        from boto3.dynamodb.conditions import Key  # type: ignore

        conn = (connection_type or "SINGLE_PHASE").upper()
        tariff_id = get_default_tariff(conn)["tariffId"]
        resp = self.tariffs_table.query(
            KeyConditionExpression=Key("tariffId").eq(tariff_id),
            ScanIndexForward=False,
            Limit=1,
        )
        items = resp.get("Items", [])
        if items:
            return _from_decimal(items[0])
        return get_default_tariff(conn)

    def put_tariff(self, tariff: Dict[str, Any]) -> Dict[str, Any]:
        self.tariffs_table.put_item(Item=_to_decimal(tariff))
        return tariff


def get_store():
    """Return DynamoStore when configured via env vars, otherwise LocalJsonStore."""
    if os.environ.get("USERS_TABLE") and os.environ.get("READINGS_TABLE") and os.environ.get("TARIFFS_TABLE"):
        return DynamoStore()
    return LocalJsonStore()
