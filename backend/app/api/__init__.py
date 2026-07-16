# API package — routers are imported directly in app/main.py.
# This file keeps the package importable and documents available modules.
#
# Available routers:
#   app.api.auth         – /api/auth       (register, login, profile)
#   app.api.leads        – /api/leads      (CRUD + soft-delete + CSV import)
#   app.api.email_drafts – /api/email-drafts (approval workflow)
#   app.api.pipeline     – /api/leads/{id}/process (AI qualification pipeline)
#   app.api.analytics    – /api/analytics  (summary + pipeline breakdown)
