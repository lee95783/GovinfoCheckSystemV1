import os
import sqlite3

def main():
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    db_path = os.path.join(base_dir, 'app.db')
    con = sqlite3.connect(db_path)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA table_info('collect_rules')")
        cols = [r[1] for r in cur.fetchall()]
        if 'site_name' not in cols:
            cur.execute("ALTER TABLE collect_rules ADD COLUMN site_name VARCHAR(256)")
            con.commit()
            print('site_name added')
        else:
            print('site_name exists')
    finally:
        con.close()

if __name__ == '__main__':
    main()
