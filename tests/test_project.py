import json
from types import SimpleNamespace
from unittest.mock import Mock

import duckdb
import pytest
from streamlit.testing.v1 import AppTest

from analytics import anomalies, execute, what_if
from assistant import ask
from benchmark import cases, observed
from generate import DB, ROOT, build


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("case-study") / "benchmark.duckdb"
    build(path)
    return path


@pytest.mark.parametrize("case", cases(), ids=lambda case: case["question"])
def test_known_answer(case, fixture_db):
    item = execute(case["metric"], case["start"], case["end"], fixture_db)
    assert observed(item.table, case) == pytest.approx(float(case["expected"]))


def test_integrity(fixture_db):
    with duckdb.connect(str(fixture_db), read_only=True) as conn:
        checks = [
            "SELECT COUNT(*) FROM payments WHERE due_paise <> list_paise - discount_paise",
            "SELECT COUNT(*) FROM payments WHERE collected_paise <> CASE WHEN status='paid' THEN due_paise ELSE 0 END",
            "SELECT COUNT(*) FROM payments p ANTI JOIN subscription_months s USING (subscription_id, month)",
            "SELECT COUNT(*) FROM listening_activity a ANTI JOIN plan_members m USING (user_id, month)",
            "SELECT COUNT(*) - COUNT(DISTINCT (subscription_id, month)) FROM payments",
        ]
        assert [conn.execute(sql).fetchone()[0] for sql in checks] == [0] * len(checks)


def test_march_story(fixture_db):
    table = execute("overview", "2025-02", "2025-03", fixture_db).table
    bridge = execute("bridge", "2025-02", "2025-03", fixture_db).table.set_index("component")
    assert table.collected_inr.iloc[1] < table.collected_inr.iloc[0]
    assert table.active_users.iloc[1] > table.active_users.iloc[0]
    assert bridge.change_inr.iloc[:3].sum() == bridge.change_inr.loc["Net cash change"]
    assert set(anomalies(table).metric) == {"collected_inr", "active_users", "failed_renewal_inr"}
    assert what_if(table.iloc[-1], 100) == (19635, 118389.5)
    assert what_if(table.iloc[-1], 0, "Reduce discounts on paid bills") == (0, 98754.5)


@pytest.mark.parametrize("metric,start,end", [
    ("advertising", "2025-03", "2025-03"),
    ("overview", "2025-07", "2025-07"),
    ("overview", "2025-04", "2025-03"),
    ("bridge", "2025-03", "2025-03"),
])
def test_invalid_request(metric, start, end, fixture_db):
    with pytest.raises(ValueError):
        execute(metric, start, end, fixture_db)


def test_unapproved_query(fixture_db):
    with pytest.raises(ValueError, match="approved"):
        execute("overview", "2025-03", "2025-03", fixture_db, candidate_sql="SELECT 1")


def test_assistant_tool_loop(monkeypatch, fixture_db):
    monkeypatch.setattr("assistant.execute", lambda **params: execute(**params, db=fixture_db))
    reply = Mock()
    reply.model_dump.return_value = {"role": "assistant", "content": None}
    reply.tool_calls = [SimpleNamespace(id="call1", function=SimpleNamespace(
        name="query_metric", arguments=json.dumps({"metric": "overview", "start": "2025-03", "end": "2025-03"})
    ))]
    client = Mock()
    client.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=reply)]),
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            tool_calls=None, content="March collected ₹98,754.50."
        ))]),
    ]
    answer = ask("Show March collections", client=client)
    assert answer.evidence[0].table.collected_inr.iloc[0] == 98754.5
    messages = client.chat.completions.create.call_args.kwargs["messages"]
    assert json.loads(messages[-1]["content"])[0]["collected_inr"] == 98754.5


def test_app():
    if not DB.exists():
        build()
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    app.button_group[0].set_value('Ask a question').run()
    app.button(key='demo-overview').click().run()
    assert not app.exception
    assert any("21.1%" in block.value for block in app.markdown)
