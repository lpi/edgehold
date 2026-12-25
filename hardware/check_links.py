"""Opens every link in parts.csv and looks for the listed price: python3 hardware/check_links.py      Only the standard library. Buys nothing.

"price found" means the number stands somewhere on the page. Shops that refuse scripts are reported as such; open those by hand.
"""
import csv
import datetime
import os
import re
import subprocess
import sys


def fetch(url):
    r = subprocess.run(["curl", "-sL", "-m", "40", "-A", "Mozilla/5.0 (X11; Linux x86_64) Chrome/140", "-w", "\n%{http_code}", url], capture_output=True)
    body, _, code = r.stdout.decode("utf-8", "replace").rpartition("\n")
    return code, body


def main():
    lost = 0
    print(datetime.date.today(), "\n")
    for p in csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "parts.csv"))):
        if not p["url"]:
            continue
        code, body = fetch(p["url"])
        whole, cents = p["price"].split(".")
        pat = rf"(?<!\d){whole}[.,]{cents.rstrip('0')}0*(?!\d)" if cents.strip("0") else rf"(?<!\d){whole}(?:[.,]0+)?(?!\d)"
        text = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<style.*?</style>", "", body))
        state = "refused or gone" if code != "200" else "price found" if re.search(pat, text) else "PRICE NOT FOUND, look"
        lost += code == "200" and state != "price found"
        print(f"{p['id']:3s} {code} {p['price']:>7s} {p['currency']}  {state:24s} {p['item'][:60]}")
    return 1 if lost else 0


if __name__ == "__main__":
    sys.exit(main())
