import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("TWELVE_DATA_API_KEY")

if __name__ == "__main__":
    if API_KEY:
        print("Key loaded, length:", len(API_KEY))
    else:
        print("Key NOT found")