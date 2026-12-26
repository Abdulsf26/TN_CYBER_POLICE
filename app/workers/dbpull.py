"""Read-only pulls from SQLite, MySQL/MariaDB, PostgreSQL, MongoDB, SQL Server and Oracle. Connection details arrive on stdin.

There is no free-text SQL: the table must be one the server listed, and it is quoted as an identifier. "test" lists the tables
with their row counts; "sample" and a table name read rows. Every failure comes back as one sentence plus a one-line solution.
"""
import json
import pathlib
import re
import socket
import ssl
import struct
import sys
import time

from .readers import MAX_ROWS, cell, objects_table

PORTS = {"mysql": 3306, "postgresql": 5432, "mongodb": 27017, "mssql": 1433, "oracle": 1521}
NAMES = {"sqlite": "SQLite", "mysql": "MySQL or MariaDB", "postgresql": "PostgreSQL", "mongodb": "MongoDB", "mssql": "SQL Server", "oracle": "Oracle"}
EXACT = 2_000_000  # larger tables are given as the server's own estimate, so a test never loads the server
COUNT_TIME = 20


class Trouble(Exception):
    def __init__(self, error, fix):
        super().__init__(error)
        self.fix = fix


def sql_fetch(cur, name, limit):
    cols = [d[0] if isinstance(d[0], str) else d[0].decode() for d in cur.description]
    text = lambda v: cell(v.read() if hasattr(v, "read") else v)
    rows = [[text(v) if not isinstance(v, (bytes, bytearray, memoryview)) else bytes(v).hex() for v in r] for r in cur.fetchmany(limit + 1)]
    return {"name": name, "kind": "table", "columns": cols, "rows": rows[:limit],
            "row_numbers": list(range(1, min(len(rows), limit) + 1)), "ragged": [], "truncated": len(rows) > limit}


def tls_context(c):
    """off: plain. on: encrypted, certificate not checked. verify: encrypted and the server proves who it is."""
    mode = c.get("tls") or "off"
    if mode == "off":
        return None
    x = ssl.create_default_context()
    if mode == "on":
        x.check_hostname, x.verify_mode = False, ssl.CERT_NONE
        return x
    if c.get("ca"):
        if not pathlib.Path(c["ca"]).is_file():
            raise Trouble("The certificate file was not found: %s" % c["ca"], "Give the full path of the CA certificate file downloaded from your database provider.")
        x.load_verify_locations(c["ca"])
    else:
        try:
            import certifi
            x.load_verify_locations(certifi.where())
        except ImportError:
            pass
    return x


# ---- one class per kind of server: tables() -> [(name, estimate or None)], count(name), rows(name, limit) ----

class Sql:
    left, right, version = '"', '"', ""

    def q(self, name):
        return self.left + name.replace(self.right, self.right * 2) + self.right

    def full(self, name):
        return ".".join(self.q(x) for x in self.pairs[name])

    def ask(self, sql, *a):
        cur = self.con.cursor()
        cur.execute(sql, *a)
        return cur

    def count(self, name):
        return self.ask("SELECT COUNT(*) FROM " + self.full(name)).fetchone()[0]

    def rows(self, name, limit):
        return sql_fetch(self.ask("SELECT * FROM %s LIMIT %d" % (self.full(name), limit + 1)), name, limit)


class Sqlite(Sql):
    def __init__(self, c):
        import sqlite3
        p = pathlib.Path(str(c.get("path") or "").strip().strip('"'))
        if not str(c.get("path") or "").strip():
            raise Trouble("No file path was given.", "Enter the full path of the SQLite file, for example C:\\records\\cases.db or /home/me/cases.db.")
        if not p.is_file():
            raise Trouble("There is no file at %s." % p, "Check the path. The file must be on the computer where this app runs.")
        with open(p, "rb") as f:
            head = f.read(16)
        if head != b"SQLite format 3\x00":
            raise Trouble("That file is not a SQLite database.", "Choose the .db or .sqlite file itself. For Excel or CSV files use Import in the case.")
        self.con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        self.con.text_factory = lambda b: b.decode("utf-8", "replace")
        self.con.execute("PRAGMA trusted_schema=OFF")
        self.version = "SQLite " + sqlite3.sqlite_version

    def tables(self):
        t = [r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY 1")]
        self.pairs = {x: (x,) for x in t}
        return [(x, None) for x in t]


class Mysql(Sql):
    left = right = "`"

    def __init__(self, c):
        import pymysql
        self.con = pymysql.connect(host=c["host"], port=c["port"], user=c["user"], password=c["password"], database=c["database"], ssl=tls_context(c), ssl_disabled=(c.get("tls") or "off") == "off" or None,
                                   connect_timeout=10, read_timeout=120, local_infile=False, charset="utf8mb4")
        self.ask("SET SESSION TRANSACTION READ ONLY")
        v = self.ask("SELECT VERSION()").fetchone()[0]
        self.version, self.db = ("MariaDB " if "maria" in v.lower() else "MySQL ") + v, c["database"]

    def tables(self):
        t = self.ask("SELECT TABLE_NAME, TABLE_ROWS FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() ORDER BY 1").fetchall()
        self.pairs = {r[0]: (r[0],) for r in t}
        return [(r[0], r[1]) for r in t]


class Postgres(Sql):
    def __init__(self, c):
        import pg8000.dbapi
        self.con = pg8000.dbapi.connect(user=c["user"], password=c["password"], host=c["host"], port=c["port"], database=c["database"], timeout=30, ssl_context=tls_context(c) or False, application_name="cyber-patrolling")
        self.con.autocommit = True
        self.ask("SET default_transaction_read_only = on")
        self.version = "PostgreSQL " + self.ask("SHOW server_version").fetchone()[0]

    def tables(self):
        t = self.ask("SELECT t.table_schema, t.table_name, c.reltuples::bigint FROM information_schema.tables t LEFT JOIN pg_namespace n ON n.nspname=t.table_schema LEFT JOIN pg_class c ON c.relnamespace=n.oid AND c.relname=t.table_name "
                     "WHERE t.table_schema NOT IN ('pg_catalog','information_schema') ORDER BY t.table_schema<>'public', 1, 2").fetchall()
        self.pairs = {r[0] + "." + r[1]: (r[0], r[1]) for r in t}
        return [(r[0] + "." + r[1], r[2] if r[2] and r[2] > 0 else None) for r in t]


class Mssql(Sql):
    left, right = "[", "]"

    def __init__(self, c):
        import pytds
        extra = {}
        if (c.get("tls") or "off") != "off":
            import certifi
            extra = {"cafile": c.get("ca") or certifi.where(), "validate_host": c["tls"] == "verify"}
            if c["tls"] == "on":  # pytds always checks the chain when it encrypts, so tell OpenSSL to accept any certificate
                import OpenSSL.SSL as o
                old = o.Context.set_verify
                o.Context.set_verify = lambda s, *_: old(s, o.VERIFY_NONE, lambda *a: True)
        self.con = pytds.connect(dsn=c["host"], port=c["port"], user=c["user"], password=c["password"], database=c["database"], login_timeout=15, timeout=120, autocommit=True, readonly=True, appname="cyber-patrolling", **extra)
        self.version = str(self.ask("SELECT @@VERSION").fetchone()[0]).split("\n")[0][:80]

    def tables(self):
        t = self.ask("SELECT s.name, o.name, (SELECT SUM(p.rows) FROM sys.partitions p WHERE p.object_id=o.object_id AND p.index_id IN (0,1)) FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id WHERE o.type IN ('U','V') AND o.is_ms_shipped=0 ORDER BY 1,2").fetchall()
        self.pairs = {r[0] + "." + r[1]: (r[0], r[1]) for r in t}
        return [(r[0] + "." + r[1], r[2]) for r in t]

    def rows(self, name, limit):
        return sql_fetch(self.ask("SELECT TOP %d * FROM %s" % (limit + 1, self.full(name))), name, limit)


class Oracle(Sql):
    def __init__(self, c):
        import oracledb
        tls = (c.get("tls") or "off") != "off"
        extra = {"protocol": "tcps", "ssl_context": tls_context(c), "ssl_server_dn_match": c["tls"] == "verify"} if tls else {}
        self.con = oracledb.connect(user=c["user"], password=c["password"], host=c["host"], port=c["port"], service_name=c["database"], tcp_connect_timeout=10, retry_count=0, **extra)
        self.con.call_timeout = 120_000
        self.ask("SET TRANSACTION READ ONLY")
        self.version = "Oracle " + self.con.version

    def tables(self):
        t = self.ask("SELECT owner, table_name, num_rows FROM all_tables WHERE owner=SYS_CONTEXT('USERENV','CURRENT_SCHEMA') OR owner NOT IN (SELECT username FROM all_users WHERE oracle_maintained='Y') ORDER BY 1,2").fetchall()
        self.pairs = {r[0] + "." + r[1]: (r[0], r[1]) for r in t}
        return [(r[0] + "." + r[1], r[2]) for r in t]

    def rows(self, name, limit):
        return sql_fetch(self.ask("SELECT * FROM %s FETCH FIRST %d ROWS ONLY" % (self.full(name), limit + 1)), name, limit)


class Mongo:
    def __init__(self, c):
        import pymongo
        tls = {}
        if (c.get("tls") or "off") != "off":
            tls = {"tls": True, "tlsAllowInvalidCertificates": c["tls"] == "on"}
            if c["tls"] == "verify":
                import certifi
                tls["tlsCAFile"] = c.get("ca") or certifi.where()
        srv = c.get("srv") or c["host"].endswith(".mongodb.net") and not re.search(r"-shard-\d+", c["host"])
        host = "mongodb+srv://" + c["host"] if srv else c["host"]
        self.con = pymongo.MongoClient(host=host, port=None if srv else c["port"], username=c["user"] or None, password=c["password"] or None, authSource=c.get("auth_source") or "admin", serverSelectionTimeoutMS=10000, connectTimeoutMS=8000, appname="cyber-patrolling", **tls)
        self.con.admin.command("ping")
        self.db = self.con[c["database"]]
        self.version = "MongoDB " + self.con.server_info()["version"]

    def tables(self):
        t = sorted(x for x in self.db.list_collection_names() if not x.startswith("system."))
        self.pairs = {x: (x,) for x in t}
        return [(x, self.db[x].estimated_document_count()) for x in t]

    def count(self, name):
        return self.db[name].count_documents({})

    def rows(self, name, limit):
        docs = list(self.db[name].find({}, limit=limit + 1))
        t = objects_table(name, [{k: str(v) if k == "_id" else v for k, v in json.loads(json.dumps(d, default=str)).items()} for d in docs[:limit]])
        t["truncated"] = len(docs) > limit
        return t


KINDS = {"sqlite": Sqlite, "mysql": Mysql, "postgresql": Postgres, "mongodb": Mongo, "mssql": Mssql, "oracle": Oracle}


def run(c):
    kind, want = c.get("kind"), c.get("table")
    if kind not in KINDS:
        raise Trouble("Unknown database type.", "Choose the type of your database from the list.")
    if kind != "sqlite":
        c["host"] = re.sub(r"^\w[\w+.-]*://", "", str(c.get("host") or "").strip()).split("/")[0]
        if not c["host"]:
            raise Trouble("No host was given.", "Enter the server name or address. For a database on this computer enter 127.0.0.1.")
        m = re.fullmatch(r"([^:]+):(\d+)", c["host"])
        if m:
            c["host"], c["port"] = m[1], c.get("port") or m[2]
        try:
            c["port"] = int(c.get("port") or PORTS[kind])
            assert 0 < c["port"] < 65536
        except (ValueError, AssertionError):
            raise Trouble("The port must be a number from 1 to 65535.", "Leave the port empty to use %d, the usual port of %s." % (PORTS[kind], NAMES[kind]))
        for k in ("user", "password", "database"):
            c[k] = str(c.get(k) or "")
        if not c["database"].strip():
            raise Trouble("No database name was given.", "Enter the %s." % ("service name, for example ORCLPDB1" if kind == "oracle" else "name of the database on that server"))
    t0 = time.time()
    s = KINDS[kind](c)
    took = round((time.time() - t0) * 1000)
    tables = s.tables()
    names = [t for t, _ in tables]
    if want is None and not c.get("test"):
        return {"tables": names}
    if want is None:
        out, end = [], time.time() + COUNT_TIME
        for name, guess in tables[:300]:
            row = {"name": name, "rows": guess, "exact": False, "error": None}
            if time.time() < end and (guess is None or guess < EXACT):
                try:
                    row.update(rows=s.count(name), exact=True)
                except Exception as e:
                    row["error"] = explain(e, c)[0][:160]
            out.append(row)
        return {"tables": out, "more": max(0, len(tables) - 300), "version": s.version, "ms": took, "encrypted": kind != "sqlite" and (c.get("tls") or "off") != "off"}
    if want not in names:
        raise Trouble("The table %s does not exist there." % want, "Press Test connection and choose one of the listed tables.")
    return {"data": s.rows(want, max(1, min(int(c.get("limit") or 50_000), MAX_ROWS)))}


# ---- failures in plain words ----

def answers(host, port):
    try:
        socket.create_connection((host, int(port)), 4).close()
        return True
    except (OSError, ValueError, TypeError):
        return False


def explain(e, c):
    """(what went wrong, one-line solution)"""
    if isinstance(e, Trouble):
        return str(e), e.fix
    kind, host, port = c.get("kind"), str(c.get("host") or ""), c.get("port")
    chain, x = [], e
    while x is not None and len(chain) < 8:
        chain.append(x)
        x = x.__cause__ or x.__context__
    text = " | ".join("%s: %s" % (type(x).__name__, x) for x in chain)
    low, name, here = text.lower(), NAMES.get(kind, "database"), host in ("127.0.0.1", "localhost", "::1")
    supa, own = "supabase" in host, "%s:%s" % (host, port)
    has = lambda *w: any(i in low for i in w)
    pooler = "In Supabase press Connect, choose Session pooler and copy its host (aws-...pooler.supabase.com) and its user (postgres.yourproject)."
    if isinstance(e, ImportError):
        return "The driver for %s is not installed (%s)." % (name, e.name), "Open Setup and press Install. It adds all database drivers."
    if has("tenant or user not found", "tenant/user", "no tenant identifier"):
        return "The Supabase pooler does not know this user for this host.", pooler
    if has("certificate verify failed", "certificate_verify_failed", "self-signed", "self signed", "hostname mismatch", "certificate is not valid", "unable to get local issuer", "doesn't match"):
        return "The certificate of the server could not be verified.", "Give the CA certificate file of your provider%s, or choose \"Encrypted, certificate not checked\"." % (" (Supabase: Database settings, SSL)" if supa else "")
    if any(isinstance(x, socket.gaierror) for x in chain) or has("getaddrinfo", "name or service not known", "nodename nor servname", "dns query name does not exist", "no such host", "name resolution", "nxdomain"):
        return "The host name %s was not found." % host, pooler if supa and host.startswith("db.") else "Check the spelling of the host and the internet connection. Enter only the name, without https:// or a path."
    if has("network is unreachable", "no route to host", "address family"):
        return "This computer cannot reach %s." % own, pooler if supa else "Connect to the network or VPN of the database, or use an IPv4 address."
    if has("28p01", "28000", "password authentication failed", "access denied for user", "(1045", "authentication failed", "authenticationfailed", "login failed", "18456", "ora-01017", "bad auth", "no password supplied") and not has("pg_hba", "4060"):
        return "The user name or password was refused.", "Check both, including capital letters. A pasted connection address must have special characters decoded." + (" " + pooler if supa and "." not in str(c.get("user")) and "pooler" in host else "")
    if has("pg_hba"):
        return "The server does not accept connections from this computer%s." % (" without encryption" if has("no encryption", "ssl off") else ""), "Choose an encrypted connection first. If it remains, ask the administrator to allow this computer in pg_hba.conf."
    if has("is not allowed to connect", "(1130", "40615", "not allowed to access the server"):
        return "The server refuses this computer's address.", "Ask the administrator to allow this computer's IP address in the user or firewall settings of the server."
    if has("3d000", "unknown database", "(1049", "cannot open database", "4060", "ora-12514", "dpy-6001", "service_name") or has("database") and has("does not exist"):
        return "There is no %s named %s on that server, or this user may not open it." % ("service" if kind == "oracle" else "database", c.get("database")), "Check the %s name; capital letters can matter." % ("service" if kind == "oracle" else "database")
    if has("(1044", "42501", "permission denied", "ora-00942", "not authorized", "ora-01031", "select permission", "command denied", "(1142"):
        return "This user is not allowed to read here.", "Ask the administrator for read (SELECT) permission for this user. Nothing more is needed."
    if has("caching_sha2", "requires secure", "secure transport", "require_secure", "ssl required", "ssl connection is required", "encryption is required", "sslmode", "no pq", "insecure transport"):
        return "The server accepts encrypted connections only.", "Set Encryption to \"Encrypted\"."
    if has("server refuses ssl", "does not support ssl", "doesn't support ssl", "server does not support", "ssl is not supported", "encryption not supported"):
        return "This server does not offer an encrypted connection.", "Set Encryption to \"None\" if the database is on this computer or in your own network."
    if has("wrong_version_number", "wrong version number", "unexpected_eof", "ssl handshake failed", "eof occurred", "record layer", "sslv3", "tlsv1 alert"):
        return "The encrypted connection could not be set up.", ("In Atlas open Network Access and allow this computer's IP address." if "mongodb.net" in host else "Set Encryption to \"None\" for a local server, or check that the port belongs to %s." % name)
    if has("refused", "10061"):
        return "Nothing answers at %s." % own, ("Start the %s service, or check its port (usual: %s)." % (name, PORTS.get(kind)) if here else "Check host and port (usual: %s), and that the server accepts connections from other computers." % PORTS.get(kind))
    odd = isinstance(e, (KeyError, IndexError, struct.error, UnicodeError)) or has("closedconnection", "server closed")
    if (odd or has("timed out", "timeout")) and answers(host, port):
        return "Something answers at %s, but it does not behave like %s." % (own, name), "Check the database type and the port. The usual port of %s is %s." % (name, PORTS.get(kind))
    if has("timed out", "timeout"):
        return "%s did not answer in time." % own, ("In Atlas open Network Access and allow this computer's IP address." if "mongodb.net" in host else "A firewall is the usual reason: ask for port %s to be opened for this computer, or connect to the VPN." % port)
    if has("network error", "connection reset", "closed the connection", "lost connection", "connection closed", "unpack", "packet sequence", "interfaceerror", "bad magic", "protocol", "closed by remote", "tds", "dpy-4011", "dpy-6005", "broken pipe", "unexpected"):
        return "Something answers at %s, but it does not behave like %s." % (own, name), "Check the database type and the port. The usual port of %s is %s." % (name, PORTS.get(kind))
    if has("locked", "disk image is malformed", "file is not a database"):
        return "The database file cannot be read now.", "Close the program that uses the file, or work on a copy of it."
    return text.split(" | ")[0][:300], "Send this message to the administrator of the database; it is the server's own text."


def main():
    c = {}
    try:
        c = json.load(sys.stdin)
        res = {"ok": True, **run(c)}
    except Exception as e:
        err, fix = explain(e, c)
        res = {"ok": False, "error": err, "fix": fix}
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
