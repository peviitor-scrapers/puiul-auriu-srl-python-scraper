#!/usr/bin/env python3
"""Scraper pentru PUIUL AURIU S.R.L. (CIF 30077600) - peviitor.ro.

Două surse publice, ambele fără autentificare:
  1. API-ul ANOFM (mediere.anofm.ro), filtrat după CIF;
  2. REST API-ul public al 9to5.ro, prin
     ``/wp-json/wp/v2/job-listings?search=PUIUL%20AURIU`` (endpointul
     ``?company=`` ignoră filtrul), cu JSON-LD ``JobPosting`` de pe fiecare
     pagină.

La 29.11.2026 firma are 3 anunțe ANOFM live (create 02.11, valabile până la
30.11) și 3 anunțe 9to5 ``status-publish`` (două reluări ANOFM și unul cu
sursa ANOFM ștearsă, id 3356701). **Niciunul nu era în peviitor**:
``/v1/scraper/jobs/?cif=30077600`` -> 404 și
``/v1/search/?company=PUIUL%20AURIU%20S.R.L.`` -> 404. Code search în
peviitor-ro / peviitor-scrapers după CIF / firmă / 9to5.ro -> 0 rezultate:
niciun runner general nu acoperă sursele.

Reguli respectate:
  - numai GET public, fără autentificare;
  - GDPR: nu citim ``contact_name`` din ANOFM, nici câmpurile de contact;
  - doar anunțuri proaspete (<= 180 zile) și neexpirate;
  - anti-dublare: verificăm URL-urile deja prezente pe CIF în peviitor;
  - ``python scraper.py`` = dry run; ``python scraper.py --upload`` = upload.
"""

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

import nine_to_five

CIF = "30077600"
COMPANY = "PUIUL AURIU S.R.L."
ANOFM_API = ("https://mediere.anofm.ro/api/entity/vw_public_job_posting"
             "?rowCount=100&employer_tax_code=" + CIF)
JOB_URL = "https://mediere.anofm.ro/app/module/mediere/job/"
LIST_URL = ("https://www.9to5.ro/wp-json/wp/v2/job-listings?search="
            + urllib.parse.quote("PUIUL AURIU") + "&per_page=100")
PEVIITOR_JOBS_URL = "https://api.peviitor.ro/v1/scraper/jobs/?cif=" + CIF
UPLOAD_URL = "https://api.peviitor.ro/v1/scraper/jobs/upload/"
USER_AGENT = "puiul-auriu-srl-python-scraper"
FRESH_DAYS = 180

WORKMODE_BY_REGIME = {
    1: "on-site", 2: "remote", 3: "remote",
    4: "hybrid", 5: "hybrid", 6: "remote",
}
CITY_FIXES = {
    "BOTOSANI": "Botoșani",
    "BUCURESTI": "București",
    "IASI": "Iași",
    "SUCEAVA": "Suceava",
}


def fetch(url):
    """GET public cu User-Agent explicit."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8", "replace")


def clean_location(raw):
    """'Botoșani > MUNICIPIUL BOTOSANI > BOTOSANI' -> 'Botoșani'."""
    value = (raw or "").split(" > ")[-1].strip()
    key = value.upper()
    if key.startswith("BUCURESTI"):
        return "București"
    return CITY_FIXES.get(key, value.title() if value.isupper() else value)


def parse_day(value):
    """Extrage data (YYYY-MM-DD) din created_at / datePosted / expiry."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def is_fresh(day, today=None):
    """Jobul trebuie creat în ultimele 180 de zile (și nu în viitor)."""
    today = today or date.today()
    return bool(day and timedelta(days=0) <= today - day <= timedelta(days=FRESH_DAYS))


def not_expired(day, today=None):
    return bool(day is None or day >= (today or date.today()))


def anofm_jobs(today=None):
    """Joburile proaspete și neexpirate ale firmei din ANOFM."""
    data = json.loads(fetch(ANOFM_API))
    jobs = []
    for row in data.get("rows", []):
        if row.get("employer_tax_code") != CIF:
            continue
        day = parse_day(row.get("created_at"))
        expiry = parse_day(row.get("job_expiry_date"))
        if not is_fresh(day, today) or not not_expired(expiry, today):
            continue
        job = {
            "url": JOB_URL + str(row["id"]),
            "title": row.get("occupation", ""),
            "company": COMPANY,
            "cif": CIF,
            "location": [clean_location(row.get("address_locality_name"))],
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "scraped",
        }
        workmode = WORKMODE_BY_REGIME.get(row.get("work_regime_id"))
        if workmode:
            job["workmode"] = workmode
        jobs.append(job)
    return jobs


def parse_job_posting(html):
    """Extrage JSON-LD JobPosting (primul obiect de tip JobPosting)."""
    for match in re.finditer(
            r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
            html, re.I | re.S):
        try:
            data = json.loads(match.group(1))
        except ValueError:
            continue
        candidates = data if isinstance(data, list) else [data]
        for obj in candidates:
            if isinstance(obj, dict) and obj.get("@type") == "JobPosting":
                return obj
    return None


def same_company(posting):
    """9to5 scrie 'SC PUIUL AURIU SRL'; comparăm numele normalizat."""
    hiring = posting.get("hiringOrganization") or {}
    name = hiring.get("name", "") if isinstance(hiring, dict) else str(hiring)
    tokens = re.sub(r"\b(SC|SRL|S\.R\.L\.)\b", "", name.upper())
    return "PUIUL AURIU" in tokens


def site_jobs(today=None):
    """Anunțurile 9to5 publicate, ale firmei, proaspete și neexpirate."""
    rows = nine_to_five.fetch_rows("PUIUL AURIU", LIST_URL)
    if not isinstance(rows, list):
        return []
    jobs = []
    for row in rows:
        if row.get("status") != "publish" or not row.get("link"):
            continue
        posting = parse_job_posting(fetch(row["link"]))
        if not posting or not same_company(posting):
            continue
        day = parse_day(posting.get("datePosted"))
        expiry = parse_day(posting.get("validThrough"))
        if not is_fresh(day, today) or not not_expired(expiry, today):
            continue
        address = (posting.get("jobLocation") or {}).get("address", {})
        jobs.append({
            "url": row["link"],
            "title": posting.get("title", ""),
            "company": COMPANY,
            "cif": CIF,
            "location": [clean_location(address.get("addressLocality") or "Botoșani")],
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "scraped",
        })
    return jobs


def existing_urls():
    """URL-uri deja încărcate pe acest CIF (anti-dublare)."""
    try:
        raw = fetch(PEVIITOR_JOBS_URL)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return set()
        raise
    start = min([i for i in (raw.find("["), raw.find("{")) if i >= 0], default=-1)
    if start < 0:
        return set()
    try:
        parsed = json.loads(raw[start:])
    except ValueError:
        return set()
    docs = (parsed if isinstance(parsed, list)
            else (parsed.get("response") or {}).get("docs") or parsed.get("data") or [])
    return {str(doc.get("url")) for doc in docs
            if isinstance(doc, dict) and doc.get("url")}


def upload(jobs):
    """Trimite joburile către peviitor și întoarce răspunsul API-ului."""
    body = json.dumps(jobs, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        UPLOAD_URL, data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8")


def main():
    anofm = anofm_jobs()
    site = site_jobs()
    print(f"ANOFM: {len(anofm)} joburi | 9to5.ro: {len(site)} joburi")
    seen = set()
    jobs = []
    for job in anofm + site:
        if job["url"] in seen:
            continue
        seen.add(job["url"])
        jobs.append(job)

    existing = existing_urls() if "--upload" in sys.argv else set()
    to_send = [job for job in jobs if job["url"] not in existing]

    print(f"Total joburi de trimis: {len(to_send)}")
    print(json.dumps(to_send, indent=2, ensure_ascii=False))

    if "--upload" in sys.argv:
        if to_send:
            print("Uploading...", upload(to_send))
        else:
            print("No new jobs - nothing to upload.")
    else:
        print("DRY RUN - nothing was sent. Run with --upload to send the jobs.")


if __name__ == "__main__":
    main()
