import os, random
from decimal import Decimal
import click
from werkzeug.security import generate_password_hash
from .extensions import db
from .models import User, Account, Transaction


def register_cli(app):
    @app.cli.command("seed")
    def seed():
        """Seed demo data. Passwords come from env; no fixed defaults in production."""
        prod = os.environ.get("APP_ENV") == "production"
        creds = [("Admin User", "admin@securebank.local", "SEED_ADMIN_PASSWORD", "Admin@12345", "admin", "50000.00"),
                 ("Demo User", "user@securebank.local", "SEED_USER_PASSWORD", "User@12345", "user", "2500.00"),
                 ("Demo User Two", "user2@securebank.local", "SEED_USER2_PASSWORD", "User@12345", "user", "1800.00")]
        accounts = []
        for name, email, var, dev_default, role, bal in creds:
            if User.query.filter_by(email=email).first():
                continue
            pw = os.environ.get(var) or (None if prod else dev_default)
            if pw is None:
                raise click.ClickException(f"{var} must be set in production")
            u = User(full_name=name, email=email, role=role, password_hash=generate_password_hash(pw))
            db.session.add(u); db.session.flush()
            a = Account(user_id=u.id, account_number=Account.new_number(), balance=Decimal(bal))
            db.session.add(a); db.session.flush()
            accounts.append(a)
        rnd = random.Random(7)
        users = [a for a in accounts if a.user.role == "user"]
        for i in range(12 if len(users) == 2 else 0):
            amt = Decimal(rnd.randint(5, 200))
            db.session.add(Transaction(ref=f"seed{i:028d}", type="deposit", amount=amt, receiver_account_id=users[i % 2].id,
                                       description="Sample deposit", created_by=users[i % 2].user_id))
        db.session.commit()
        click.echo("Seeded demo data")
