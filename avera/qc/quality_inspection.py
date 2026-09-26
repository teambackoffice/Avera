def sync_reading_status(doc, method):
    """Force all reading rows to match the parent inspection status
    when the user sets an overall Accepted/Rejected verdict manually."""
    if doc.status not in ("Accepted", "Rejected"):
        return

    for row in doc.readings:
        row.status = doc.status
        row.numeric = 1 if doc.status == "Rejected" else 0