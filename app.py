# app.py
import os
from typing import Optional, Tuple, List
import bcrypt
import psycopg
from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template, redirect, url_for, flash
from psycopg.rows import dict_row

try:
    from psycopg_pool import ConnectionPool
    HAS_POOL = True
except ImportError:
    HAS_POOL = False

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:admin@localhost:5432/web1")

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET", "super-secret-dev-key")
app.config["TEMPLATES_AUTO_RELOAD"] = True

# --- Configuração do Pool de Conexões ---
if HAS_POOL:
    pool = ConnectionPool(conninfo=DATABASE_URL, min_size=1, max_size=5)
    def _conn():
        return pool.connection()
else:
    def _conn():
        return psycopg.connect(DATABASE_URL, row_factory=dict_row)

# --- Funções Auxiliares de Banco de Dados ---
def db_query(sql: str, params: Optional[Tuple] = None) -> List[dict]:
    with _conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params or ())
            return cur.fetchall()

def db_execute(sql: str, params: Optional[Tuple] = None, returning: bool = False):
    with _conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params or ())
            rows = cur.fetchall() if returning else None
        conn.commit()
    return rows

def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

# --- Endpoints da API (JSON) ---
@app.get("/health")
def health():
    try:
        one = db_query("SELECT 1 AS ok;")[0]["ok"]
        return jsonify({"status": "ok", "db": one, "pool": HAS_POOL}), 200
    except Exception as e:
        return jsonify({"status": "error", "detail": str(e)}), 500

@app.get("/users")
def list_users():
    rows = db_query("SELECT id, nome, email FROM public.usuarios ORDER BY id ASC;")
    return jsonify({"data": rows}), 200

# Adicione outras rotas de API (GET/POST/PUT/DELETE por ID) se desejar.

# --- Rotas de Páginas (HTML) ---
@app.get("/")
def index():
    return redirect(url_for("users_page"))

@app.get("/users/page")
def users_page():
    q = request.args.get("q", "").strip()
    if q:
        like = f"%{q}%"
        rows = db_query("SELECT id, nome, email FROM public.usuarios WHERE nome ILIKE %s OR email ILIKE %s ORDER BY id ASC;", (like, like))
    else:
        rows = db_query("SELECT id, nome, email FROM public.usuarios ORDER BY id ASC;")
    return render_template("users_page.html", users=rows, q=q)

@app.get("/users/new")
def users_new_form():
    return render_template("users_new.html")

@app.post("/users/form")
def users_create_from_form():
    try:
        nome, email, senha = request.form.get("nome", "").strip(), request.form.get("email", "").strip().lower(), request.form.get("senha", "")
        if not all([nome, email, senha]):
            flash("Preencha todos os campos.", "error")
            return redirect(url_for("users_new_form"))

        senha_hash = hash_password(senha)
        db_execute("INSERT INTO public.usuarios (nome, email, senha) VALUES (%s, %s, %s);", (nome, email, senha_hash))
        flash(f"Usuário '{email}' criado com sucesso!", "success")
        return redirect(url_for("users_page"))
    except psycopg.errors.UniqueViolation:
        flash("Email já cadastrado.", "error")
    except Exception as e:
        flash(f"Erro inesperado: {e}", "error")
    return redirect(url_for("users_new_form"))

@app.get("/users/<int:user_id>/edit")
def users_edit_form(user_id: int):
    rows = db_query("SELECT id, nome, email FROM public.usuarios WHERE id = %s;", (user_id,))
    if not rows:
        flash("Usuário não encontrado.", "error")
        return redirect(url_for("users_page"))
    return render_template("users_edit.html", user=rows[0])

@app.post("/users/<int:user_id>/edit")
def users_update_from_form(user_id: int):
    try:
        nome, email, senha = request.form.get("nome", "").strip(), request.form.get("email", "").strip().lower(), request.form.get("senha")
        if not nome or not email:
            flash("Nome e email são obrigatórios.", "error")
            return redirect(url_for("users_edit_form", user_id=user_id))

        sets, params = ["nome = %s", "email = %s"], [nome, email]
        if senha:
            sets.append("senha = %s")
            params.append(hash_password(senha))
        params.append(user_id)

        sql = f"UPDATE public.usuarios SET {', '.join(sets)} WHERE id = %s RETURNING id;"
        rows = db_execute(sql, tuple(params), returning=True)
        if not rows:
            flash("Usuário não encontrado.", "error")
        else:
            flash("Usuário atualizado com sucesso.", "success")
        return redirect(url_for("users_page"))
    except psycopg.errors.UniqueViolation:
        flash("Email já cadastrado.", "error")
    except Exception as e:
        flash(f"Erro ao atualizar: {e}", "error")
    return redirect(url_for("users_edit_form", user_id=user_id))

@app.get("/users/<int:user_id>/confirm_delete")
def users_confirm_delete(user_id: int):
    rows = db_query("SELECT id, nome, email FROM public.usuarios WHERE id = %s;", (user_id,))
    if not rows:
        flash("Usuário não encontrado.", "error")
        return redirect(url_for("users_page"))
    return render_template("users_confirm_delete.html", user=rows[0])

@app.post("/users/<int:user_id>/delete")
def users_delete_from_form(user_id: int):
    try:
        rows = db_execute("DELETE FROM public.usuarios WHERE id = %s RETURNING id;", (user_id,), returning=True)
        if not rows:
            flash("Usuário não encontrado.", "error")
        else:
            flash("Usuário excluído com sucesso.", "success")
    except Exception as e:
        flash(f"Erro ao excluir: {e}", "error")
    return redirect(url_for("users_page"))

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)