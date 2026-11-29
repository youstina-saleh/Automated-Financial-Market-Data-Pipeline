import os
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("TWELVE_DATA_API_KEY")

if not api_key:
    raise ValueError("API key not found. Check your .env file.")