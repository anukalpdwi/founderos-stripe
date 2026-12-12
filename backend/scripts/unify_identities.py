import sqlite3
import os
import sys

# Add backend to path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

DB_PATH = os.path.join(backend_dir, "app", "db", "founderos.db")

def unify():
    if not os.path.exists(DB_PATH):
        print(f"❌ Database not found at {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Find the truly active user (latest login)
    cursor.execute("SELECT id, email FROM users ORDER BY last_login DESC LIMIT 1")
    user_row = cursor.fetchone()
    if not user_row:
        print("❌ No users found in database.")
        return
    
    active_id = user_row['id']
    active_email = user_row['email']
    print(f"🔍 Starting Identity Unification for User: {active_id} ({active_email})")

    try:
        # Move everything TO the active_id
        # 1. Outreach Prospects
        cursor.execute("UPDATE outreach_prospects SET user_id = ?", (active_id,))
        print(f"✅ Consolidated all prospects to active ID: {active_id}")

        # 2. Gmail Tokens
        cursor.execute("UPDATE user_gmail_tokens SET user_id = ?", (active_id,))
        print(f"✅ Consolidated all Gmail tokens to active ID: {active_id}")

        # 3. Outreach Drafts
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='outreach_email_drafts'")
        if cursor.fetchone():
            cursor.execute("UPDATE outreach_email_drafts SET user_id = ?", (active_id,))
            print(f"✅ Consolidated all email drafts to active ID: {active_id}")
        
        # 4. Memory records (Mem0 usually uses metadata)
        # Skip for now as it's complex and the primary issue is the DB tables

        # 5. Fix User Profiles Table (Recreate & Unified ID)
        print("🛠 Repairing user_profiles table...")
        
        # Get all existing profiles
        cursor.execute("SELECT * FROM user_profiles")
        colnames = [d[0] for d in cursor.description]
        rows = [dict(zip(colnames, r)) for r in cursor.fetchall()]
        
        if rows:
            # We'll merge all rows into a single profile for the ACTIVE_USER_ID
            # Choosing the first row that has a name, or just the first row
            best_row = rows[0]
            for r in rows:
                if r.get('name') and not best_row.get('name'):
                    best_row = r
                if r.get('user_id') == active_id: # Direct match takes priority
                    best_row = r
                    break
            
            # Delete everything to start clean
            cursor.execute("DELETE FROM user_profiles")
            
            # Re-insert the best row with the active_id
            # We explicitly use the columns from the onboarding.py logic
            target_cols = ['user_id', 'name', 'bio', 'current_projects', 'expertise', 'content_pillars', 'style_data', 'updated_at']
            
            # Prepare values, ensuring no None for style_data
            vals = []
            for col in target_cols:
                if col == 'user_id':
                    vals.append(active_id)
                elif col == 'style_data':
                    vals.append(best_row.get('style_data') or '{}')
                elif col == 'updated_at':
                    vals.append(best_row.get('updated_at') or 'datetime("now")')
                else:
                    vals.append(best_row.get(col))
            
            placeholders = ", ".join(["?"] * len(target_cols))
            cursor.execute(f"INSERT INTO user_profiles ({', '.join(target_cols)}) VALUES ({placeholders})", vals)
            print(f"✅ Unified user profiles into ID: {active_id}")

        conn.commit()
        print("🎉 Identity unification and schema repair complete!")

    except Exception as e:
        conn.rollback()
        print(f"❌ Error during unification: {e}")
    finally:
        conn.close()

if __name__ == "__main__":
    unify()
