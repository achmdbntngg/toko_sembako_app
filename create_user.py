import sqlite3
from werkzeug.security import generate_password_hash

conn = sqlite3.connect("database.db")
cursor = conn.cursor()

username = "owner"
password = generate_password_hash("admin123")
role = "owner"


cursor.execute(
    "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
    (username, password, role)
)

conn.commit()
conn.close()

print("User berhasil dibuat")
