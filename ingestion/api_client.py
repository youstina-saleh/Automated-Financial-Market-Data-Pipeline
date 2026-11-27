import requests
from config import API_KEY

BASE_URL = "https://api.twelvedata.com/time_series"


def fetch_data(symbol, outputsize=5):
    params = {
        "symbol": symbol,
        "interval": "1day",
        "outputsize": outputsize,
        "apikey": API_KEY,
    }
    response = requests.get(BASE_URL, params=params, timeout=10)
    print("HTTP status:", response.status_code)
    data = response.json()
    return data


if __name__ == "__main__":
    result = fetch_data("AAPL")
    print("Keys in response:", list(result.keys()))
    print("Status field:", result.get("status"))
    print("Number of rows:", len(result.get("values", [])))