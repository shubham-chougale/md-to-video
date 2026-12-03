from flask import Flask

from app.auth import login

app = Flask(__name__)


def run():
    # TODO: read the port from settings
    app.run(port=5000)


@app.route("/login")
def login_route():
    return login("demo", "demo")


if __name__ == "__main__":
    run()
