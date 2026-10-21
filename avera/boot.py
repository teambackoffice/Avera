from avera.install import BLOCKED_DOCTYPES, BLOCKED_PAGES


def boot_session(bootinfo):
    """Drop POS from the desk boot so it is not offered in search, even to Administrator."""
    user = bootinfo.get("user") or {}
    for key, value in user.items():
        if key.startswith("can_") or key in ("all_read", "in_create"):
            if isinstance(value, list):
                user[key] = [doctype for doctype in value if doctype not in BLOCKED_DOCTYPES]

    for report in BLOCKED_PAGES["Report"]:
        (user.get("all_reports") or {}).pop(report, None)

    for page in BLOCKED_PAGES["Page"]:
        (bootinfo.get("page_info") or {}).pop(page, None)
