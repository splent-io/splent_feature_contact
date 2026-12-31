from splent_io.splent_feature_contact.repositories import ContactRepository
from splent_framework.services.BaseService import BaseService
from splent_framework.services.service_locator import service_proxy
from splent_framework.settings.settings_schema import get_config


class ContactService(BaseService):
    def __init__(self):
        super().__init__(ContactRepository())

    def all_messages(self):
        """Every message, newest first."""
        return self.repository.all_newest_first()

    def messages_newest_first(self):
        """The query of every message, for a screen to page."""
        return self.repository.newest_first()

    def pending_count(self) -> int:
        """How many messages are still unread (for the sidebar badge)."""
        return self.repository.count_pending()

    def create_message(self, name, email, subject, message):
        """Persist a submitted contact message and return it."""
        return self.repository.create(
            name=name,
            email=email,
            subject=subject or "",
            message=message,
            read=False,
        )

    def notify(self, message):
        """Mail a message to the configured recipient, or to the address the
        site sends from. It is already saved, so a mail that fails must not
        lose it."""
        mail = service_proxy("MailService")
        recipient = get_config("contact").get("recipient") or ""
        if not recipient:
            try:
                recipient = mail.from_address()
            except Exception:
                recipient = None
        if not recipient:
            return
        body = (
            f"Name: {message.name}\nEmail: {message.email}\n"
            f"Subject: {message.subject}\n\n{message.message}\n"
        )
        try:
            mail.send(
                to=recipient,
                subject="[Contact] " + (message.subject or "(no subject)"),
                body=body,
                reply_to=message.email,
            )
        except Exception:
            pass

    def mark_read(self, message_id):
        """Flag a message as read."""
        return self.repository.update(message_id, read=True)

    def delete_message(self, message_id):
        """Remove a message permanently."""
        return self.repository.delete(message_id)
