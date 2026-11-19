from datetime import date
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from hearth.app import create_app
from hearth.calendar import CalendarFeed
from hearth.cli import Hearth, Oops, parser, run
from hearth.config import Settings
from hearth.db import Store
from hearth.money import cents, gone, pace, parse_bank, payee, recurring

TZ = ZoneInfo("Europe/Lisbon")
TODAY = date(2026, 11, 19)

# Millennium BCP style: preamble, semicolons, dd-mm-yyyy, comma decimals, signed amounts, latin-1.
BCP = """Millennium bcp
Conta: 0000 0000 0000;;;;
Movimentos de 01-10-2026 a 19-11-2026;;;;

Data lançamento;Data valor;Descrição;Montante;Saldo
03-10-2026;03-10-2026;COMPRA 4521 CONTINENTE PORTO;-82,34;1.917,66
05-10-2026;05-10-2026;DD NETFLIX.COM 000123;-13,99;1.903,67
25-10-2026;25-10-2026;TRF SALARIO ACME LDA;2.400,00;4.303,67
01-11-2026;01-11-2026;DD RENDA CASA 1102;-950,00;3.353,67
05-11-2026;05-11-2026;DD NETFLIX.COM 000124;-13,99;3.339,68
12-11-2026;12-11-2026;COMPRA 4521 CONTINENTE PORTO;-64,10;3.275,58
12-11-2026;12-11-2026;COMPRA 4521 CONTINENTE PORTO;-64,10;3.211,48
15-11-2026;15-11-2026;COMPRA 4521 WOW PORTO;-74,50;3.136,98
;;Saldo final;;3.136,98
""".encode("cp1252")

# Débito / Crédito columns instead of one signed amount.
SPLIT = """Data Mov.;Descricao;Debito;Credito
02/11/2026;PINGO DOCE 77 MATOSINHOS;23,40;
04/11/2026;REEMBOLSO ALGOMONSTER;;29,00
"""


def test_amounts_and_payees():
    assert cents("1.234,56") == 123456
    assert cents("-12,50 €") == -1250
    assert cents("2400") == 240000
    assert cents("12.5") == 1250
    assert cents("1,234.56") == 123456
    with pytest.raises(ValueError):
        cents("lots")
    assert payee("COMPRA 4521 CONTINENTE PORTO") == "CONTINENTE PORTO"
    assert payee("DD NETFLIX.COM 000124") == "NETFLIX.COM"


def test_reads_bank_exports():
    rows = parse_bank(BCP)
    assert len(rows) == 8  # the closing balance line isn't a movement
    assert rows[0] == {"day": "2026-10-03", "amount_cents": -8234, "text": "COMPRA 4521 CONTINENTE PORTO",
                       "fp": "2026-10-03|-8234|COMPRA 4521 CONTINENTE PORTO|1"}
    twins = [r["fp"] for r in rows if r["day"] == "2026-11-12"]
    assert twins[0] != twins[1]  # two identical shops on one day both count
    split = parse_bank(SPLIT)
    assert [(r["day"], r["amount_cents"]) for r in split] == [("2026-11-02", -2340), ("2026-11-04", 2900)]
    with pytest.raises(ValueError, match="header"):
        parse_bank("hello;world\n1;2\n")


def test_pace():
    assert gone("2026-11", TODAY) == pytest.approx(19 / 30)
    assert gone("2026-10", TODAY) == 1.0
    assert pace(10000, None, 0.5)["state"] == "none"
    assert pace(40000, 45000, 19 / 30)["state"] == "ahead"
    assert pace(20000, 45000, 19 / 30) == {"state": "ok", "label": "€250.00 left"}
    assert pace(50000, 45000, 0.5) == {"state": "over", "label": "€50.00 over"}


def test_spots_bills():
    rows = parse_bank(BCP)
    found = recurring([{**r, "cat": None} for r in rows], [], TODAY)
    assert [(f["payee"], f["every"], f["next"]) for f in found if f["payee"] == "NETFLIX.COM"] == \
        [("NETFLIX.COM", 31, "2026-12-06")]
    assert "WOW PORTO" not in {f["payee"] for f in found}  # once is not a habit


@pytest.fixture
def app(tmp_path):
    settings = Settings(host="127.0.0.1", port=0, tz=TZ, db_path=tmp_path / "t.db")
    return create_app(settings, Store(settings.db_path), CalendarFeed([], TZ))


@pytest.fixture
def h(app):
    return Hearth(TestClient(app, client=("127.0.0.1", 50000)), TODAY)


def cli(h, *argv):
    return run(h, parser().parse_args(argv))


def test_money_is_only_for_this_mac(app):
    away = TestClient(app, client=("192.168.1.20", 50000))
    for method, path in (("GET", "/api/money"), ("GET", "/api/money/unsorted"), ("POST", "/api/money/import"),
                         ("POST", "/api/money/tx"), ("POST", "/api/money/cats"), ("POST", "/api/money/rules")):
        assert away.request(method, path).status_code == 404, path


def test_import_sort_and_budget(h, tmp_path):
    f = tmp_path / "movimentos.csv"
    f.write_bytes(BCP)
    assert cli(h, "import", str(f)) == "Read 8 lines (2026-10-03 to 2026-11-15): added 8, skipped 0 already in, 8 to sort"
    assert cli(h, "import", str(f)).startswith("Read 8 lines (2026-10-03 to 2026-11-15): added 0, skipped 8")

    listing = cli(h, "sort")
    assert "CONTINENTE PORTO" in listing and "3×" in listing
    assert cli(h, "sort", "continente", "--as", "groceries") == "CONTINENTE → Groceries: sorted 3, and future imports will be too"
    cli(h, "sort", "NETFLIX", "--as", "subscriptions")
    cli(h, "sort", "SALARIO", "--as", "salary")
    cli(h, "sort", "RENDA", "--as", "rent")

    assert cli(h, "budget", "groceries", "150") == "Groceries: €150.00 a month"
    assert cli(h, "budget", "Gabby", "200", "--new") == "Gabby: €200.00 a month"
    assert cli(h, "spent", "12,50", "eating", "--note", "Pastéis", "--day", "2026-11-16") == \
        "Spent €12.50 · Eating out (2026-11-16)"

    m = h.money("2026-11")
    assert m["out"] == 95000 + 1399 + 6410 * 2 + 7450 + 1250
    assert m["in"] == 0
    groceries = next(c for c in m["cats"] if c["name"] == "Groceries")
    assert groceries["total"] == 12820 and groceries["pace"]["state"] == "ahead"  # 85% spent, 63% of the month gone
    assert [t["text"] for t in m["unsorted"]] == ["COMPRA 4521 WOW PORTO"]

    # Sorting one line and asking Hearth to remember it.
    wow = m["unsorted"][0]
    out = next(c for c in m["cats"] if c["name"] == "Eating out")
    h.call("PATCH", f"/api/money/tx/{wow['id']}", {"cat": out["id"], "learn": True})
    assert any(r["match"] == "WOW PORTO" for r in h.money()["rules"])

    text = cli(h, "money", "--month", "2026-11")
    assert text.startswith("November 2026: in €0.00, out €1,179.19, net -€1,179.19")
    assert "~Groceries" in text and "€21.80 left, spending fast" in text
    assert "NETFLIX.COM" in cli(h, "bills")

    october = h.money("2026-10")
    assert october["in"] == 240000 and october["net"] == 240000 - 8234 - 1399

    r = h.review()
    assert r["money"]["ahead"][0]["name"] == "Groceries" and r["money"]["unsorted"] == 0
    assert "Fast: Groceries" in cli(h, "review")

    with pytest.raises(Oops, match="couldn't read"):
        bad = tmp_path / "bad.csv"
        bad.write_text("nothing;here\n")
        cli(h, "import", str(bad))


def test_deleting_a_category_unsorts_its_lines(h):
    gym = h.call("POST", "/api/money/cats", {"name": "Gym"})
    t = h.call("POST", "/api/money/tx", {"amount_cents": -3000, "text": "SOLINCA", "cat": gym["id"], "day": "2026-11-02"})
    h.call("POST", "/api/money/rules", {"match": "solinca", "cat": gym["id"]})
    h.call("DELETE", f"/api/money/cats/{gym['id']}")
    m = h.money("2026-11")
    assert [u["id"] for u in m["unsorted"]] == [t["id"]] and m["rules"] == []
