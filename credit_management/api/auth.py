import frappe
from frappe import _


@frappe.whitelist(allow_guest=True)
def register_customer(full_name, email, company_name, phone, password):
	"""Public endpoint: register a new customer user + profile."""
	if not all([full_name, email, company_name, phone, password]):
		frappe.throw(_("All fields are required."), frappe.exceptions.ValidationError)

	if frappe.db.exists("User", email):
		frappe.throw(_("A user with this email already exists."), frappe.exceptions.DuplicateEntryError)

	# Create User
	user = frappe.get_doc({
		"doctype": "User",
		"email": email,
		"first_name": full_name,
		"phone": phone,
		"new_password": password,
		"send_welcome_email": 1,
		"user_type": "Website User",
	})
	user.append("roles", {"role": "Customer"})
	user.insert(ignore_permissions=True)

	# Create Customer Profile
	profile = frappe.get_doc({
		"doctype": "Customer Profile",
		"company_name": company_name,
		"cr_number": "",
		"vat_number": "",
		"address_line1": "",
		"city": "",
		"country": "Saudi Arabia",
		"contact_name": full_name,
		"contact_phone": phone,
		"contact_email": email,
		"linked_user": email,
		"account_status": "Active",
	})
	profile.insert(ignore_permissions=True)

	frappe.db.commit()

	return {"user": email, "profile": profile.name}
