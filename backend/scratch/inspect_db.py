import sqlite3
import os

DB_PATH = r"a:\FounderOS-AI\backend\app\db\founderos.db"

def inspect():
    if not os.path.exists(DB_PATH):
        print(f"Database not found at {DB_PATH}")
        return
    
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    print("--- USERS ---")
    users = cursor.execute("SELECT id, email, name, onboarding_completed FROM users").fetchall()
    for u in users:
        print(dict(u))
        
    print("\n--- USER PROFILES ---")
    profiles = cursor.execute("SELECT * FROM user_profiles").fetchall()
    for p in profiles:
        print(dict(p))
        
    conn.close()

if __name__ == "__main__":
    inspect()
