"""Only imported by the disposable HTTP test instance. Nothing shared with the running app."""

import os

from app import db, events
from app.main import app as app

if not db.IS_TEST:
    raise RuntimeError("requires test schema")
events.KEY = bytes.fromhex(os.environ["LOCAL_TEST_KEY"])
