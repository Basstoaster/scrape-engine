"""
Sanitize fixture JSON files: strip PII from staff/admin records.

Run after refreshing fixtures from the live IHSA API to remove real names
and phone numbers before committing. Idempotent — safe to re-run.

Sanitization rules:
- School-level fields (NameIHSA, NameFormal, Phone, Fax, Address, City, etc.)
  are kept as-is. Schools publish this info; it's business contact, not PII.
- Person-level records (anywhere with a PersonID + Name field) get:
    - Name -> "Person N"
    - LastName -> "Last N"
    - Phone -> "555-555-XXXX" (synthetic)
    - Fax -> "555-555-XXXY" (synthetic)
    - HasEmail kept as-is (bool, not an address)

Usage:
    python tests/fixtures/_sanitize.py
"""
import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent


def is_person_record(obj) -> bool:
    """A dict that looks like a per-person record (admin, coach, etc.)."""
    if not isinstance(obj, dict):
        return False
    return "PersonID" in obj and ("Name" in obj or "LastName" in obj)


def sanitize_person(obj: dict, idx: int) -> dict:
    """Replace person PII with synthetic placeholders."""
    n = idx + 1
    if "Name" in obj:
        # Preserve any title prefix shape ("Mr.", "Ms.", "Dr.") for parser realism
        title = ""
        original = obj["Name"]
        if isinstance(original, str):
            for t in ("Mr.", "Ms.", "Mrs.", "Dr.", "Coach"):
                if original.startswith(t):
                    title = t + " "
                    break
        obj["Name"] = f"{title}Person {n}"
    if "LastName" in obj:
        obj["LastName"] = f"Last{n}"
    if "FirstName" in obj:
        obj["FirstName"] = f"First{n}"
    if "Phone" in obj and obj["Phone"]:
        obj["Phone"] = f"555-555-{n:04d}"
    if "Fax" in obj and obj["Fax"]:
        obj["Fax"] = f"555-555-{(n + 5000) % 10000:04d}"
    return obj


def walk(node, person_counter):
    """Recursively walk and sanitize person records in place."""
    if isinstance(node, list):
        for item in node:
            if is_person_record(item):
                person_counter[0] += 1
                sanitize_person(item, person_counter[0])
            else:
                walk(item, person_counter)
    elif isinstance(node, dict):
        for v in node.values():
            walk(v, person_counter)


def main():
    fixture_files = sorted(FIXTURES_DIR.glob("school_*.json"))
    if not fixture_files:
        print("No fixtures found.")
        return
    for f in fixture_files:
        data = json.loads(f.read_text(encoding="utf-8"))
        counter = [0]
        walk(data, counter)
        f.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"  {f.name}: sanitized {counter[0]} person records")


if __name__ == "__main__":
    main()
