"""Room booking ledger. Apply a batch of commands to a persistent SQLite database."""
import json
import sqlite3
import sys


def process(path, commands):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS stays (id TEXT PRIMARY KEY, room TEXT, owner TEXT, "
               "start INT, end INT)")
    events = []
    for action, ref, actor, *details in commands:
        with db:
            if action == 'cancel':
                deleted = db.execute("DELETE FROM stays WHERE id=? AND owner=?", (ref, actor))
                events.append('cancelled' if deleted.rowcount else 'denied')
                continue
            room, start, end = details
            prior = db.execute("SELECT room,owner,start,end FROM stays WHERE id=?", (ref,)).fetchone()
            if prior:
                events.append('replayed' if prior == (room, actor, start, end) else 'conflict')
                continue
            clash = db.execute("SELECT 1 FROM stays WHERE room=? AND start < ? AND end > ?",
                               (room, end, start)).fetchone()
            if start >= end or clash:
                events.append('rejected')
                continue
            db.execute("INSERT INTO stays VALUES (?,?,?,?,?)", (ref, room, actor, start, end))
            events.append('booked')
    db.close()
    return events


if __name__ == '__main__':
    print(json.dumps(process(sys.argv[1], json.load(sys.stdin))))
