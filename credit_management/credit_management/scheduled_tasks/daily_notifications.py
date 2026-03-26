import frappe
from frappe.utils import nowdate, add_days, getdate


def run_all():
    """Daily scheduled task: send expiry alerts, invoice reminders, and LC alerts."""
    today = getdate(nowdate())

    send_document_expiry_alerts(today)
    send_invoice_reminders(today)
    send_lc_expiry_alerts(today)


def send_document_expiry_alerts(today):
    """Alert when customer documents are expiring at 30d, 15d, 7d, and on expiry day."""
    thresholds = [30, 15, 7, 0]
    date_fields = [
        ("cr_certificate_expiry", "CR Certificate"),
        ("vat_certificate_expiry", "VAT Certificate"),
        ("coc_certificate_expiry", "COC Certificate"),
        ("saudization_certificate_expiry", "Saudization Certificate"),
        ("social_insurance_expiry", "Social Insurance"),
        ("zakat_certificate_expiry", "Zakat Certificate"),
    ]

    for days in thresholds:
        target_date = add_days(today, days)
        for field_name, doc_label in date_fields:
            profiles = frappe.get_list(
                "Customer Profile",
                filters={field_name: target_date},
                fields=["name", "company_name", field_name],
            )
            for p in profiles:
                _log_notification(
                    doctype="Customer Profile",
                    doc_name=p.name,
                    notification_type="Document Expiry",
                    message=f"{doc_label} for {p.company_name} expires in {days} day(s) on {target_date}",
                )


def send_invoice_reminders(today):
    """Remind about open invoices every 7 days past due, and on custom reminder dates."""
    open_invoices = frappe.get_list(
        "Invoice Tracker",
        filters={"status": "Open"},
        fields=["name", "company_name", "invoice_number", "due_date", "next_reminder_date"],
    )

    for inv in open_invoices:
        due = getdate(inv.due_date)
        days_overdue = (today - due).days

        send = False
        if inv.next_reminder_date and getdate(inv.next_reminder_date) == today:
            send = True
        elif days_overdue > 0 and days_overdue % 7 == 0:
            send = True

        if send:
            _log_notification(
                doctype="Invoice Tracker",
                doc_name=inv.name,
                notification_type="Invoice Reminder",
                message=f"Invoice {inv.invoice_number} ({inv.company_name}) is {days_overdue} day(s) overdue. Due: {inv.due_date}",
            )


def send_lc_expiry_alerts(today):
    """Alert when Letters of Credit are expiring within 4 days."""
    threshold = add_days(today, 4)
    lcs = frappe.get_list(
        "Letter of Credit",
        filters={"status": "Open", "expiry_date": ["<=", threshold]},
        fields=["name", "company_name", "lc_number", "expiry_date"],
    )

    for lc in lcs:
        days_left = (getdate(lc.expiry_date) - today).days
        _log_notification(
            doctype="Letter of Credit",
            doc_name=lc.name,
            notification_type="LC Expiry",
            message=f"LC {lc.lc_number} ({lc.company_name}) expires in {days_left} day(s) on {lc.expiry_date}",
        )


def _log_notification(doctype, doc_name, notification_type, message):
    """Create a notification log entry and send email to Habil role users."""
    try:
        log = frappe.get_doc({
            "doctype": "CM Notification Log",
            "notification_type": notification_type,
            "related_doctype": doctype,
            "related_document": doc_name,
            "message": message,
            "sent_at": frappe.utils.now_datetime(),
        })
        log.insert(ignore_permissions=True)
        frappe.db.commit()

        # Send email to all users with Habil role
        habil_users = frappe.get_list(
            "Has Role",
            filters={"role": "Habil", "parenttype": "User"},
            fields=["parent"],
        )
        recipients = [u.parent for u in habil_users if u.parent != "Administrator"]

        if recipients:
            frappe.sendmail(
                recipients=recipients,
                subject=f"[Credit Management] {notification_type}",
                message=message,
            )
    except Exception:
        frappe.log_error(f"Failed to send notification: {message}")
