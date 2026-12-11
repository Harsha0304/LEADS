"""Bulk lead import from a spreadsheet export: Meta Ads Manager (UTF-16, tab separated, phone as "p:+91…",
id as "l:123…"), Google Ads, or any sheet saved as CSV. Columns are matched by name, so the order does not matter."""
import csv
import io

from .models import normalize_phone

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000

# field -> header names that mean it (lower-case, spaces/dashes as underscores). First match wins.
ALIASES = {
    "name": ["full_name", "name", "customer_name", "lead_name", "your_name", "contact_name"],
    "phone": ["phone_number", "phone", "mobile", "mobile_number", "contact_number", "whatsapp", "whatsapp_number", "contact", "phone_no"],
    "email": ["email", "email_address", "e_mail"],
    "city": ["city", "location", "town", "area"],
    "budget": ["budget"],
    "interest": ["interest", "property_type", "requirement", "project", "project_name", "looking_for"],
    "campaign": ["campaign_name", "campaign", "utm_campaign", "ad_name", "adset_name", "form_name"],
    "message": ["message", "comments", "comment", "notes", "remarks", "query"],
    "id": ["id", "lead_id"],
}
# Meta custom questions arrive with the question as the header ("what_is_your_budget?"): match on a keyword.
CONTAINS = {"budget": "budget", "city": "city", "interest": "project"}


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _key(h: str) -> str:
    return "_".join((h or "").strip().lower().replace("-", " ").split())


def _clean(v) -> str:
    v = str(v or "").strip()
    return v[2:] if v[:2] in ("p:", "l:") else v  # Meta prefixes phones with "p:" and lead ids with "l:"


def parse(raw: bytes):
    """Returns (rows, columns_found, is_meta). Raises ValueError with a message for the user."""
    if len(raw) > MAX_BYTES:
        raise ValueError("The file is larger than 5 MB. Split it into smaller files.")
    if raw[:4] == b"PK\x03\x04":
        raise ValueError("This is an Excel file. In Excel choose File > Save as > CSV, then upload that.")
    text = _decode(raw)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel_tab if sample.count("\t") > sample.count(",") else csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = {_key(h): h for h in (reader.fieldnames or []) if h}
    if not headers:
        raise ValueError("The file has no header row.")
    cols = {}
    for field, names in ALIASES.items():
        hit = next((headers[n] for n in names if n in headers), None)
        if not hit and field in CONTAINS:
            hit = next((orig for k, orig in headers.items() if CONTAINS[field] in k), None)
        if hit:
            cols[field] = hit
    first, last = headers.get("first_name"), headers.get("last_name")
    if "phone" not in cols:
        raise ValueError("No phone column found. Name a column 'phone' (or 'phone_number' / 'mobile').")
    is_meta = "ad_name" in headers or "form_name" in headers or "is_organic" in headers
    rows = []
    for i, r in enumerate(reader, start=2):  # row 1 is the header
        if i - 1 > MAX_ROWS:
            raise ValueError(f"More than {MAX_ROWS} rows. Split the file and import it in parts.")
        get = lambda f: _clean(r.get(cols[f])) if f in cols else ""
        name = get("name") or " ".join(x for x in (_clean(r.get(first)) if first else "", _clean(r.get(last)) if last else "") if x)
        ext = get("id")
        rows.append({
            "row": i, "name": name[:160], "phone_raw": get("phone"), "phone": normalize_phone(get("phone")),
            "email": get("email")[:254], "city": get("city")[:80], "budget": get("budget")[:80], "interest": get("interest")[:160],
            "campaign": get("campaign")[:160], "message": get("message")[:2000],
            "external_id": f"meta:{ext}" if is_meta and ext else None,
        })
    return rows, sorted(cols), is_meta
