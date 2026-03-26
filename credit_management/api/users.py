import frappe
from frappe import _

MANAGED_ROLES = {"Customer", "Credit Admin"}


def _check_admin():
	if "Credit Admin" not in frappe.get_roles() and "Administrator" != frappe.session.user:
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)


@frappe.whitelist()
def list_users():
	"""Admin lists users filtered to system-managed roles."""
	_check_admin()

	users = frappe.get_all(
		"User",
		filters={"user_type": ["in", ["System User", "Website User"]], "name": ["not in", ["Administrator", "Guest"]]},
		fields=["name", "full_name", "email", "enabled", "user_type", "creation", "last_login"],
		order_by="full_name asc",
	)

	for user in users:
		roles = frappe.get_all(
			"Has Role",
			filters={"parent": user["name"], "role": ["in", list(MANAGED_ROLES)]},
			pluck="role",
		)
		user["roles"] = roles

	# Only return users that have at least one managed role
	users = [u for u in users if u["roles"]]

	return users


@frappe.whitelist()
def create_user(full_name, email, role, send_welcome_email=True):
	"""Admin creates a new user with a specified role."""
	_check_admin()

	if role not in MANAGED_ROLES:
		frappe.throw(_("Invalid role: {0}").format(role), frappe.exceptions.ValidationError)

	if frappe.db.exists("User", email):
		frappe.throw(_("A user with this email already exists."), frappe.exceptions.DuplicateEntryError)

	user_type = "Website User" if role == "Customer" else "System User"

	user = frappe.get_doc({
		"doctype": "User",
		"email": email,
		"first_name": full_name,
		"send_welcome_email": 1 if send_welcome_email else 0,
		"user_type": user_type,
	})
	user.append("roles", {"role": role})
	user.insert(ignore_permissions=True)
	frappe.db.commit()

	return {"user": email, "role": role}


@frappe.whitelist()
def deactivate_user(user_email):
	"""Admin disables a user."""
	_check_admin()

	if not frappe.db.exists("User", user_email):
		frappe.throw(_("User not found."), frappe.exceptions.DoesNotExistError)

	frappe.db.set_value("User", user_email, "enabled", 0)
	frappe.db.commit()

	return {"success": True}


@frappe.whitelist()
def activate_user(user_email):
	"""Admin enables a previously disabled user."""
	_check_admin()

	if not frappe.db.exists("User", user_email):
		frappe.throw(_("User not found."), frappe.exceptions.DoesNotExistError)

	frappe.db.set_value("User", user_email, "enabled", 1)
	frappe.db.commit()

	return {"success": True}


@frappe.whitelist()
def delete_user(user_email):
	"""Admin deletes a user permanently."""
	_check_admin()

	if not frappe.db.exists("User", user_email):
		frappe.throw(_("User not found."), frappe.exceptions.DoesNotExistError)

	# Don't allow deleting Administrator
	if user_email == "Administrator":
		frappe.throw(_("Cannot delete Administrator."), frappe.exceptions.ValidationError)

	frappe.delete_doc("User", user_email, ignore_permissions=True)
	frappe.db.commit()

	return {"success": True}


@frappe.whitelist()
def send_password_reset(user_email):
	"""Send password reset email to user."""
	_check_admin()

	if not frappe.db.exists("User", user_email):
		frappe.throw(_("User not found."), frappe.exceptions.DoesNotExistError)

	try:
		from frappe.core.doctype.user.user import reset_password
		reset_password(user_email)
	except Exception as e:
		error_msg = str(e)
		if "not verified" in error_msg.lower() or "smtp" in error_msg.lower() or "email" in error_msg.lower():
			# Generate reset link manually when email sending fails
			from frappe.utils import get_url, random_string
			key = random_string(32)
			frappe.db.set_value("User", user_email, "reset_password_key", key)
			frappe.db.commit()
			reset_link = get_url(f"/update-password?key={key}")
			return {
				"success": True,
				"email_failed": True,
				"reset_link": reset_link,
				"message": f"Email delivery failed. Share this password reset link with the user manually."
			}
		raise

	return {"success": True}
