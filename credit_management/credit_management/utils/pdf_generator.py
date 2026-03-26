import frappe
from frappe.utils import now


def generate_application_pdf(application_name):
	"""Generate a PDF for the given Customer Application and attach it.

	Uses Frappe's Jinja environment to render the HTML template,
	then converts to PDF via WeasyPrint (bundled with Frappe).

	Returns the file URL of the attached PDF.
	"""
	doc = frappe.get_doc("Customer Application", application_name)

	# Build template context
	documents = []
	for d in doc.documents:
		documents.append({
			"document_type": d.document_type,
			"expiry_date": str(d.expiry_date) if d.expiry_date else None,
			"expiry_status": d.expiry_status,
		})

	context = {
		"name": doc.name,
		"status": doc.status,
		"submission_date": str(doc.submission_date) if doc.submission_date else "",
		"company_name": doc.company_name,
		"cr_number": doc.cr_number,
		"vat_number": doc.vat_number,
		"address_line1": doc.address_line1,
		"city": doc.city,
		"country": doc.country,
		"contact_name": doc.contact_name,
		"contact_phone": doc.contact_phone,
		"contact_email": doc.contact_email,
		"requested_credit_limit": doc.requested_credit_limit or 0,
		"approved_credit_limit": doc.approved_credit_limit,
		"additional_notes": doc.additional_notes,
		"documents": documents,
		"now": now(),
	}

	# Render HTML from template
	html = frappe.render_template(
		"templates/print/credit_application.html",
		context,
	)

	# Convert to PDF
	pdf_content = get_pdf(html)

	# Save as private file attached to the application
	filename = f"{doc.name}.pdf"
	file_doc = frappe.get_doc({
		"doctype": "File",
		"file_name": filename,
		"content": pdf_content,
		"is_private": 1,
		"attached_to_doctype": "Customer Application",
		"attached_to_name": doc.name,
	})
	file_doc.save(ignore_permissions=True)

	# Update the original_pdf field
	doc.db_set("original_pdf", file_doc.file_url, update_modified=False)

	return file_doc.file_url


def get_pdf(html):
	"""Convert HTML string to PDF bytes using WeasyPrint or Frappe's built-in."""
	try:
		# Frappe v15+ ships with frappe.utils.pdf.get_pdf
		from frappe.utils.pdf import get_pdf as frappe_get_pdf
		return frappe_get_pdf(html)
	except ImportError:
		pass

	# Fallback: use WeasyPrint directly
	from weasyprint import HTML
	return HTML(string=html).write_pdf()
