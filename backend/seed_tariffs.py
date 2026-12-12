"""Seed default MSEDCL LT-I(B) tariff schedules into DynamoDB or local store."""

import argparse
import json
from pathlib import Path

from core.storage import get_store
from core.tariff import DEFAULT_TARIFF_SCHEDULES


def seed(fac_per_unit: float = 0.0) -> None:
    store = get_store()
    for conn_type, schedule in DEFAULT_TARIFF_SCHEDULES.items():
        item = {
            **schedule,
            "slabs": [dict(s) for s in schedule["slabs"]],
            "facPerUnit": float(fac_per_unit),
        }
        store.put_tariff(item)
        print(f"Seeded {item['tariffId']} ({conn_type}) with FAC={fac_per_unit}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed MSEDCL tariffs for Meter Mitra.")
    parser.add_argument("--fac", type=float, default=0.0, help="Monthly FAC in Rs/kWh")
    args = parser.parse_args()
    seed(args.fac)
