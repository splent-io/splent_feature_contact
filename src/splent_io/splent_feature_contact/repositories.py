from splent_io.splent_feature_contact.models import ContactMessage
from splent_framework.repositories.BaseRepository import BaseRepository


class ContactRepository(BaseRepository):
    def __init__(self):
        super().__init__(ContactMessage)

    def newest_first(self):
        """Every message, newest first, in an order rows cannot swap in."""
        return ContactMessage.query.order_by(
            ContactMessage.created_at.desc(), ContactMessage.id.desc()
        )

    def all_newest_first(self) -> list[ContactMessage]:
        return self.newest_first().all()

    def pending(self) -> list[ContactMessage]:
        return (
            ContactMessage.query.filter_by(read=False)
            .order_by(ContactMessage.created_at.desc())
            .all()
        )

    def count_pending(self) -> int:
        return ContactMessage.query.filter_by(read=False).count()
