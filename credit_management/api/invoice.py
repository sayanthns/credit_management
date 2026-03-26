import frappe
from frappe import _
from frappe.utils import today


@frappe.whitelist()
def close_invoice(invoice_name):
	"""Admin closes an invoice."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	doc = frappe.get_doc("Invoice Tracker", invoice_name)
	doc.status = "Closed"
	doc.closed_date = today()
	doc.closed_by = frappe.session.user
	doc.save()
	frappe.db.commit()

	return {"success": True}


@frappe.whitelist()
def set_next_reminder(invoice_name, next_reminder_date):
	"""Admin sets the next reminder date for an invoice."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	doc = frappe.get_doc("Invoice Tracker", invoice_name)
	doc.next_reminder_date = next_reminder_date
	doc.reminder_7d_sent = 0
	doc.save()
	frappe.db.commit()

	return {"success": True}
