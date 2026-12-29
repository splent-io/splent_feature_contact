from flask import flash, redirect, render_template, request, url_for
from flask_babel import gettext as _

from splent_io.splent_feature_contact import contact_bp
from splent_io.splent_feature_contact.signals import contact_created
from splent_framework.decorators.decorators import role_required
from splent_framework.guard import RATE_LIMITED, form_guard
from splent_framework.roles import PANEL_ROLES
from splent_framework.services.service_locator import service_proxy
from splent_framework.settings.settings_schema import get_config


contact_service = service_proxy("ContactService")


def _again(message, status):
    """The form as the visitor filled it, with what is wrong."""
    flash(message, "danger")
    return render_template("contact/index.html"), status


# Messages one address may send an hour (CONTACT_MAX_PER_HOUR), and the veto
# of contact-submitting, the signal a captcha listens to.
contact_guard = form_guard(
    "contact", "splent_feature_contact", per_address=5, setting="CONTACT_MAX_PER_HOUR"
)


# =====================================================================
# PUBLIC, the contact form
# =====================================================================
@contact_bp.route("/contact", methods=["GET", "POST"])
def index():
    if request.method == "GET":
        return render_template("contact/index.html")

    refused = contact_guard.check()
    if refused:
        if refused.reason == RATE_LIMITED:
            return _again(
                _("Too many messages from this address. Try again later."), 429
            )
        return _again(_("Spam check failed, please try again."), 400)

    name = (request.form.get("name") or "").strip()
    email = (request.form.get("email") or "").strip()
    subject = (request.form.get("subject") or "").strip()
    message = (request.form.get("message") or "").strip()

    if not (name and email and message):
        return _again(_("Name, email and message are required."), 400)

    contact_message = contact_service.create_message(
        name=name, email=email, subject=subject, message=message
    )

    # Notify the configured recipient. The message is already saved, so a mail
    # failure must not lose it, so wrap in try/except and still flash success.
    mail = service_proxy("MailService")
    recipient = get_config("contact").get("recipient") or ""
    if not recipient:
        try:
            recipient = mail.from_address()
        except Exception:
            recipient = None

    body = f"Name: {name}\nEmail: {email}\nSubject: {subject}\n\n{message}\n"
    if recipient:
        try:
            mail.send(
                to=recipient,
                subject="[Contact] " + (subject or "(no subject)"),
                body=body,
                reply_to=email,
            )
        except Exception:
            pass

    contact_created.send(None, message=contact_message)

    success = get_config("contact").get("success_message") or (
        "Thanks, we'll be in touch."
    )
    flash(success, "success")
    return redirect(url_for("contact.index"))


# =====================================================================
# ADMIN, inbox
# =====================================================================
@contact_bp.route("/admin/contact", methods=["GET"])
@role_required(*PANEL_ROLES)
def admin_index():
    page = contact_service.messages_page()
    return render_template("contact/admin/list.html", messages=page.items, page=page)


@contact_bp.route("/admin/contact/<int:message_id>/read", methods=["POST"])
@role_required(*PANEL_ROLES)
def admin_read(message_id):
    contact_service.mark_read(message_id)
    flash(_("Message marked as read."), "success")
    return redirect(url_for("contact.admin_index"))


@contact_bp.route("/admin/contact/<int:message_id>/delete", methods=["POST"])
@role_required(*PANEL_ROLES)
def admin_delete(message_id):
    contact_service.delete_message(message_id)
    flash(_("Message deleted."), "success")
    return redirect(url_for("contact.admin_index"))
