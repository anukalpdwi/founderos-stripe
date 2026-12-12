import sqlite3

conn = sqlite3.connect('app/db/founderos.db')
conn.row_factory = sqlite3.Row
rows = conn.execute("""
    SELECT id, user_id, platform, account_name, access_token, refresh_token, page_id, is_active, expires_at
    FROM connected_accounts WHERE platform = 'linkedin'
""").fetchall()

for r in rows:
    d = dict(r)
    # Truncate access_token for display
    if d.get('access_token'):
        d['access_token'] = d['access_token'][:30] + '...'
    if d.get('refresh_token'):
        d['refresh_token'] = d['refresh_token'][:30] + '...' if d['refresh_token'] else None
    print(d)

if not rows:
    print("NO LINKEDIN ACCOUNTS FOUND IN DB")

conn.close()
