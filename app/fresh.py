"""Start again with an empty app: every case, complaint, website, picture, notice and result goes. Accounts, settings and public blacklists stay."""
import shutil

from . import config, store

KEEP = {"users", "settings", "intel_sources", "intel", "ref_sources"}
OWN = ("portal_case_%", "typed_case_%", "graph%", "learned", "ref_used")


def clear():
    store.init()
    with store.db() as c:
        c.execute("PRAGMA foreign_keys=OFF")
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'").fetchall():
            if t not in KEEP:
                c.execute('DELETE FROM "%s"' % t)
                c.execute("DELETE FROM sqlite_sequence WHERE name=?", (t,))
        for k in OWN:
            c.execute("DELETE FROM settings WHERE key LIKE ?", (k,))
        c.execute("DELETE FROM intel WHERE source_id IN (SELECT id FROM intel_sources WHERE url='')")
        c.execute("DELETE FROM intel_sources WHERE name='Practice blacklist'")
    for d in (config.CASES, config.STAGING, config.DATA / "tmp"):
        for p in d.iterdir() if d.exists() else ():
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    with store.db() as c:
        c.isolation_level = None
        c.execute("VACUUM")  # deleted records must not stay readable inside the database file
