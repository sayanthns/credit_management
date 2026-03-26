import frappe
from frappe import _
from frappe.utils import cint


@frappe.whitelist()
def get_activity_log(page=1, page_size=50, doctype_filter=None, doc_name=None):
	"""Return a chronological activity log across all credit management doctypes.
	Optionally filter by doctype_filter and/or doc_name for document-specific logs."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	page = cint(page) or 1
	page_size = cint(page_size) or 50
	start = (page - 1) * page_size

	doctypes = [
		"Customer Application",
		"Customer Profile",
		"Invoice Tracker",
		"Letter of Credit",
	]

	if doctype_filter and doctype_filter in doctypes:
		doctypes = [doctype_filter]

	# Build UNION query across all tracked doctypes
	queries = []
	for dt in doctypes:
		table = f"tab{dt}"
		name_filter = ""
		if doc_name:
			name_filter = f"WHERE name = '{frappe.db.escape(doc_name).strip(chr(39))}'"
		# Get creation events
		queries.append(f"""
			SELECT
				'{dt}' as doctype_name,
				name as doc_name,
				'Created' as action,
				owner as user,
				creation as timestamp,
				modified as modified_date
			FROM `{table}`
			{name_filter}
		""")
		# Get modification events (where modified != creation)
		mod_filter = "WHERE modified != creation"
		if doc_name:
			mod_filter += f" AND name = '{frappe.db.escape(doc_name).strip(chr(39))}'"
		queries.append(f"""
			SELECT
				'{dt}' as doctype_name,
				name as doc_name,
				'Modified' as action,
				modified_by as user,
				modified as timestamp,
				modified as modified_date
			FROM `{table}`
			{mod_filter}
		""")

	union_query = " UNION ALL ".join(queries)
	count_query = f"SELECT COUNT(*) FROM ({union_query}) as activity"
	total = frappe.db.sql(count_query)[0][0]

	full_query = f"""
		SELECT * FROM ({union_query}) as activity
		ORDER BY timestamp DESC
		LIMIT %(limit)s OFFSET %(offset)s
	"""
	logs = frappe.db.sql(full_query, {"limit": page_size, "offset": start}, as_dict=True)

	# Enrich with extra info
	for log in logs:
		if log["doctype_name"] == "Customer Application":
			row = frappe.db.get_value("Customer Application", log["doc_name"],
				["company_name", "status"], as_dict=True)
			if row:
				log["detail"] = row.get("company_name", "")
				log["status"] = row.get("status", "")
		elif log["doctype_name"] == "Customer Profile":
			row = frappe.db.get_value("Customer Profile", log["doc_name"],
				["company_name"], as_dict=True)
			if row:
				log["detail"] = row.get("company_name", "")
		elif log["doctype_name"] == "Invoice Tracker":
			row = frappe.db.get_value("Invoice Tracker", log["doc_name"],
				["invoice_number", "status", "company_name"], as_dict=True)
			if row:
				log["detail"] = f"{row.get('invoice_number', '')} — {row.get('company_name', '')}"
				log["status"] = row.get("status", "")
		elif log["doctype_name"] == "Letter of Credit":
			row = frappe.db.get_value("Letter of Credit", log["doc_name"],
				["lc_number", "status", "company_name"], as_dict=True)
			if row:
				log["detail"] = f"{row.get('lc_number', '')} — {row.get('company_name', '')}"
				log["status"] = row.get("status", "")

	return {"data": logs, "total": total, "page": page, "page_size": page_size}


@frappe.whitelist()
def get_all_documents(
	customer=None, expiry_status=None, sort_by="expiry_date", sort_order="asc",
	page=1, page_size=50
):
	"""Return all application documents across all applications with filtering."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	page = cint(page) or 1
	page_size = cint(page_size) or 50
	start = (page - 1) * page_size

	conditions = ["1=1"]
	params = {"limit": page_size, "offset": start}

	if customer:
		conditions.append("ca.customer_profile = %(customer)s")
		params["customer"] = customer

	if expiry_status:
		conditions.append("ad.expiry_status = %(expiry_status)s")
		params["expiry_status"] = expiry_status

	where_clause = " AND ".join(conditions)

	# Validate sort_by
	allowed_sort = {"expiry_date": "ad.expiry_date", "document_type": "ad.document_type", "creation": "ad.creation"}
	order_col = allowed_sort.get(sort_by, "ad.expiry_date")
	order_dir = "DESC" if sort_order.upper() == "DESC" else "ASC"

	count_query = f"""
		SELECT COUNT(*)
		FROM `tabApplication Document` ad
		INNER JOIN `tabCustomer Application` ca ON ca.name = ad.parent
		WHERE {where_clause}
	"""
	total = frappe.db.sql(count_query, params)[0][0]

	data_query = f"""
		SELECT
			ad.name, ad.document_type, ad.expiry_date, ad.expiry_status,
			ad.file_attachment, ad.parent as application,
			ca.company_name as customer_name, ca.customer_profile
		FROM `tabApplication Document` ad
		INNER JOIN `tabCustomer Application` ca ON ca.name = ad.parent
		WHERE {where_clause}
		ORDER BY {order_col} {order_dir}
		LIMIT %(limit)s OFFSET %(offset)s
	"""
	docs = frappe.db.sql(data_query, params, as_dict=True)

	return {"data": docs, "total": total, "page": page, "page_size": page_size}


@frappe.whitelist()
def get_customer_summary(customer):
	"""Admin gets a full summary of a customer: profile, applications, invoices, LCs."""
	if "Credit Admin" not in frappe.get_roles() and frappe.session.user != "Administrator":
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)

	profile = frappe.get_doc("Customer Profile", customer)

	applications = frappe.get_all(
		"Customer Application",
		filters={"customer_profile": customer},
		fields=["name", "status", "submission_date", "requested_credit_limit", "approved_credit_limit"],
		order_by="creation desc",
	)

	invoices = frappe.get_all(
		"Invoice Tracker",
		filters={"customer_profile": customer},
		fields=["name", "invoice_number", "invoice_amount", "due_date", "status", "invoice_date"],
		order_by="creation desc",
	)

	open_invoices = [inv for inv in invoices if inv.get("status") == "Open"]
	total_invoice_amount = sum(inv.get("invoice_amount", 0) for inv in open_invoices)

	lcs = frappe.get_all(
		"Letter of Credit",
		filters={"customer_profile": customer},
		fields=["name", "lc_number", "expiry_date", "amount", "status", "bank_ref_number"],
		order_by="creation desc",
	)

	open_lcs = [lc for lc in lcs if lc.get("status") == "Open"]

	# Collect documents from all applications
	documents = []
	for app in applications:
		app_docs = frappe.get_all(
			"Application Document",
			filters={"parent": app["name"]},
			fields=["document_type", "expiry_date", "expiry_status", "file_attachment"],
		)
		for d in app_docs:
			d["application"] = app["name"]
			documents.append(d)

	return {
		"profile": profile.as_dict(),
		"applications": applications,
		"open_invoices": len(open_invoices),
		"total_invoice_amount": total_invoice_amount,
		"invoices": invoices,
		"open_lcs": len(open_lcs),
		"lcs": lcs,
		"documents": documents,
	}
