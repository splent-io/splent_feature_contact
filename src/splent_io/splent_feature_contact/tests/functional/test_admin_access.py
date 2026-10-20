"""Only the panel's accounts read the contact inbox.

The inbox only asked for a login, so any registered account could read
every message visitors sent, with their names and email addresses, mark
them read and delete them, and the sidebar offered the link to everyone.
Staff and admins get in, a plain account gets 403 and an anonymous visitor
is sent to log in, while the contact form opens without an account. Another
feature can decide for these screens with an access policy, and the sidebar
link follows it.

Every test here runs without the access policies other features register at
startup, so the product's own policies cannot open or close these screens
behind the test's back. They come back when each test ends.
"""

import re

import pytest
from flask_login import login_user

from splent_framework.db import db
from splent_framework.decorators.decorators import register_access_policy
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_auth.repositories import UserRepository
from splent_io.splent_feature_contact.models import ContactMessage
from splent_io.splent_feature_contact.services import ContactService

pytestmark = pytest.mark.usefixtures("no_access_policies")

PACKAGE = "splent_io.splent_feature_contact"

# What a visitor sends through the public form.
VISITOR_FORM = {
    "name": "Visitor",
    "email": "sent-without-an-account@example.com",
    "subject": "Hello",
    "message": "Sent without an account.",
}


def _untouched():
    """The message is still there and still unread."""
    return [(m.message, m.read) for m in ContactMessage.query.all()] == [
        ("Only the panel should read this.", False)
    ]


def _marked_read(message_id):
    return db.session.get(ContactMessage, message_id).read is True


def _deleted(message_id):
    return db.session.get(ContactMessage, message_id) is None


def _stored_and_back_to_the_form(response):
    return response.headers["Location"].endswith("/contact") and [
        m.email for m in ContactMessage.query.all()
    ] == [VISITOR_FORM["email"]]


# Every admin route of the feature, what a panel account gets back and, for
# a POST, what it must have changed. The id in a rule is replaced with a
# real, unread message. test_every_route_is_classified keeps the list
# complete, so a new route cannot skip these checks.
ADMIN_ENDPOINTS = [
    ("GET", "/admin/contact", 200, None),
    ("POST", "/admin/contact/<int:message_id>/read", 302, _marked_read),
    ("POST", "/admin/contact/<int:message_id>/delete", 302, _deleted),
]

# Every other rule the feature serves, open to everyone, what a visitor
# without an account gets back and, for a POST, what it must have done.
PUBLIC_ENDPOINTS = [
    ("GET", "/contact", 200, None),
    ("POST", "/contact", 302, _stored_and_back_to_the_form),
]


class _NoMail:
    """A mail service that sends nothing, so no test waits on SMTP."""

    def from_address(self):
        return "inbox@example.com"

    def send(self, **kwargs):
        return True


def _ids(endpoint):
    method, rule, *_ = endpoint
    return f"{method} {rule}"


def _served(app):
    """The rules this feature's own views serve, by the module defining them.

    A refiner adds routes to this blueprint through extends.routes from its
    own package, and the blueprint's assets route is the framework's, so
    neither belongs to this feature and neither is classified here.
    """
    served = set()
    for rule in app.url_map.iter_rules():
        module = getattr(app.view_functions[rule.endpoint], "__module__", "") or ""
        if module == PACKAGE or module.startswith(PACKAGE + "."):
            for method in rule.methods - {"HEAD", "OPTIONS"}:
                served.add((method, rule.rule))
    return served


def _account(test_client, email, role):
    with test_client.application.app_context():
        user = UserRepository().create(
            email=email, password="analytical", active=True, role=role
        )
        return user.id


def _sign_in_as(test_client, user_id):
    with test_client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def _sign_in(test_client, role):
    _sign_in_as(test_client, _account(test_client, f"{role}-contact@example.com", role))


def _message(test_client):
    with test_client.application.app_context():
        message = ContactService().create_message(
            name="Visitor",
            email="visitor@example.com",
            subject="Hello",
            message="Only the panel should read this.",
        )
        return message.id


def _call(test_client, method, rule):
    """Send the request against a fresh message and return it with its id."""
    message_id = _message(test_client)
    url = re.sub(r"<[^>]+>", str(message_id), rule)
    if method == "POST":
        return test_client.post(url), message_id
    return test_client.get(url), message_id


def _public_call(test_client, method, rule):
    if method == "POST":
        return test_client.post(rule, data=VISITOR_FORM)
    return test_client.get(rule)


def _sidebar_link(test_client, user_id):
    from splent_io.splent_feature_contact.hooks import contact_admin_link

    with test_client.application.test_request_context():
        login_user(db.session.get(User, user_id))
        return contact_admin_link()


@pytest.mark.parametrize("endpoint", ADMIN_ENDPOINTS, ids=_ids)
def test_anonymous_is_sent_to_log_in(test_client, endpoint):
    method, rule, *_ = endpoint
    response, _message_id = _call(test_client, method, rule)
    assert response.status_code == 302
    assert "login" in response.headers["Location"]
    with test_client.application.app_context():
        assert _untouched()


@pytest.mark.parametrize("endpoint", ADMIN_ENDPOINTS, ids=_ids)
def test_a_plain_account_is_refused(test_client, endpoint):
    method, rule, *_ = endpoint
    _sign_in(test_client, "user")
    response, _message_id = _call(test_client, method, rule)
    assert response.status_code == 403
    assert b"Only the panel should read this." not in response.data
    with test_client.application.app_context():
        assert _untouched()


@pytest.mark.parametrize("role", ["staff", "admin"])
@pytest.mark.parametrize("endpoint", ADMIN_ENDPOINTS, ids=_ids)
def test_a_panel_account_gets_in(test_client, endpoint, role):
    method, rule, expected, changed = endpoint
    _sign_in(test_client, role)
    response, message_id = _call(test_client, method, rule)
    assert response.status_code == expected
    if expected == 302:
        assert "login" not in response.headers["Location"]
    with test_client.application.app_context():
        if changed is None:
            # A GET only reads, so the message stays unread.
            assert _untouched()
        else:
            assert changed(message_id)


@pytest.mark.parametrize("endpoint", PUBLIC_ENDPOINTS, ids=_ids)
def test_a_public_route_opens_without_an_account(test_client, monkeypatch, endpoint):
    method, rule, expected, done = endpoint
    # A blank Turnstile secret keeps a captcha feature from vetoing a request
    # that carries no token, and a mail feature sends nothing. This test is
    # about who may send the form.
    app = test_client.application
    monkeypatch.setitem(app.config, "TURNSTILE_SECRET_KEY", "")
    services = getattr(app, "splent_services", {})
    if "MailService" in services:
        monkeypatch.setitem(services, "MailService", _NoMail)
    response = _public_call(test_client, method, rule)
    assert response.status_code == expected
    if expected == 302:
        assert "login" not in response.headers["Location"]
    if done is not None:
        with app.app_context():
            assert done(response)


def test_every_route_is_classified(test_app):
    """A new route of any kind fails here until it joins one of the two lists."""
    served = _served(test_app)
    gated = {(method, rule) for method, rule, *_ in ADMIN_ENDPOINTS}
    public = {(method, rule) for method, rule, *_ in PUBLIC_ENDPOINTS}
    assert all(rule.startswith("/admin") for _, rule in gated)
    assert not any(rule.startswith("/admin") for _, rule in public)
    assert sorted(served - gated - public) == [], "classify these routes"
    assert sorted((gated | public) - served) == [], "these routes are gone"


@pytest.mark.parametrize(
    "role, shown", [("user", False), ("staff", True), ("admin", True)]
)
def test_the_sidebar_link_is_only_for_the_panel(test_client, role, shown):
    user_id = _account(test_client, f"sidebar-{role}-contact@example.com", role)
    assert ("/admin/contact" in _sidebar_link(test_client, user_id)) is shown


def test_an_access_policy_decides_for_the_screens_and_the_link(
    test_client, no_access_policies
):
    reader_id = _account(test_client, "reader-contact@example.com", "user")
    staff_id = _account(test_client, "staff-kept-out-contact@example.com", "staff")

    def inbox_readers(user, endpoint, view_args):
        if user.id == reader_id:
            return True
        if user.id == staff_id:
            return False
        return None

    # Registered inside no_access_policies, so it goes when the test ends and
    # the policies other features registered at startup come back.
    register_access_policy("contact.admin", inbox_readers)

    # A plain account the policy lets in sees the link and opens the screen.
    assert "/admin/contact" in _sidebar_link(test_client, reader_id)
    _sign_in_as(test_client, reader_id)
    assert test_client.get("/admin/contact").status_code == 200

    # A staff account the policy refuses gets no link, and 403.
    assert _sidebar_link(test_client, staff_id) == ""
    _sign_in_as(test_client, staff_id)
    assert test_client.get("/admin/contact").status_code == 403
