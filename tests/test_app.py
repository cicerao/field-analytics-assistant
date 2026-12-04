"""Run the Streamlit screen headless. Skipped when Streamlit is not installed."""
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from field_analytics import usage  # noqa: E402
from field_analytics.config import ROOT  # noqa: E402


def box(app, label):
    return next(b for b in app.selectbox if b.label == label)


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return AppTest.from_file(str(ROOT / "app" / "app.py"), default_timeout=30)


def test_screen_renders_a_metric_without_a_model(app):
    app.run()
    assert not app.exception
    assert box(app, "Metric").value == "production_tons"
    assert any("covering north, river, ridge" in c.value for c in app.caption)


def test_changing_role_changes_what_the_screen_can_read(app):
    app.run()
    box(app, "Role").set_value("midwest_sales_manager").run()
    assert not app.exception
    assert box(app, "Metric").options == ["sales_revenue", "units_sold", "average_selling_price", "discount_rate_pct"]
    assert any("covering midwest" in c.value for c in app.caption)


def test_screen_queries_show_up_as_product_signal(app):
    app.run()
    assert any(e["kind"] == "query" and e["metric"] == "production_tons" for e in usage.read())


def test_control_room_shows_only_the_sites_the_role_can_read(app):
    app.run()
    box(app, "Role").set_value("north_supervisor").run()
    assert not app.exception
    assert next(m for m in app.metric if m.label == "Machines reporting").value == "4"
