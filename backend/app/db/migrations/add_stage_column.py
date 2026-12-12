import sqlite3
import os
import sys

sys.path.append(os.path.join(os.getcwd(), "backend"))

from app.db.database import DB_PATH

def migrate():
    print("Migrating database at %s..." % DB_PATH)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    try:
        cursor.execute("PRAGMA table_info(user_profiles)")
        columns = [column[1] for column in cursor.fetchall()]
        
        if 'founder_stage' not in columns:
            print("Adding 'founder_stage' column to user_profiles...")
            cursor.execute("ALTER TABLE user_profiles ADD COLUMN founder_stage TEXT DEFAULT 'pre_revenue'")
            conn.commit()
            print("Migration successful!")
        else:
            print("'founder_stage' column already exists.")
            
    except Exception as e:
        print("Migration failed: %s" % e)
    finally:
        conn.close()

if __name__ == "__main__":
    migrate()
