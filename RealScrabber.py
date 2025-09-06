import asyncio, time, random, re, pandas as pd
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

INPUT_URLS_CSV = "whatuni_undergrad_review_pages.csv"
MAX_CLICK_MORE = 20
SLEEP_RANGE = (3.0, 6.0)

def polite_sleep():
    time.sleep(random.uniform(*SLEEP_RANGE))

def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()

def extract_reviews(html, uni_hint=None, course_hint=None):
    soup = BeautifulSoup(html, "html.parser")
    rows = []

    # UPDATE these selectors after inspecting the live DOM
    review_cards = soup.select("[data-qa='review-card'], .review-card, article.review, .WUN-review-card")
    for card in review_cards:
        # review text
        text_el = card.select_one("[data-qa='review-text'], .review-text, p")
        review_text = clean_text(text_el.get_text(" ", strip=True) if text_el else "")

        # rating (try aria-label "X out of 5", then fallback to text)
        rating = None
        rating_el = card.select_one("[aria-label*='out of 5'], [data-qa='review-rating'], .rating")
        label = ""
        if rating_el:
            label = (rating_el.get("aria-label") or rating_el.get_text(" ", strip=True) or "").lower()
        m = re.search(r"([1-5])\s*out of\s*5", label)
        if m:
            rating = int(m.group(1))

        if review_text and len(review_text) >= 15:
            rows.append({
                "review_text": review_text,
                "rating": rating,
                "university": uni_hint,
                "course": course_hint
            })
    return rows

async def click_load_more(page):
    for _ in range(MAX_CLICK_MORE):
        clicked = False
        for sel in ["button:has-text('Load more')",
                    "button:has-text('Show more')",
                    "[data-qa='load-more']",
                    ".load-more"]:
            try:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible() and await btn.is_enabled():
                    await btn.click()
                    polite_sleep()
                    clicked = True
                    break
            except:
                pass
        if not clicked:
            break

async def scrape_one(url):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(user_agent=(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
            "AcademicResearchBot/1.0"
        ))
        page = await context.new_page()
        await page.goto(url, timeout=60000)
        polite_sleep()

        # Close cookie banner if present
        for sel in ["button:has-text('Accept')", "button:has-text('I agree')"]:
            try:
                btn = await page.query_selector(sel)
                if btn: await btn.click()
            except: pass

        # Page hints (not PII)
        uni_hint, course_hint = None, None
        try:
            content = await page.content()
            soup = BeautifulSoup(content, "html.parser")
            uni_el = soup.select_one("h1, [data-qa='uni-name']")
            if uni_el: uni_hint = clean_text(uni_el.get_text())
            course_el = soup.select_one("[data-qa='course-name'], h2")
            if course_el: course_hint = clean_text(course_el.get_text())
        except:
            pass

        await click_load_more(page)
        html = await page.content()
        await browser.close()

    return extract_reviews(html, uni_hint, course_hint)

async def scrape_all():
    urls = pd.read_csv(INPUT_URLS_CSV)["review_page_url"].dropna().unique().tolist()
    all_rows = []
    for i, url in enumerate(urls, 1):
        print(f"[{i}/{len(urls)}] {url}")
        try:
            rows = await scrape_one(url)
            all_rows.extend(rows)
        except Exception as e:
            print(f"ERROR: {e}")
        polite_sleep()

    df = pd.DataFrame(all_rows)
    if df.empty:
        print("No reviews extracted.")
        return

    # PII scrubbing
    df["review_text"] = df["review_text"].str.replace(
        r"[\w\.-]+@[\w\.-]+\.\w+", "[email_removed]", regex=True)
    df["review_text"] = df["review_text"].str.replace(
        r"@\w+", "[handle_removed]", regex=True)
    df = df[~df["review_text"].str.contains(r"\b\d{3,}[-\s]?\d{3,}\b", regex=True)]

    df["review_text"] = df["review_text"].str.strip()
    df = df.drop_duplicates(subset=["review_text"])
    df = df[["review_text", "rating", "university", "course"]]

    df.to_csv("whatuni_undergrad_reviews_clean.csv", index=False, encoding="utf-8")
    print(f"Saved {len(df)} reviews → whatuni_undergrad_reviews_clean.csv")

if __name__ == "__main__":
    asyncio.run(scrape_all())
