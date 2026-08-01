import os

from dotenv import load_dotenv

load_dotenv()

OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
DB_PATH = os.environ.get("HELPDESK_DB_PATH", os.path.join(os.path.dirname(__file__), "..", "helpdesk.db"))
MAX_TOOL_ITERATIONS = int(os.environ.get("HELPDESK_MAX_TOOL_ITERATIONS", "5"))
