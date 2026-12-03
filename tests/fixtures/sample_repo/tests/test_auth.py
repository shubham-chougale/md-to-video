from app.auth import login


def test_login_ok():
    assert login("demo", "demo") == "welcome demo"
