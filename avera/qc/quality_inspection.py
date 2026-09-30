def mark_unmeasured_readings_manual(doc, method):
    """ERPNext auto-rejects parameters that have no readings entered.
    Treat such parameters as manually inspected so the status chosen
    by the user is kept; rows with actual readings are still evaluated."""
    for row in doc.readings:
        if row.manual_inspection:
            continue

        has_value = any(
            (row.get(f"reading_{i}") or "").strip() for i in range(1, 11)
        ) or (row.get("reading_value") or "").strip()

        if not has_value:
            row.manual_inspection = 1
            if not row.status:
                row.status = "Accepted"


def sync_status_from_readings(doc, method):
    """Derive the overall inspection status from the parameter (reading) statuses.
    The inspection is Accepted only when every parameter is Accepted."""
    if not doc.readings:
        return

    all_accepted = all(row.status == "Accepted" for row in doc.readings)
    doc.status = "Accepted" if all_accepted else "Rejected"
