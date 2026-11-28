import os
import sys

# Tests never reach Qloo or Groq: force the mock Qloo client and no LLM keys
# before config is imported (environment variables take precedence over .env).
os.environ["USE_MOCK_QLOO"] = "1"
os.environ["QLOO_API_KEY"] = ""
os.environ["GROQ_API_KEYS"] = ""
os.environ["GROQ_API_KEY"] = ""

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
