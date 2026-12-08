"""Application web « User Management » : second système sous test (SUT) du pipeline QA.

Pages : Login, Register, Dashboard, Profile. Persistance SQLite, mots de passe hachés
(werkzeug.security). Volontairement simple : l'objet du projet est le pipeline QA.

Données de test reproductibles : un utilisateur de référence est créé à l'initialisation de
la base (user@test.com / Test123!), et POST /__test__/reset remet la base dans cet état
(uniquement si l'application est créée en mode test).
"""
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone

from flask import Flask, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
MIN_PASSWORD = 8
MAX_NAME = 80
SEED_USER = {"name": "Utilisateur Test", "email": "user@test.com", "password": "Test123!"}


def min_password_length():
    # démonstration : QA_DEMO_BUG=short_password supprime le contrôle de longueur (bug volontaire)
    return 1 if os.environ.get("QA_DEMO_BUG") == "short_password" else MIN_PASSWORD


def _connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(path):
    with _connect(path) as conn:
        conn.executescript("""
            DROP TABLE IF EXISTS users;
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT
            );""")
        conn.execute("INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                     (SEED_USER["name"], SEED_USER["email"], generate_password_hash(SEED_USER["password"]),
                      datetime.now(timezone.utc).isoformat(timespec="seconds")))


def validate_registration(name, email, password):
    errors = {}
    if not name:
        errors["name"] = "Le nom est obligatoire."
    elif len(name) > MAX_NAME:
        errors["name"] = f"Le nom ne doit pas dépasser {MAX_NAME} caractères."
    if not email:
        errors["email"] = "L'email est obligatoire."
    elif not EMAIL.match(email):
        errors["email"] = "Le format de l'email est invalide."
    if not password:
        errors["password"] = "Le mot de passe est obligatoire."
    elif len(password) < min_password_length():
        errors["password"] = f"Le mot de passe doit contenir au moins {MIN_PASSWORD} caractères."
    return errors


def create_app(db_path=None, testing=False):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ.get("USERMGMT_SECRET_KEY") or secrets.token_hex(16),
        DATABASE=db_path or os.environ.get("USERMGMT_DB", "usermgmt.db"),
        TESTING=testing or os.environ.get("USERMGMT_TEST_MODE") == "1",
    )
    if not os.path.exists(app.config["DATABASE"]):
        init_db(app.config["DATABASE"])

    def db():
        if "db" not in g:
            g.db = _connect(app.config["DATABASE"])
        return g.db

    @app.teardown_appcontext
    def close(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def current_user():
        uid = session.get("user_id")
        return db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone() if uid else None

    def login_required(view):
        def wrapper(*args, **kwargs):
            if current_user() is None:
                flash("Veuillez vous connecter pour accéder à cette page.", "error")
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        wrapper.__name__ = view.__name__
        return wrapper

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def index():
        return redirect(url_for("dashboard" if current_user() else "login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        errors, email = {}, ""
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if not email:
                errors["email"] = "L'email est obligatoire."
            elif not EMAIL.match(email):
                errors["email"] = "Le format de l'email est invalide."
            if not password:
                errors["password"] = "Le mot de passe est obligatoire."
            if not errors:
                user = db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                if user and check_password_hash(user["password_hash"], password):
                    session.clear()
                    session["user_id"] = user["id"]
                    nxt = request.args.get("next", "")
                    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("dashboard"))
                errors["form"] = "Email ou mot de passe incorrect."
        return render_template("login.html", errors=errors, email=email), (400 if errors else 200)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        errors, form = {}, {"name": "", "email": ""}
        if request.method == "POST":
            form = {"name": request.form.get("name", "").strip(),
                    "email": request.form.get("email", "").strip().lower()}
            password = request.form.get("password", "")
            errors = validate_registration(form["name"], form["email"], password)
            if not errors:
                try:
                    db().execute("INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                                 (form["name"], form["email"], generate_password_hash(password),
                                  datetime.now(timezone.utc).isoformat(timespec="seconds")))
                    db().commit()
                except sqlite3.IntegrityError:
                    errors["email"] = "Cet email est déjà utilisé."
                else:
                    flash("Compte créé avec succès. Vous pouvez vous connecter.", "success")
                    return redirect(url_for("login"))
        return render_template("register.html", errors=errors, form=form), (400 if errors else 200)

    @app.get("/dashboard")
    @login_required
    def dashboard():
        return render_template("dashboard.html", user=current_user())

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        user, errors = current_user(), {}
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            if not name:
                errors["name"] = "Le nom est obligatoire."
            elif len(name) > MAX_NAME:
                errors["name"] = f"Le nom ne doit pas dépasser {MAX_NAME} caractères."
            else:
                db().execute("UPDATE users SET name = ?, updated_at = ? WHERE id = ?",
                             (name, datetime.now(timezone.utc).isoformat(timespec="seconds"), user["id"]))
                db().commit()
                flash("Profil mis à jour.", "success")
                return redirect(url_for("profile"))
        return render_template("profile.html", user=user, errors=errors), (400 if errors else 200)

    @app.post("/logout")
    def logout():
        session.clear()
        flash("Vous êtes déconnecté.", "success")
        return redirect(url_for("login"))

    @app.post("/__test__/reset")
    def reset():
        if not app.config["TESTING"]:
            return {"error": "indisponible hors mode test"}, 404
        init_db(app.config["DATABASE"])
        return {"status": "reset", "seed_user": SEED_USER["email"]}

    return app


__all__ = ["create_app", "SEED_USER"]
