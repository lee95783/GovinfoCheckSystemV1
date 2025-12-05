import os
import sqlite3

def main():
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    db_path = os.path.join(base_dir, 'app.db')
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    try:
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        print('tables:', [r[0] for r in cur.fetchall()])
        cur.execute('SELECT COUNT(*) FROM collect_rules')
        print('collect_rules count:', cur.fetchone()[0])
        cur.execute('SELECT id, site_name, site, enabled FROM collect_rules ORDER BY id DESC LIMIT 10')
        print('samples:', cur.fetchall())
    finally:
        con.close()

if __name__ == '__main__':
    main()
