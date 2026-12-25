"""Token proxy on the new menus. Costs use the previous plan's frozen assumptions."""

import json

from .audit13 import OUT
from .meter import estimate
from .parity import compare


def main():
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")
    rows = []

    def collect(route, messages):
        n = sum(len(enc.encode_ordinary(item["content"])) for item in messages)
        rows.append(dict(route=route, tokens=n))

    report = compare(meter=collect)
    OUT.mkdir(exist_ok=True, parents=True)
    (OUT / "parity.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), "utf8"
    )
    price = estimate(rows)
    (OUT / "tokens.json").write_text(json.dumps(price, indent=2), "utf8")
    print(report, price)


if __name__ == "__main__":
    main()
