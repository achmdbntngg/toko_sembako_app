from flask import Flask, render_template, request, redirect
import sqlite3
from datetime import datetime
from urllib.parse import quote
from werkzeug.security import check_password_hash
from functools import wraps
from flask import session, redirect
import os

app = Flask(__name__)
app.secret_key = "rahasia_toko"

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function


def role_required(role):
    def wrapper(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if session.get("role") != role:
                return "Akses ditolak 😬"
            return f(*args, **kwargs)
        return decorated_function
    return wrapper

def get_db_connection():
    db_path = os.path.abspath("database.db")
    print("Database dipakai:", db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

@app.route("/")
def home():
    conn = get_db_connection()

    products = conn.execute(
    "SELECT * FROM products WHERE is_active = 1"
    ).fetchall()
    variants = conn.execute("""
        SELECT pv.id, p.nama, pv.jenis, pv.harga_jual, pv.stok
        FROM product_variants pv
        JOIN products p ON pv.product_id = p.id
    """).fetchall()

    conn.close()
    return render_template("index.html", products=products, variants=variants)


@app.route("/add-product", methods=["POST"])
def add_product():
    nama = request.form["nama"]

    conn = get_db_connection()
    conn.execute("INSERT INTO products (nama) VALUES (?)", (nama,))
    conn.commit()
    conn.close()

    return redirect("/")

@app.route("/add-variant", methods=["POST"])
def add_variant():
    product_id = request.form["product_id"]
    jenis = request.form["jenis"]
    harga_beli = request.form["harga_beli"]
    harga_jual = request.form["harga_jual"]
    stok = request.form["stok"]

    conn = get_db_connection()
    conn.execute("""
        INSERT INTO product_variants
        (product_id, jenis, harga_beli, harga_jual, stok)
        VALUES (?, ?, ?, ?, ?)
    """, (product_id, jenis, harga_beli, harga_jual, stok))

    conn.commit()
    conn.close()

    return redirect("/")


@app.route("/sell", methods=["POST"])
def sell_product():
    variant_id = request.form["variant_id"]
    jumlah = int(request.form["jumlah"])

    conn = get_db_connection()
    c = conn.cursor()


    # Ambil stok & harga dari VARIAN
    c.execute(
        "SELECT stok, harga_jual FROM product_variants WHERE id = ?",
        (variant_id,)
    )
    variant = c.fetchone()

    if not variant:
        conn.close()
        return "Varian tidak ditemukan"

    stok, harga_jual = variant

    if jumlah > stok:
        conn.close()
        return "Stok tidak cukup"

    # Update stok varian
    c.execute(
        "UPDATE product_variants SET stok = stok - ? WHERE id = ?",
        (jumlah, variant_id)
    )

    # Simpan transaksi
    total = jumlah * harga_jual
    c.execute(
        "INSERT INTO sales (variant_id, jumlah, total) VALUES (?, ?, ?)",
        (variant_id, jumlah, total)
    )

    conn.commit()
    conn.close()

    return redirect("/")


@app.route("/sales")
@login_required
def sales_page():
    page = int(request.args.get("page", 1))
    limit = 10
    offset = (page - 1) * limit
    conn = get_db_connection()
    sales = conn.execute("""
        SELECT 
            s.id,
            p.nama AS produk,
            pv.jenis,
            s.jumlah,
            s.total,
            s.created_at
        FROM sales s
        JOIN product_variants pv ON s.variant_id = pv.id
        JOIN products p ON pv.product_id = p.id
        ORDER BY s.created_at DESC
        LIMIT ? OFFSET ?
    """,(limit, offset)).fetchall()

    total_omzet = conn.execute(
        "SELECT SUM(total) FROM sales"
    ).fetchone()[0] or 0

    conn.close()
    return render_template(
        "sales.html",
        sales=sales,
        total_omzet=total_omzet,
        page=page
        
    )

@app.route("/order")
def order_page():
    conn = get_db_connection()
    
    products = conn.execute("""
        SELECT * FROM products
        WHERE is_active = 1
    """).fetchall()
    
    variants = conn.execute("""
        SELECT pv.id, p.nama, pv.jenis, pv.harga_jual, pv.stok
        FROM product_variants pv
        JOIN products p ON pv.product_id = p.id
        WHERE p.is_active = 1
    """).fetchall()

    conn.close()
    return render_template("order.html", variants=variants,products=products)

@app.route("/order", methods=["POST"])
def process_order():
    nama = request.form["nama"]
    lokasi = request.form["lokasi"]
    variant_id = request.form["variant_id"]
    jumlah = int(request.form["jumlah"])

    if not nama or not lokasi or jumlah <= 0:
        return "Input tidak valid 😬"

    conn = get_db_connection()

    variant = conn.execute("""
        SELECT pv.*, p.nama
        FROM product_variants pv
        JOIN products p ON pv.product_id = p.id
        WHERE pv.id = ?
    """, (variant_id,)).fetchone()

    if variant is None:
        conn.close()
        return "Produk tidak ditemukan 😬"

    if variant["stok"] < jumlah:
        conn.close()
        return f"Stok {variant['nama']} tidak cukup 😬"

    total = jumlah * variant["harga_jual"]

    conn.execute("""
        UPDATE product_variants
        SET stok = stok - ?
        WHERE id = ?
    """, (jumlah, variant_id))

    conn.commit()
    conn.close()

    pesan = f"""
Halo, saya {nama}
Pesan: {variant['nama']} - {variant['jenis']}
Jumlah: {jumlah}
Total: Rp{total}
Lokasi: {lokasi}
"""

    wa_url = "https://wa.me/6285823654543?text=" + quote(pesan)
    return redirect(wa_url)


#laporan omzet
@app.route("/report")
@login_required
@role_required("owner")
def report():
    if "user_id" not in session or session["role"] != "owner":
        return "Akses ditolak ❌"
    start = request.args.get("start")
    end = request.args.get("end")

    conn = get_db_connection()

    query = """
        SELECT DATE(created_at) AS tanggal, SUM(total) AS omzet
        FROM sales
    """
    params = []

    if start and end:
        query += " WHERE DATE(created_at) BETWEEN ? AND ?"
        params.extend([start, end])

    query += " GROUP BY DATE(created_at) ORDER BY tanggal DESC"

    omzet_harian = conn.execute(query, params).fetchall()
    
    produk_laris = conn.execute("""
    SELECT 
        p.nama,
        pv.jenis,
        SUM(s.jumlah) AS total_terjual
    FROM sales s
    JOIN product_variants pv ON s.variant_id = pv.id
    JOIN products p ON pv.product_id = p.id
    GROUP BY s.variant_id
    ORDER BY total_terjual DESC
    LIMIT 5
""").fetchall()

    ringkasan = conn.execute("""
    SELECT
        COUNT(*) AS total_transaksi,
        SUM(jumlah) AS total_barang,
        SUM(total) AS total_omzet
    FROM sales
""").fetchone()


    conn.close()
    return render_template(
        "report.html",
        omzet_harian=omzet_harian,
        produk_laris=produk_laris,
        ringkasan=ringkasan
    )

#LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE username=?",
            (username,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            if user["role"] == "owner":
                return redirect("/owner")
            else:
                return redirect("/kasir")

        else:
            return "Login gagal 😬"

    return render_template("login.html")

#LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

#DASHBOARD
@app.route("/dashboard")
@login_required
def dashboard():
    if "user_id" not in session:
        return redirect("/login")

    return render_template("dashboard.html")

#OWNER
@app.route("/owner")
@login_required
@role_required("owner")
def owner_dashboard():
    conn = get_db_connection()

    total_omzet = conn.execute(
        "SELECT SUM(total) FROM sales"
    ).fetchone()[0] or 0

    total_transaksi = conn.execute(
        "SELECT COUNT(*) FROM sales"
    ).fetchone()[0]
    
    rows = conn.execute("""
    SELECT DATE(created_at) as tanggal,
           SUM(total) as total_harian
    FROM sales
    GROUP BY DATE(created_at)
    ORDER BY DATE(created_at) ASC
""").fetchall()

    sales_per_day = [
    {"tanggal": row["tanggal"], "total_harian": row["total_harian"]}
    for row in rows
    ]

    top_product = conn.execute("""
    SELECT p.nama AS product_name, pv.jenis AS variant_name,
            SUM(s.jumlah) AS total_qty
    FROM sales s
    JOIN product_variants pv ON s.variant_id = pv.id
    JOIN products p ON pv.product_id = p.id
    GROUP BY pv.jenis
    ORDER BY total_qty DESC
    LIMIT 1
""").fetchone()

    busiest_day = conn.execute("""
    SELECT DATE(created_at) as tanggal,
            COUNT(*) as jumlah_transaksi
    FROM sales
    GROUP BY DATE(created_at)
    ORDER BY jumlah_transaksi DESC
    LIMIT 1
""").fetchone()
    avg_daily = conn.execute("""
    SELECT AVG(total_harian) FROM (
        SELECT SUM(total) as total_harian
        FROM sales
        GROUP BY DATE(created_at)
    )
""").fetchone()[0] or 0

    conn.close()

    return render_template(
        "owner_dashboard.html",
        total_omzet=total_omzet,
        total_transaksi=total_transaksi,
        sales_per_day=sales_per_day,
        top_product=top_product,
        busiest_day=busiest_day,
        avg_daily=avg_daily
    )

#KASIR
@app.route("/kasir")
@login_required
@role_required("kasir")
def kasir_dashboard():
    return render_template("kasir_dashboard.html")


#Delete product
@app.route("/delete-product/<int:id>")
@login_required
@role_required("owner")
def delete_product(id):
    conn = get_db_connection()
    conn.execute(
        "UPDATE products SET is_active = 0 WHERE id = ?",
        (id,)
    )
    conn.commit()
    conn.close()
    return redirect("/")
if __name__ == "__main__":
    app.run(debug=True)


