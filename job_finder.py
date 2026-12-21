"""Free job finder. Python 3.8+, no extra packages.  Run: python job_finder.py
Edit companies.txt to add companies."""
import csv, html, json, os, re, urllib.parse, urllib.request

# Leave empty to collect every role, then filter on the page.
KEYWORDS = []
SKILLS = ["python", "java", "javascript", "typescript", "react", "node.js", "sql",
          "aws", "azure", "docker", "kubernetes", "c++", "golang", "excel",
          "power bi", "tableau", "looker", "pandas", "statistics",
          "machine learning", "figma", "testing", "devops"]
INDIA = r"\b(india|bengaluru|bangalore|hyderabad|pune|chennai|mumbai|delhi|gurgaon|gurugram|noida)\b"
OPEN = r"\b(worldwide|anywhere|global|apac|asia)\b"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "job-finder"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch(kind, name):
    """Yield (title, places, workplace type, link, description)."""
    if kind == "greenhouse":
        for j in get(f"https://boards-api.greenhouse.io/v1/boards/{name}/jobs?content=true")["jobs"]:
            text = re.sub(r"<[^>]+>", " ", html.unescape(j.get("content") or ""))
            yield j["title"], [j["location"]["name"]], "", j["absolute_url"], text
    elif kind == "lever":
        for j in get(f"https://api.lever.co/v0/postings/{name}?mode=json"):
            cats = j.get("categories", {})
            places = cats.get("allLocations") or [cats.get("location") or ""]
            text = " ".join([j.get("descriptionPlain") or ""] +
                            [x.get("content", "") for x in j.get("lists", [])])
            yield j["text"], places, j.get("workplaceType"), j["hostedUrl"], text
    elif kind == "ashby":
        for j in get(f"https://api.ashbyhq.com/posting-api/job-board/{name}")["jobs"]:
            places = [j.get("location") or ""]
            places += [s.get("location") or "" for s in j.get("secondaryLocations", [])]
            mode = j.get("workplaceType") or ("remote" if j.get("isRemote") else "")
            yield j["title"], places, mode, j["jobUrl"], j.get("descriptionPlain")
    else:
        raise ValueError("unknown platform")


def work_type(location, mode):
    s = (mode or "").lower().replace("-", "")
    if s not in ("remote", "hybrid", "onsite"):
        low = location.lower()
        s = "hybrid" if "hybrid" in low else "remote" if "remote" in low else "unknown"
    return s


def fit(location, mode):
    loc = location.lower()
    if re.search(INDIA, loc):
        return "India"
    if mode == "remote" or "remote" in loc:
        if re.search(OPEN, loc):
            return "Remote, likely open to India"
        if loc.strip(" ,") in ("", "remote"):
            return "Remote, check country rules"
    return None


def skills_in(text):
    low = (text or "").lower()
    return ";".join(s for s in SKILLS
                    if re.search(r"(?<![a-z0-9])" + re.escape(s) + r"(?![a-z0-9])", low))


# Roles to search on Adzuna (covers many companies, including large ones)
ROLES = ["data analyst", "software developer"]


def adzuna(app_id, app_key):
    for role in ROLES:
        query = urllib.parse.urlencode({"app_id": app_id, "app_key": app_key,
                                        "what": role, "results_per_page": 50,
                                        "max_days_old": 7, "sort_by": "date"})
        for j in get(f"https://api.adzuna.com/v1/api/jobs/in/search/1?{query}")["results"]:
            yield j


def experience(title, text):
    """Return (level, minimum years) guessed from the title and description."""
    t = title.lower()
    m = re.search(r"(\d{1,2})\s*(?:\+|(?:-|–|to)\s*\d{1,2})?\s*\+?\s*(?:years?|yrs?)\b[^.]{0,40}?experience",
                  (text or "").lower())
    years = int(m.group(1)) if m else ""
    if re.search(r"\b(senior|sr|lead|principal|staff|manager|director|head)\b", t):
        return "senior", years
    if re.search(r"\b(intern|internship|trainee|fresher|graduate|junior|jr)\b", t):
        return "junior", years
    if years != "":
        return ("junior" if years < 2 else "mid" if years < 5 else "senior"), years
    if re.search(r"\bassociate\b", t):
        return "junior", years
    return "unknown", years


def main():
    with open("companies.txt", encoding="utf-8-sig") as f:
        companies = [l.split() for l in f if l.strip() and not l.startswith("#")]
    seen = set()
    if os.path.exists("seen.txt"):
        with open("seen.txt", encoding="utf-8") as f:
            seen = set(f.read().split())
    rows, worked = [], 0
    for entry in companies:
        try:
            kind, name = entry
            for title, places, mode, link, text in fetch(kind, name):
                location = ", ".join(p for p in places if p)
                wtype = work_type(location, mode)
                match = fit(location, wtype)
                if match and (not KEYWORDS or any(k in title.lower() for k in KEYWORDS)):
                    rows.append(["" if link in seen else "NEW", name, title, location,
                                 match, link, skills_in(text), wtype, *experience(title, text)])
            worked += 1
            print(f"OK      {name}")
        except Exception as e:
            print(f"Skipped {' '.join(entry)}: {e}")
    app_id, app_key = os.environ.get("ADZUNA_ID"), os.environ.get("ADZUNA_KEY")
    if app_id and app_key:
        try:
            old = {s.split("?")[0] for s in seen}
            added = set()
            for j in adzuna(app_id, app_key):
                link, title = j["redirect_url"], re.sub(r"<[^>]+>", "", j["title"])
                key = link.split("?")[0]
                if key in added:
                    continue
                added.add(key)
                location = j.get("location", {}).get("display_name", "India")
                text = j.get("description", "")
                rows.append(["" if key in old else "NEW",
                             j.get("company", {}).get("display_name", "Not stated"),
                             title, location, "India", link, skills_in(title + " " + text),
                             work_type(location + " " + title, ""),
                             *experience(title, text)])
            worked += 1
            print(f"OK      Adzuna ({len(added)} jobs)")
        except Exception as e:
            print(f"Skipped Adzuna: {e}")
    else:
        print("Adzuna not set up (no ADZUNA_ID / ADZUNA_KEY)")
    if not worked:
        raise SystemExit("No company could be read. Old jobs.csv kept.")
    rows.sort(key=lambda r: r[0] != "NEW")
    with open("jobs.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["new", "company", "title", "location", "fit", "link", "skills", "type", "level", "years"])
        w.writerows(rows)
    with open("seen.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(seen | {r[5] for r in rows})))
    print(f"{len(rows)} matching jobs saved to jobs.csv")


if __name__ == "__main__":
    main()
