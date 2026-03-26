import frappe
from frappe import _
import json


SETTINGS_KEY = "credit_management_notification_settings"


def _check_admin():
	if "Credit Admin" not in frappe.get_roles() and "Administrator" != frappe.session.user:
		frappe.throw(_("Insufficient permissions."), frappe.PermissionError)


@frappe.whitelist()
def get_notification_settings():
	"""Retrieve notification settings stored in Singles."""
	_check_admin()

	raw = frappe.db.get_single_value("System Settings", SETTINGS_KEY)
	if raw:
		try:
			return json.loads(raw)
		except Exception:
			pass

	# If not in System Settings, try site config
	config = frappe.conf.get(SETTINGS_KEY)
	if config:
		return config

	# Return defaults
	return {
		"document_expiry_enabled": True,
		"invoice_reminder_enabled": True,
		"lc_expiry_enabled": True,
		"status_change_enabled": True,
		"email_frequency": "daily",
		"ai_analysis_enabled": False,
		"ai_provider": "claude",
		"ai_api_key": "",
	}


@frappe.whitelist()
def save_notification_settings(**kwargs):
	"""Save notification settings."""
	_check_admin()

	# Extract the relevant fields
	keys = [
		"document_expiry_enabled",
		"invoice_reminder_enabled",
		"lc_expiry_enabled",
		"status_change_enabled",
		"email_frequency",
		"ai_analysis_enabled",
		"ai_provider",
		"ai_api_key",
	]

	settings = {}
	for k in keys:
		if k in kwargs:
			settings[k] = kwargs[k]

	# Store in site config (persists across restarts)
	frappe.conf[SETTINGS_KEY] = settings
	site_config_path = frappe.get_site_path("site_config.json")

	import os
	if os.path.exists(site_config_path):
		with open(site_config_path, "r") as f:
			site_config = json.load(f)
		site_config[SETTINGS_KEY] = settings
		with open(site_config_path, "w") as f:
			json.dump(site_config, f, indent=1)

	frappe.db.commit()
	return {"success": True}


@frappe.whitelist()
def run_ai_analysis():
	"""Run AI analysis on system data to generate insights and smart notifications."""
	_check_admin()

	settings = get_notification_settings()

	if not settings.get("ai_analysis_enabled"):
		frappe.throw(_("AI analysis is not enabled. Enable it in Settings first."))

	api_key = settings.get("ai_api_key", "")
	provider = settings.get("ai_provider", "claude")

	if not api_key:
		frappe.throw(_("AI API key is not configured. Add it in Settings."))

	# Gather system data for analysis
	from frappe.utils import today, add_days

	today_str = today()
	in_30d = add_days(today_str, 30)

	# Expiring documents
	expiring_docs = frappe.get_all(
		"Application Document",
		filters=[
			["expiry_date", ">=", today_str],
			["expiry_date", "<=", in_30d],
		],
		fields=["parent", "document_type", "expiry_date"],
		order_by="expiry_date asc",
		limit_page_length=20,
	)

	# Overdue invoices
	overdue_invoices = frappe.get_all(
		"Invoice Tracker",
		filters=[["status", "=", "Open"], ["due_date", "<", today_str]],
		fields=["name", "invoice_number", "company_name", "due_date", "invoice_amount"],
		order_by="due_date asc",
		limit_page_length=20,
	)

	# Expiring LCs
	in_14d = add_days(today_str, 14)
	expiring_lcs = frappe.get_all(
		"Letter of Credit",
		filters=[["status", "=", "Open"], ["expiry_date", "<=", in_14d]],
		fields=["name", "lc_number", "company_name", "expiry_date", "amount"],
		order_by="expiry_date asc",
		limit_page_length=20,
	)

	# Pending applications
	pending_apps = frappe.get_all(
		"Customer Application",
		filters=[["status", "in", ["Submitted", "Under Review"]]],
		fields=["name", "company_name", "status", "submission_date", "requested_credit_limit"],
		order_by="submission_date asc",
		limit_page_length=20,
	)

	# Build prompt for AI
	data_summary = f"""
Today's date: {today_str}

EXPIRING DOCUMENTS (next 30 days): {len(expiring_docs)} documents
{_format_list(expiring_docs, ['parent', 'document_type', 'expiry_date'])}

OVERDUE INVOICES: {len(overdue_invoices)} invoices
{_format_list(overdue_invoices, ['invoice_number', 'company_name', 'due_date', 'invoice_amount'])}

EXPIRING LETTERS OF CREDIT (next 14 days): {len(expiring_lcs)} LCs
{_format_list(expiring_lcs, ['lc_number', 'company_name', 'expiry_date', 'amount'])}

PENDING APPLICATIONS: {len(pending_apps)} applications
{_format_list(pending_apps, ['name', 'company_name', 'status', 'submission_date', 'requested_credit_limit'])}
"""

	prompt = f"""You are a credit management system analyst. Analyze the following data and provide:

1. **Urgent Actions** - Items requiring immediate attention
2. **Risk Summary** - Overall risk assessment of the portfolio
3. **Recommendations** - Specific actions the admin should take
4. **Notification Priority** - Which notifications should be sent first

Keep the analysis concise and actionable. Use bullet points.

{data_summary}"""

	# Call AI provider
	analysis = _call_ai(provider, api_key, prompt)

	return {"analysis": analysis}


def _format_list(items, fields):
	if not items:
		return "  None\n"
	lines = []
	for item in items:
		parts = [f"{f}: {item.get(f, 'N/A')}" for f in fields]
		lines.append("  - " + " | ".join(parts))
	return "\n".join(lines)


def _call_ai(provider, api_key, prompt):
	"""Call the AI provider API."""
	import requests

	if provider == "claude":
		response = requests.post(
			"https://api.anthropic.com/v1/messages",
			headers={
				"x-api-key": api_key,
				"anthropic-version": "2023-06-01",
				"content-type": "application/json",
			},
			json={
				"model": "claude-sonnet-4-20250514",
				"max_tokens": 1024,
				"messages": [{"role": "user", "content": prompt}],
			},
			timeout=30,
		)
		if response.status_code != 200:
			frappe.throw(_(f"AI API error: {response.status_code} - {response.text[:200]}"))
		data = response.json()
		return data["content"][0]["text"]

	elif provider == "openai":
		response = requests.post(
			"https://api.openai.com/v1/chat/completions",
			headers={
				"Authorization": f"Bearer {api_key}",
				"Content-Type": "application/json",
			},
			json={
				"model": "gpt-4o-mini",
				"messages": [{"role": "user", "content": prompt}],
				"max_tokens": 1024,
			},
			timeout=30,
		)
		if response.status_code != 200:
			frappe.throw(_(f"AI API error: {response.status_code} - {response.text[:200]}"))
		data = response.json()
		return data["choices"][0]["message"]["content"]

	else:
		frappe.throw(_(f"Unknown AI provider: {provider}"))
