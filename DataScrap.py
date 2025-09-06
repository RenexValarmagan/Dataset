# pip install playwright pandas bs4
# python -m playwright install

import asyncio, time, random, re
import pandas as pd
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from playwright.async_api import async_playwright

SEARCH_URL = "https://www.whatuni.com/university-course-reviews/search/?study-level=undergraduate"
MAX_PAGES = 50           # safety cap; stop after this many paginations
SLEEP_RANGE = (3.0, 6.0) # politeness delay

def polite_sleep():
    time.sleep(random.uniform(*SLEEP_RANGE))

def extract_listing_links(html, base="https://www.whatuni.com"):
    soup = BeautifulSoup(html, "html.parser")
    links = set()
    # Look for result cards -> <a href="/university-course-reviews/<slug>/<id>/">
    for a in soup.select("a[href*='/university-course-reviews/']"):
        href = a.get("href", "")
        # Filter to university-course-reviews pages only (not ads or other assets)
        if "/university-course-reviews/" in href:
            links.add(urljoin(base, href.split("#")[0]))
    return sorted(links)

async def crawl_search_and_collect_urls():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
            "AcademicResearchBot/1.0"
        ))
        page = await context.new_page()
        await page.goto(SEARCH_URL, timeout=60000)
        polite_sleep()

        all_links = set()

        for _ in range(MAX_PAGES):
            # Extract links on this page
            html = await page.content()
            page_links = extract_listing_links(html)
            for u in page_links:
                all_links.add(u)

            # Try to go to next page: update selectors if needed
            clicked = False
            for sel in ["a[aria-label='Next']", "button:has-text('Next')", "a:has-text('Next')"]:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible():
                    await btn.click()
                    polite_sleep()
                    clicked = True
                    break

            if not clicked:
                break  # no next page; stop

        await browser.close()

    df = pd.DataFrame(sorted(all_links), columns=["review_page_url"])
    df.to_csv("whatuni_undergrad_review_pages.csv", index=False)
    print(f"Collected {len(df)} review listing URLs → whatuni_undergrad_review_pages.csv")

if __name__ == "__main__":
    asyncio.run(crawl_search_and_collect_urls())
