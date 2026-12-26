"""Load the sample case step by step through the same functions the buttons use."""
import shutil
import threading
import uuid

from app import config, intel, jobs, llm, pipeline, store
from .site import MAIN, SAMPLES

FILES = [("complaints.csv", "data", "complaints", True), ("call_records.xlsx", "data", "cdr", False), ("upi_transactions.csv", "data", "upi", False),
         ("chat_screenshot.png", "screenshots", "any", False), ("call_records_wrong_columns.csv", "data", "cdr", False), ("invoice.pdf", "files", "any", False)]
SITES = [MAIN, "missing-site.invalid", "members-forum.test", "bot-check.test", "geo-stream.test", "denied-shop.test", "down-shop.test", "private-profile.test",
         "suspended-profile.test", "expired-brand.test", "inside-redirect.test", "slow-shop.test"]


def blacklist():
    """Load the practice blacklist once."""
    if not store.one("SELECT 1 AS x FROM intel_sources WHERE name='Practice blacklist'"):
        sid = intel.save_source({"name": "Practice blacklist", "url": "", "meaning": "confirmed", "reliability": .9})
        intel.load(sid, (SAMPLES / "practice_blacklist.csv").read_bytes())


def daily(who):
    """The daily NCRP file as a new case, ready to be automated."""
    blacklist()
    old = store.one("SELECT c.case_id FROM complaints c JOIN sources s ON s.id=c.source_id WHERE s.name='ncrp_daily_2026-12-22.xlsx' ORDER BY c.id LIMIT 1")
    if old:  # its complaint numbers are already in the app
        return old["case_id"]
    cid = store.create_case("Sample: NCRP daily complaints", who, "Practice with invented data")
    staged = config.STAGING / uuid.uuid4().hex
    shutil.copyfile(SAMPLES / "ncrp_daily_2026-12-22.xlsx", staged)
    pipeline.import_file(cid, "ncrp_daily_2026-12-22.xlsx", staged, "data", "ncrp", "rules")
    return cid


def load():
    old = store.one("SELECT id FROM cases WHERE title='Sample: fake KYC desk' ORDER BY rowid LIMIT 1")
    if old:
        return old["id"]
    cid = store.create_case("Sample: fake KYC desk", "Demo Analyst", "Practice with invented data")

    def go():
        try:
            llm.test("local")
            smart = "local"
        except (RuntimeError, ValueError):
            smart = "rules"
        for h in SITES:
            j = jobs.request(cid, "http://%s/" % h, "Practice capture", "", "Demo Analyst")
            jobs.decide(j, True, "Demo Supervisor")
        for name, folder, layout, ai in FILES:
            staged = config.STAGING / uuid.uuid4().hex
            shutil.copyfile(SAMPLES / name, staged)
            pipeline.import_file(cid, name, staged, folder, layout, smart if ai else "rules", wait=True)
        pipeline.import_db(cid, {"kind": "sqlite", "path": str(SAMPLES / "bank_records.db"), "table": "beneficiaries"}, "any", "rules", wait=True)
    threading.Thread(target=go, daemon=True).start()
    return cid
