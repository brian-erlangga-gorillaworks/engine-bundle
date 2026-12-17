"""Site-specific counts and a durable order journal."""
import sqlite3


def open_ledger(path, seed):
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS stock(
            site TEXT, sku TEXT, qty INTEGER CHECK(qty>=0), PRIMARY KEY(site, sku));
        CREATE TABLE IF NOT EXISTS dispatch(
            ref TEXT PRIMARY KEY, site TEXT, sku TEXT, qty INTEGER, carrier TEXT, cents INTEGER);
    """)
    with db:
        db.executemany("INSERT OR IGNORE INTO stock VALUES (?,?,?)", seed)
    return db


def allocate(db, order, quote):
    with db:
        found = db.execute("SELECT site,sku,qty FROM dispatch WHERE ref=?", (order.ref,)).fetchone()
        key = order.site, order.sku
        if found is not None:
            return 'replay' if found == (*key, order.quantity) else 'conflict'
        row = db.execute("SELECT qty FROM stock WHERE site=? AND sku=?", key).fetchone()
        if not row or row[0] < order.quantity:
            return 'short'
        db.execute("UPDATE stock SET qty=qty-? WHERE site=? AND sku=?", (order.quantity, *key))
        db.execute("INSERT INTO dispatch VALUES (?,?,?,?,?,?)", (order.ref, *key, order.quantity, *quote))
        return 'shipped'
