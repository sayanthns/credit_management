import frappe
from frappe import _
from frappe.utils import today, cint
from credit_management.credit_management.utils.pdf_generator import generate_application_pdf


@frappe.whitelist()
def submit_application(
	company_name,
	cr_number,
	vat_number,
	address_line1,
	city,
	country,
	contact_name,
	contact_phone,
	contact_email,
	requested_credit_limit,
	additional_notes=None,
	documents=None,
):
	"""Customer submits a new credit application."""
	user = frappe.session.user
	profile = frappe.db.get_value(
		"Customer Profile", {"linked_user": user}, "name"
	)
	if not profile:
		frappe.throw(_("No customer profile found for this user."), frappe.exceptions.ValidationError)

	# A customer can submit multiple applications
	doc = frappe.get_doc({
		"doctype": "Customer Application",
		"customer_profile": profile,
		"company_name": company_name,
		"cr_number": cr_number,
		"vat_number": vat_number,
		"address_line1": address_line1,
		"city": city,
		"country": country,
		"contact_name": contact_name,
		"contact_phone": contact_phone,
		"contact_email": contact_email,
		"requested_credit_limit": requested_credit_limit,
		"additional_notes": additional_notes,
		"status": "Submitted",
		"submission_date": today(),
	})

	if documents:
		if isinstance(documents, str):
			documents = frappe.parse_json(documents)
		for d in documents:
			doc.append("documents", {
				"document_type": d.get("document_type"),
				"file_attachment": d.get("file_attachment"),
				"expiry_date": d.get("expiry_date"),
			})

	doc.insert(ignore_permissions=True)

	# Generate and attach the application PDF
	try:
		generate_application_pdf(doc.name)
	except Exception:
		frappe.logger().error(f"PDF generation failed for {doc.name}", exc_info=True)

	frappe.db.commit()

	return {"application": doc.name}


@frappe.whitelist()
def get_my_application():
	"""Customer retrieves their latest application."""
	user = frappe.session.user
	profile = frappe.db.get_value(
		"Customer Profile", {"linked_user": user}, "name"
	)
	if not profile:
		frappe.throw(_("No customer profile found."), frappe.exceptions.ValidationError)

	app_name = frappe.db.get_value(
		"Customer Application",
		{"customer_profile": profile, "status": ["not in", ["Rejected"]]},
		"name",
		order_by="creation desc",
	)
	if not app_name:
		frappe.throw(_("No application found."), frappe.exceptions.DoesNotExistError)

	doc = frappe.get_doc("Customer Application", app_name)

	documents = []
	for d in doc.documents:
		documents.append({
			"document_type": d.document_type,
			"expiry_date": d.expiry_date,
			"expiry_status": d.expiry_status,
			"file_attachment": d.file_attachment,
		})

	return {
		"name": doc.name,
		"status": doc.status,
		"submission_date": doc.submission_date,
		"company_name": doc.company_name,
		"requested_credit_limit": doc.requested_credit_limit,
		"approved_credit_limit": doc.approved_credit_limit,
		"documents": documents,
		"original_pdf": doc.original_pdf,
		"stamped_document": doc.stamped_document,
	}


@frappe.whitelist()
def update_application_status(
	application_name, status, approved_credit_limit=None, internal_notes=None
):
	"""Admin updates application status."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	doc = frappe.get_doc("Customer Application", application_name)

	# Prevent editing finalised applications
	if doc.status in ("Approved", "Rejected"):
		frappe.throw(_("This application has been finalised and cannot be edited."))

	doc.status = status
	doc.reviewed_by = frappe.session.user

	if approved_credit_limit is not None:
		doc.approved_credit_limit = approved_credit_limit

	if internal_notes:
		doc.internal_notes = internal_notes

	doc.save()

	# If approved, update customer profile credit limit
	if status == "Approved" and approved_credit_limit:
		frappe.db.set_value(
			"Customer Profile",
			doc.customer_profile,
			"approved_credit_limit",
			approved_credit_limit,
		)

	frappe.db.commit()
	return {"success": True}


@frappe.whitelist()
def upload_stamped_document(application_name, file):
	"""Admin uploads the stamped (chambered) document."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	doc = frappe.get_doc("Customer Application", application_name)

	# file is already uploaded via Frappe's file handler;
	# we receive the file URL
	file_url = file
	if hasattr(file, "file_url"):
		file_url = file.file_url

	doc.stamped_document = file_url
	doc.stamped_upload_date = today()
	doc.save()
	frappe.db.commit()

	return {"file_url": file_url}


@frappe.whitelist()
def get_application_list(
	status=None, from_date=None, to_date=None, search=None, page=1, page_size=25
):
	"""Admin lists applications with filters and pagination."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	filters = {}
	if status:
		filters["status"] = status
	if from_date:
		filters["submission_date"] = [">=", from_date]
	if to_date:
		if "submission_date" in filters:
			filters["submission_date"] = ["between", [from_date, to_date]]
		else:
			filters["submission_date"] = ["<=", to_date]

	or_filters = {}
	if search:
		or_filters = {
			"company_name": ["like", f"%{search}%"],
			"name": ["like", f"%{search}%"],
		}

	page = cint(page)
	page_size = cint(page_size)
	start = (page - 1) * page_size

	applications = frappe.get_all(
		"Customer Application",
		filters=filters,
		or_filters=or_filters if or_filters else None,
		fields=[
			"name", "company_name", "status", "submission_date",
			"requested_credit_limit", "approved_credit_limit", "customer_profile",
		],
		order_by="creation desc",
		start=start,
		page_length=page_size,
	)

	total = frappe.db.count("Customer Application", filters=filters)

	return {
		"data": applications,
		"total": total,
		"page": page,
		"page_size": page_size,
	}


@frappe.whitelist()
def get_expiring_documents(from_date=None, to_date=None, limit=5):
	"""Return application documents expiring within a date range."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	from_date = from_date or today()
	if not to_date:
		from datetime import timedelta
		to_date = (frappe.utils.getdate(from_date) + timedelta(days=30)).isoformat()

	limit = cint(limit) or 5

	docs = frappe.db.sql("""
		SELECT ad.parent, ad.document_type, ad.expiry_date, ad.expiry_status
		FROM `tabApplication Document` ad
		INNER JOIN `tabCustomer Application` ca ON ca.name = ad.parent
		WHERE ad.expiry_date IS NOT NULL
		  AND ad.expiry_date >= %(from_date)s
		  AND ad.expiry_date <= %(to_date)s
		ORDER BY ad.expiry_date ASC
		LIMIT %(limit)s
	""", {"from_date": from_date, "to_date": to_date, "limit": limit}, as_dict=True)

	return docs


@frappe.whitelist()
def regenerate_application_pdf(application_name):
	"""Admin regenerates the PDF for an application (e.g. after status change)."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	file_url = generate_application_pdf(application_name)
	frappe.db.commit()
	return {"file_url": file_url}
