#!/usr/bin/env python3
"""Start the app:  python run.py [--demo] [--port 8000] [--host 127.0.0.1]"""
import argparse
import os
import sys
import threading
import webbrowser

if sys.version_info < (3, 10):
    sys.exit("Python 3.10 or newer is needed. Download it from https://www.python.org/downloads/")

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=8000)
    a.add_argument("--demo", action="store_true", help="also start the harmless practice websites and offer a sample case")
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--clear", action="store_true", help="delete every case, complaint and result, then end; accounts, settings and public blacklists stay")
    o = a.parse_args()
    if o.clear:
        import socket
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", o.port)) == 0:
                sys.exit("Close the app first.")
        if input("This deletes ALL cases, complaints, websites and evidence. Type DELETE to go on: ") != "DELETE":
            sys.exit("Nothing was deleted.")
        from app import fresh
        fresh.clear()
        print("The app is empty now.")
        sys.exit()
    if o.demo:
        from demo import site
        os.environ["PATROL_DEMO_HOSTS"] = site.start()
    from app import server
    url = "http://127.0.0.1:%d" % o.port
    print("Open %s  (press Ctrl+C to stop)" % url, flush=True)
    if not o.no_browser:
        threading.Timer(1, webbrowser.open, [url]).start()
    try:
        server.serve(o.host, o.port)
    except KeyboardInterrupt:
        pass
    except OSError as e:
        sys.exit("Could not start on port %d (%s). Try: python run.py --port 8010" % (o.port, e.strerror))
