"""Central settings, read from environment variables (see .env.example)."""
import os

from dotenv import load_dotenv

load_dotenv()

DATA_DIR = os.getenv("DATA_DIR", "data")
CHROMA_DIR = os.path.join(DATA_DIR, "chroma")
TICKET_DB = os.path.join(DATA_DIR, "tickets.sqlite3")
KB_DIR = os.getenv("KB_DIR", "kb")

EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-3-small")
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4o-mini")

# Cosine similarity between the question and the best chunk. Below this, the agent escalates.
# Tune it on real questions (see README, "Choosing the threshold").
RELEVANCE_THRESHOLD = float(os.getenv("RELEVANCE_THRESHOLD", "0.35"))
