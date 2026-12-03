USERS = {"demo": "demo"}


def login(name, password):
    """Return a greeting if the name and password match."""
    if USERS.get(name) == password:
        return "welcome " + name
    return "denied"
