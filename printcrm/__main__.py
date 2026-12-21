import argparse
import os

from . import create_app
from .auth import admin_password
from .db import initialize
from .files import cleanup_drafts, collect


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="PrintCRM")
    parser.add_argument("command", choices=["init", "reset-admin", "cleanup", "dev"])
    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        if args.command == "cleanup":
            cleanup_drafts()
            collect()
        elif args.command in ("init", "reset-admin"):
            initialize()
            password = admin_password(args.command == "reset-admin")
            if password:
                print("Логин: admin\nВременный пароль:", password)
                print("Замените его при первом входе.")
        else:
            app.run(host="127.0.0.1", port=8787)


if __name__ == "__main__":
    main()
