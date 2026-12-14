from smartdesk import ticket_store


def test_save_and_read_back_case_insensitive(tmp_path):
    db = str(tmp_path / "tickets.sqlite3")
    ticket_store.save("Jane.Doe@Company.com", 12, "VPN issue", db_path=db)
    ticket_store.save("jane.doe@company.com", 15, "Laptop", db_path=db)

    assert ticket_store.numbers_for("JANE.DOE@company.com", db_path=db) == [12, 15]


def test_unknown_email_returns_empty_list(tmp_path):
    db = str(tmp_path / "tickets.sqlite3")
    assert ticket_store.numbers_for("nobody@company.com", db_path=db) == []


def test_saving_same_ticket_twice_does_not_duplicate(tmp_path):
    db = str(tmp_path / "tickets.sqlite3")
    ticket_store.save("a@company.com", 3, "x", db_path=db)
    ticket_store.save("a@company.com", 3, "x", db_path=db)
    assert ticket_store.numbers_for("a@company.com", db_path=db) == [3]
