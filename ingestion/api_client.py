import requests
from config import API_KEY

base_url = "https://api.twelvedata.com/time_series"
required_keys = ["meta", "values"]
required_columns = ["datetime", "open", "high", "low", "close", "volume"]


class api_error(Exception):
    pass


def check_response(response, data):
    # 1) http level
        if response.status_code != 200:
          raise api_error("http " + str(response.status_code) + ": " + str(data.get("message")))

    # 2) the api can return 200 and still say error inside the json
        if data.get("status") == "error":
         raise api_error("api error " + str(data.get("code")) + ": " + str(data.get("message")))

    # 3) check the shape of the data
        for key in required_keys:
         if key not in data:
            raise api_error("missing key: " + key)

        if len(data["values"]) == 0:
         raise api_error("no rows returned")

        for row in data["values"]:
         for col in required_columns:
            if col not in row:
                raise api_error("row missing column: " + col)


def fetch_data(symbol, outputsize=5):
    params = {
        "symbol": symbol,
        "interval": "1day",
        "outputsize": outputsize,
        "apikey": API_KEY,
    }
    response = requests.get(base_url, params=params, timeout=10)

    try:
        data = response.json()
    except ValueError:
        raise api_error("response is not valid json")

    check_response(response, data)
    return data


if __name__ == "__main__":
    data = fetch_data("AAPL")
    print("ok, rows:", len(data["values"]))

    # test on purpose with a symbol that does not exist
    try:
        fetch_data("NOT_A_REAL_SYMBOL_XYZ")
    except api_error as e:
        print("caught expected error:", e)