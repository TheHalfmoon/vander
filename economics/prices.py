"""Optional upstream rate-card drift probe. Never used during offline verification."""
import concurrent.futures
import html
import re
import urllib.request

SOURCES = {
    "E2B": ("https://e2b.dev/pricing", "0.000028", "0.000018"),
    "Northflank": ("https://northflank.com/pricing", "0.06667"),
    "Daytona": ("https://www.daytona.io/pricing", "0.0706", "0.0113"),
    "Modal": ("https://modal.com/pricing", "0.00003942", "0.00000667"),
    "Vercel": ("https://vercel.com/docs/sandbox/pricing", "0.128", "0.0212"),
    "Blaxel": ("https://blaxel.ai/pricing", "0.0000115"),
    "Sprites": ("https://sprites.dev/", "0.0385", "0.021875")
}


# Manual interpretations of the published comparison. A page string is never a quote.
# Each tuple is (tier, region, USD billing basis in source order).
BASIS={
    "E2B": ("Pro","unspecified","2-vCPU/s","4-GiB/s"),
    "Northflank": ("nf-compute-200","unspecified","plan/h"),
    "Daytona": ("Zen 3","unspecified","core/h","GiB/h"),
    "Modal": ("Sandbox","unspecified","core/s","GiB/s"),
    "Vercel": ("Pro","Cleveland","active-vCPU/h","provisioned-GB/h"),
    "Blaxel": ("Usage","unspecified","allocated-GB/s"),
    "Sprites": ("Fly","unspecified","used-CPU/h","used-GB/h")
}

def matches_reference(name,url,tier,region,currency,lines):
    """Compare separately reviewed structured inputs, never infer labels from HTML."""
    if name not in BASIS or currency!="USD":
        return False
    source,*rates=SOURCES[name]
    plan,location,*units=BASIS[name]
    return (url,tier,region)==(source,plan,location) and list(lines)==list(zip(units,rates,strict=True))

def probe(item):
    name, (url, *rates) = item
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (pricing research)"})
        with urllib.request.urlopen(req, timeout=15) as response:
            body = response.read(5000000).decode("utf-8", "replace")
        body = re.sub(r"(?is)<(script|style|svg)\b.*?</\1>", " ", body)
        txt = " ".join(html.unescape(re.sub("<[^>]+>", " ", body)).split())
        for rate in rates:
            match = re.search(r"(?<![0-9])" + re.escape(rate) + r"0*(?![0-9])", txt)
            if not match:
                return name + " REVIEW MISSING " + rate
            print(name, txt[max(0, match.start()-55):match.end()+55])
        return name + " MANUAL REVIEW REQUIRED - RATE STRINGS FOUND"
    except OSError as err:
        return name + " UNAVAILABLE " + type(err).__name__


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results = list(pool.map(probe, SOURCES.items()))
    print("\n".join(results))
    raise SystemExit(int(any(not r.endswith("FOUND") for r in results)))
