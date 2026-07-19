from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import re
import logging

from sherlock_project.sherlock import sherlock
from sherlock_project.notify import QueryNotify
from sherlock_project.result import QueryStatus
from sherlock_project.sites import SitesInformation

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sherlock-api")

app = FastAPI(
    title="Sherlock Social Finder API",
    description="Search for social media accounts by username across 400+ sites",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

site_data_cache = None


class QueryNotifyCollector(QueryNotify):
    def __init__(self):
        super().__init__()
        self.results = []

    def start(self, message):
        self.results = []

    def update(self, result):
        self.result = result
        if result.status == QueryStatus.CLAIMED:
            self.results.append({
                "site": result.site_name,
                "url": result.site_url_user
            })

    def finish(self, message=None):
        pass


class SearchRequest(BaseModel):
    username: str
    timeout: int = 30


class SearchResult(BaseModel):
    username: str
    total_found: int
    accounts: list[dict]
    total_sites_checked: int


def load_site_data():
    global site_data_cache
    if site_data_cache is None:
        sites = SitesInformation(honor_exclusions=True)
        site_data_cache = {site.name: site.information for site in sites}
    return site_data_cache


@app.get("/")
def root():
    return {
        "name": "Sherlock Social Finder API",
        "version": "1.0.0",
        "endpoints": {
            "GET /search/{username}": "Search by username in URL path",
            "POST /search": "Search with JSON body",
            "GET /sites": "List all supported sites",
        }
    }


@app.get("/sites")
def list_sites():
    site_data = load_site_data()
    return {
        "total": len(site_data),
        "sites": sorted(site_data.keys())
    }


@app.get("/search/{username}", response_model=SearchResult)
def search_by_path(username: str, timeout: int = Query(30, ge=5, le=120)):
    if not re.match(r'^[a-zA-Z0-9_.-]{2,}$', username):
        raise HTTPException(400, "Invalid username. Use 2+ chars (letters, numbers, _, ., -).")

    site_data = load_site_data()
    notifier = QueryNotifyCollector()

    try:
        sherlock(username, site_data, notifier, timeout=timeout)
    except Exception as e:
        log.error(f"Search failed for {username}: {e}")
        raise HTTPException(500, f"Search error: {str(e)[:300]}")

    return SearchResult(
        username=username,
        total_found=len(notifier.results),
        accounts=notifier.results,
        total_sites_checked=len(site_data),
    )


@app.post("/search", response_model=SearchResult)
def search_by_body(req: SearchRequest):
    return search_by_path(req.username, req.timeout)
