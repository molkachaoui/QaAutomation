"""Routes HTTP de l'API Bibliothèque (Flask + SQLite)."""
import os
import sqlite3

from flask import Flask, jsonify, request

from . import rules
from .db import close_db, get_db, init_db


def _error(status, message):
    return jsonify({"error": message}), status


def _book_dict(row, db):
    active = db.execute(
        "SELECT COUNT(*) FROM loans WHERE book_id = ? AND returned_at IS NULL",
        (row["id"],),
    ).fetchone()[0]
    return {
        "id": row["id"],
        "isbn": row["isbn"],
        "title": row["title"],
        "author": row["author"],
        "total_copies": row["total_copies"],
        "available_copies": row["total_copies"] - active,
    }


def _member_dict(row, db):
    active = db.execute(
        "SELECT COUNT(*) FROM loans WHERE member_id = ? AND returned_at IS NULL",
        (row["id"],),
    ).fetchone()[0]
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "fees_due": round(row["fees_due"], 2),
        "active_loans": active,
    }


def _loan_dict(row):
    return {
        "id": row["id"],
        "book_id": row["book_id"],
        "member_id": row["member_id"],
        "borrowed_at": row["borrowed_at"],
        "due_at": row["due_at"],
        "returned_at": row["returned_at"],
        "late_fee": round(row["late_fee"], 2),
    }


def _json_body():
    payload = request.get_json(silent=True)
    if payload is None:
        return {}
    return payload


def create_app(database=None):
    app = Flask(__name__)
    app.config["DATABASE"] = database or os.environ.get("DATABASE", "library.db")
    app.json.ensure_ascii = False
    init_db(app.config["DATABASE"])
    app.teardown_appcontext(close_db)

    @app.errorhandler(rules.ValidationError)
    def _validation(exc):
        return _error(400, str(exc))

    @app.errorhandler(404)
    def _not_found(_exc):
        return _error(404, "Ressource introuvable")

    @app.errorhandler(405)
    def _not_allowed(_exc):
        return _error(405, "Méthode non autorisée")

    # ---------------------------------------------------------------- santé
    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    # ---------------------------------------------------------------- livres
    @app.post("/books")
    def create_book():
        data = rules.validate_book(_json_body())
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO books (isbn, title, author, total_copies) VALUES (?, ?, ?, ?)",
                (data["isbn"], data["title"], data["author"], data["total_copies"]),
            )
            db.commit()
        except sqlite3.IntegrityError:
            return _error(409, "Un livre avec cet ISBN existe déjà")
        row = db.execute("SELECT * FROM books WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(_book_dict(row, db)), 201

    @app.get("/books")
    def list_books():
        db = get_db()
        q = request.args.get("q", "").strip()
        sql, params = "SELECT * FROM books", ()
        if q:
            sql += " WHERE title LIKE ? OR author LIKE ?"
            params = (f"%{q}%", f"%{q}%")
        sql += " ORDER BY id"
        books = [_book_dict(r, db) for r in db.execute(sql, params).fetchall()]
        if request.args.get("available") == "true":
            books = [b for b in books if b["available_copies"] > 0]
        return jsonify(books)

    def _get_book_or_404(db, book_id):
        row = db.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        return row

    @app.get("/books/<int:book_id>")
    def get_book(book_id):
        db = get_db()
        row = _get_book_or_404(db, book_id)
        if row is None:
            return _error(404, "Livre introuvable")
        return jsonify(_book_dict(row, db))

    @app.put("/books/<int:book_id>")
    def update_book(book_id):
        db = get_db()
        row = _get_book_or_404(db, book_id)
        if row is None:
            return _error(404, "Livre introuvable")
        data = rules.validate_book(_json_body(), partial=True)
        if "total_copies" in data:
            current = _book_dict(row, db)
            active = current["total_copies"] - current["available_copies"]
            if data["total_copies"] < active:
                return _error(409, "Nombre d'exemplaires inférieur aux emprunts en cours")
        sets = ", ".join(f"{k} = ?" for k in data)
        try:
            db.execute(f"UPDATE books SET {sets} WHERE id = ?", (*data.values(), book_id))
            db.commit()
        except sqlite3.IntegrityError:
            return _error(409, "Un livre avec cet ISBN existe déjà")
        row = _get_book_or_404(db, book_id)
        return jsonify(_book_dict(row, db))

    @app.delete("/books/<int:book_id>")
    def delete_book(book_id):
        db = get_db()
        row = _get_book_or_404(db, book_id)
        if row is None:
            return _error(404, "Livre introuvable")
        if _book_dict(row, db)["available_copies"] < row["total_copies"]:
            return _error(409, "Impossible de supprimer un livre en cours d'emprunt")
        db.execute("DELETE FROM loans WHERE book_id = ?", (book_id,))
        db.execute("DELETE FROM books WHERE id = ?", (book_id,))
        db.commit()
        return "", 204

    # ---------------------------------------------------------------- membres
    @app.post("/members")
    def create_member():
        data = rules.validate_member(_json_body())
        db = get_db()
        try:
            cur = db.execute(
                "INSERT INTO members (name, email) VALUES (?, ?)",
                (data["name"], data["email"]),
            )
            db.commit()
        except sqlite3.IntegrityError:
            return _error(409, "Un membre avec cet email existe déjà")
        row = db.execute("SELECT * FROM members WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(_member_dict(row, db)), 201

    def _get_member(db, member_id):
        return db.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()

    @app.get("/members/<int:member_id>")
    def get_member(member_id):
        db = get_db()
        row = _get_member(db, member_id)
        if row is None:
            return _error(404, "Membre introuvable")
        return jsonify(_member_dict(row, db))

    @app.get("/members/<int:member_id>/loans")
    def member_loans(member_id):
        db = get_db()
        if _get_member(db, member_id) is None:
            return _error(404, "Membre introuvable")
        sql = "SELECT * FROM loans WHERE member_id = ?"
        if request.args.get("active") == "true":
            sql += " AND returned_at IS NULL"
        rows = db.execute(sql + " ORDER BY id", (member_id,)).fetchall()
        return jsonify([_loan_dict(r) for r in rows])

    @app.post("/members/<int:member_id>/payments")
    def pay_fees(member_id):
        db = get_db()
        row = _get_member(db, member_id)
        if row is None:
            return _error(404, "Membre introuvable")
        amount = _json_body().get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
            return _error(400, "'amount' doit être un nombre strictement positif")
        if amount > round(row["fees_due"], 2):
            return _error(400, "Le montant dépasse les pénalités dues")
        db.execute(
            "UPDATE members SET fees_due = MAX(0, fees_due - ?) WHERE id = ?",
            (amount, member_id),
        )
        db.commit()
        return jsonify(_member_dict(_get_member(db, member_id), db))

    # ---------------------------------------------------------------- emprunts
    @app.post("/loans")
    def create_loan():
        payload = _json_body()
        book_id, member_id = payload.get("book_id"), payload.get("member_id")
        for field, value in (("book_id", book_id), ("member_id", member_id)):
            if isinstance(value, bool) or not isinstance(value, int):
                return _error(400, f"'{field}' doit être un entier")
        borrowed_at = rules.parse_date(payload.get("borrowed_at"), "borrowed_at")
        db = get_db()
        book = _get_book_or_404(db, book_id)
        if book is None:
            return _error(404, "Livre introuvable")
        member = _get_member(db, member_id)
        if member is None:
            return _error(404, "Membre introuvable")
        allowed, reason = rules.can_borrow(
            _member_dict(member, db)["active_loans"], member["fees_due"]
        )
        if not allowed:
            return _error(409, reason)
        if _book_dict(book, db)["available_copies"] <= 0:
            return _error(409, "Aucun exemplaire disponible")
        cur = db.execute(
            "INSERT INTO loans (book_id, member_id, borrowed_at, due_at) VALUES (?, ?, ?, ?)",
            (book_id, member_id, borrowed_at.isoformat(), rules.due_date(borrowed_at).isoformat()),
        )
        db.commit()
        row = db.execute("SELECT * FROM loans WHERE id = ?", (cur.lastrowid,)).fetchone()
        return jsonify(_loan_dict(row)), 201

    @app.get("/loans/<int:loan_id>")
    def get_loan(loan_id):
        row = get_db().execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        if row is None:
            return _error(404, "Emprunt introuvable")
        return jsonify(_loan_dict(row))

    @app.post("/loans/<int:loan_id>/return")
    def return_loan(loan_id):
        db = get_db()
        row = db.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        if row is None:
            return _error(404, "Emprunt introuvable")
        if row["returned_at"] is not None:
            return _error(409, "Emprunt déjà retourné")
        returned_at = rules.parse_date(_json_body().get("returned_at"), "returned_at")
        borrowed_at = rules.parse_date(row["borrowed_at"], "borrowed_at")
        if returned_at < borrowed_at:
            return _error(400, "'returned_at' ne peut pas précéder la date d'emprunt")
        fee = rules.late_fee(rules.parse_date(row["due_at"], "due_at"), returned_at)
        db.execute(
            "UPDATE loans SET returned_at = ?, late_fee = ? WHERE id = ?",
            (returned_at.isoformat(), fee, loan_id),
        )
        db.execute(
            "UPDATE members SET fees_due = fees_due + ? WHERE id = ?", (fee, row["member_id"])
        )
        db.commit()
        row = db.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
        return jsonify(_loan_dict(row))

    return app
