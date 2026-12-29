"""
Functional tests for splent_feature_contact.

Functional tests use Flask's test client to exercise full HTTP
request/response cycles (GET, POST, redirects, rendered HTML).
"""


def test_index_is_reachable(test_client):
    """Verify the feature index route exists (200 if public, 302 if login required)."""
    response = test_client.get("/contact")
    assert response.status_code in (200, 302)


def test_an_address_past_its_budget_is_told_to_wait(test_client, test_app):
    """A script used to fill the inbox: CONTACT_MAX_PER_HOUR messages an
    hour from one address, then the form refuses and stores nothing."""
    from splent_io.splent_feature_contact.models import ContactMessage
    from splent_io.splent_feature_contact.routes import contact_guard

    contact_guard.throttle.reset()
    test_app.config["CONTACT_MAX_PER_HOUR"] = 2
    data = {"name": "Ana", "email": "ana@example.com", "message": "Hola"}
    try:
        with test_app.app_context():
            before = ContactMessage.query.count()
        for _ in range(2):
            test_client.post("/contact", data=data)
        refused = test_client.post("/contact", data=data, follow_redirects=True)

        page = refused.get_data(as_text=True)
        assert "Too many messages" in page or "demasiados mensajes" in page
        with test_app.app_context():
            assert ContactMessage.query.count() == before + 2
    finally:
        test_app.config.pop("CONTACT_MAX_PER_HOUR", None)
        contact_guard.throttle.reset()


def test_a_refused_form_comes_back_as_it_was_filled(test_client, monkeypatch):
    """A captcha that failed answered with an empty form."""
    from splent_framework.guard import NOT_VERIFIED, Refused

    from splent_io.splent_feature_contact import routes

    monkeypatch.setattr(
        routes.contact_guard, "check", lambda *args, **kw: Refused(NOT_VERIFIED)
    )
    response = test_client.post(
        "/contact",
        data={
            "name": "Ana",
            "email": "ana@example.com",
            "subject": 'A "quoted" one',
            "message": "Three paragraphs </textarea><b>",
        },
    )

    page = response.get_data(as_text=True)
    assert response.status_code == 400
    assert "alert-danger" in page
    assert 'value="Ana"' in page
    assert 'value="ana@example.com"' in page
    assert "A &#34;quoted&#34; one" in page
    assert "Three paragraphs &lt;/textarea&gt;&lt;b&gt;</textarea>" in page


def test_a_form_nobody_has_sent_is_empty(test_client):
    page = test_client.get("/contact").get_data(as_text=True)
    assert 'name="email"' in page
    assert "None" not in page.split("<form", 1)[1].split("</form>")[0]
