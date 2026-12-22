"""Free job finder. Python 3.8+, no extra packages.  Run: python job_finder.py
Edit companies.txt to add companies."""
import csv, html, json, os, re, urllib.error, urllib.parse, urllib.request

# Leave empty to collect every role, then filter on the page.
KEYWORDS = []
SKILLS = ["python", "java", "javascript", "typescript", "react", "node.js", "sql",
          "aws", "azure", "docker", "kubernetes", "c++", "golang", "excel",
          "power bi", "tableau", "looker", "pandas", "statistics",
          "machine learning", "figma", "testing", "devops"]
INDIA = r"\b(india|bengaluru|bangalore|hyderabad|pune|chennai|mumbai|delhi|gurgaon|gurugram|noida)\b"
OPEN = r"\b(worldwide|anywhere|global|apac|asia)\b"


def get(url, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "job-finder", **(headers or {})})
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


def jsearch(api_key):
    """Google for Jobs results (LinkedIn, Indeed, Monster and more) via RapidAPI.
    Free plan: 200 requests a month, so one request per role per run."""
    for role in JSEARCH_ROLES:
        query = urllib.parse.urlencode({"query": role + " jobs in India", "country": "in",
                                        "date_posted": "week", "num_pages": 1})
        head = {"X-RapidAPI-Key": api_key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"}
        for path in ("search-v2", "search"):  # newer path first, then the older one
            try:
                data = get(f"https://jsearch.p.rapidapi.com/{path}?{query}", head).get("data", [])
                break
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
        else:
            raise RuntimeError("JSearch search path not found (404). Check the endpoint name on its RapidAPI page.")
        if isinstance(data, dict):  # some versions wrap the list
            data = data.get("jobs") or data.get("results") or []
        yield from data


def about(text):
    return re.sub(r"\s+", " ", text or "").strip()[:1500]


# Each role costs 1 of your 200 free JSearch requests per run, so keep this short.
JSEARCH_ROLES = ["data analyst"]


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
                                 match, link, skills_in(text), wtype, *experience(title, text), about(text)])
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
                             *experience(title, text), about(text)])
            worked += 1
            print(f"OK      Adzuna ({len(added)} jobs)")
        except Exception as e:
            print(f"Skipped Adzuna: {e}")
    else:
        print("Adzuna not set up (no ADZUNA_ID / ADZUNA_KEY)")
    rapid = os.environ.get("RAPIDAPI_KEY")
    if rapid:
        try:
            added = set(r[5] for r in rows)
            count = 0
            for j in jsearch(rapid):
                link = re.sub(r"[?&]utm_[^&]*", "", j.get("job_apply_link") or "")
                if not link.startswith("https://") or link in added:
                    continue
                added.add(link)
                count += 1
                title, text = j.get("job_title") or "", j.get("job_description") or ""
                location = ", ".join(x for x in [j.get("job_city"), j.get("job_state"), j.get("job_country")] if x)
                if j.get("job_is_remote"):
                    location += ", Remote"
                rows.append(["" if link in seen else "NEW", j.get("employer_name") or "Not stated",
                             title, location, "India", link, skills_in(title + " " + text),
                             work_type(location, ""), *experience(title, text), about(text)])
            worked += 1
            print(f"OK      JSearch ({count} jobs)")
        except Exception as e:
            print(f"Skipped JSearch: {e}")
    else:
        print("JSearch not set up (no RAPIDAPI_KEY)")
    if not worked:
        raise SystemExit("No company could be read. Old jobs.csv kept.")
    rows.sort(key=lambda r: r[0] != "NEW")
    with open("jobs.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["new", "company", "title", "location", "fit", "link", "skills", "type", "level", "years", "about"])
        w.writerows(rows)
    with open("seen.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(seen | {r[5] for r in rows})))
    print(f"{len(rows)} matching jobs saved to jobs.csv")


if __name__ == "__main__":
    main()
