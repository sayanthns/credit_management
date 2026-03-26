import frappe
from frappe import _
from frappe.utils import today


@frappe.whitelist()
def close_lc(lc_name):
	"""Admin closes a Letter of Credit."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	doc = frappe.get_doc("Letter of Credit", lc_name)
	doc.status = "Closed"
	doc.closed_date = today()
	doc.save()
	frappe.db.commit()

	return {"success": True}
