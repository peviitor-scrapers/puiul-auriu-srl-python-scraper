# PUIUL AURIU S.R.L. — scraper peviitor.ro

Două surse publice: API-ul ANOFM filtrat după CIF și REST API-ul 9to5.ro
(`/wp-json/wp/v2/job-listings?search=PUIUL%20AURIU`), cu JSON-LD `JobPosting`.

## De ce există

- ANAF: `30077600` — PUIUL AURIU S.R.L., J2012000275339, Ipotești, Suceava.
- La 29.11.2026: 3 anunțe ANOFM live (create 02.11, expiră 30.11) și 3 anunțe
  9to5 `status-publish` („Tehnician Frigotehnist” 25.11, „Maistru Întretinere
  Si Reparatii Masini-Unelte” 08.11, „Director Comercial” 08.11), toate în
  Botoșani. Unul dintre ele are `_job_anofm_id=3356701`, dar ANOFM-ul original
  e șters, deci e disponibil doar pe 9to5.
- **Niciunul nu era în peviitor**: `/v1/scraper/jobs/?cif=30077600` -> 404 și
  `/v1/search/?company=PUIUL%20AURIU%20S.R.L.` -> 404.
- Code search în `peviitor-ro` / `peviitor-scrapers` după CIF / firmă / 9to5.ro
  -> 0 rezultate: niciun runner general nu acoperă sursele.

## Reguli

- numai GET public, fără autentificare;
- GDPR: nu citim `contact_name` din ANOFM și nici câmpurile de contact;
- doar anunțuri proaspete (<= 180 zile) și neexpirate (`validThrough` / ANOFM);
- anti-dublare: URL-urile deja prezente pe CIF nu se reîncarcă;
- `python scraper.py` = dry run; `python scraper.py --upload` = upload;
- teste offline: `python -m unittest discover -s tests -v`.

## Workflow

`.github/workflows/scrape.yml` rulează zilnic la 06:55 UTC și la `workflow_dispatch`.
