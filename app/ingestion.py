import csv
import io
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List

REQUIRED = {"supplier_id", "supplier_name", "item_id", "unit_price",
            "offered_quantity", "currency"}


def validate_bid_csv(raw: bytes) -> Dict[str, Any]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return {"valid": False, "rows": [], "errors": ["File must be UTF-8 or UTF-8 with BOM."]}
    reader = csv.DictReader(io.StringIO(text))
    headers = set(reader.fieldnames or [])
    missing = sorted(REQUIRED - headers)
    if missing:
        return {"valid": False, "rows": [], "errors": [f"Missing required columns: {', '.join(missing)}"]}
    rows: List[dict] = []
    errors: List[str] = []
    for line_no, row in enumerate(reader, start=2):
        try:
            price = Decimal(row["unit_price"])
            quantity = Decimal(row["offered_quantity"])
            if price <= 0 or quantity <= 0:
                raise ValueError("unit_price and offered_quantity must be greater than zero")
            if not row["supplier_id"].strip() or not row["item_id"].strip():
                raise ValueError("supplier_id and item_id are required")
            rows.append({
                "supplier_id": row["supplier_id"].strip(),
                "supplier_name": row["supplier_name"].strip(),
                "item_id": row["item_id"].strip(),
                "unit_price": str(price),
                "offered_quantity": str(quantity),
                "currency": row["currency"].strip().upper()
            })
        except (InvalidOperation, ValueError, AttributeError) as exc:
            errors.append(f"Row {line_no}: {exc}")
    return {"valid": not errors, "rows": rows, "errors": errors}
