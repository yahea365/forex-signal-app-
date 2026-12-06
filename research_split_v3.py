from pathlib import Path
from research_engine_v3 import load_pair

FILES = {
    "EURUSD": (
        "eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv",
        "eurusd-m15-ask-2y.csv"
    ),
    "GBPUSD": (
        "gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv",
        "gbpusd-m15-ask-2y.csv"
    )
}

def split_data(rows):
    n = len(rows)

    a = int(n * 0.60)
    b = int(n * 0.80)

    train = rows[:a]
    validation = rows[a:b]
    test = rows[b:]

    assert train[-1]["ts"] < validation[0]["ts"]
    assert validation[-1]["ts"] < test[0]["ts"]

    return train, validation, test

def main():
    for symbol, files in FILES.items():
        rows = load_pair(symbol, *files)

        train, validation, test = split_data(rows)

        print("\n" + "=" * 50)
        print(symbol, "CHRONOLOGICAL SPLIT")
        print("=" * 50)

        for name, part in (
            ("TRAIN", train),
            ("VALIDATION", validation),
            ("FINAL TEST", test)
        ):
            print(
                name,
                "| candles:", len(part),
                "| first:", part[0]["ts"],
                "| last:", part[-1]["ts"]
            )

        print("Split integrity: PASS")

if __name__ == "__main__":
    main()
