import json
import urllib.request

def fetch_osv(package, version, ecosystem="npm"):
    url = "https://api.osv.dev/v1/query"
    data = json.dumps({
        "package": {"name": package, "ecosystem": ecosystem},
        "version": version
    }).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode("utf-8"))

if __name__ == "__main__":
    result = fetch_osv("lodash", "4.17.15")
    with open("advisories.json", "w") as f:
        json.dump(result, f, indent=2)
    print("Saved advisories.json")
