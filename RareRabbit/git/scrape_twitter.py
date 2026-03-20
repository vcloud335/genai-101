import asyncio
from playwright.async_api import async_playwright
import csv

async def scrape_twitter():
    async with async_playwright() as p:
        print("Launching browser. Please log in to your Twitter account when the browser opens.")
        # Launching in non-headless mode so you can see and log in
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(viewport={'width': 1280, 'height': 800})
        page = await context.new_page()
        
        # Go to Twitter login page
        await page.goto("https://twitter.com/login")
        print("Waiting for login... (The script will proceed when the Search box appears)")
        
        # Wait up to 5 minutes for the user to log in and the search bar to appear
        try:
            await page.wait_for_selector('[data-testid="SearchBox_Search_Input"]', timeout=300000)
        except Exception as e:
            print("Login timed out after 5 minutes.")
            await browser.close()
            return
            
        print("Login detected! Proceeding to search for 'Rare Rabbit'...")
        
        # Execute search for "Rare Rabbit"
        search_query = "Rare Rabbit"
        await page.goto(f"https://twitter.com/search?q={search_query.replace(' ', '%20')}&src=typed_query&f=live")
        
        # Wait for the first tweet to appear
        await page.wait_for_selector('[data-testid="tweet"]', timeout=20000)
        
        tweets_data = []
        seen_tweets = set()
        
        print("Scraping 100 tweets...")
        while len(tweets_data) < 100:
            tweets = await page.query_selector_all('[data-testid="tweet"]')
            
            for tweet in tweets:
                try:
                    # Bring tweet into view
                    await tweet.scroll_into_view_if_needed()
                    
                    # Get tweet text
                    text_elem = await tweet.query_selector('[data-testid="tweetText"]')
                    text = await text_elem.inner_text() if text_elem else ""
                    
                    # Get author name and handle
                    user_elem = await tweet.query_selector('[data-testid="User-Name"]')
                    if user_elem:
                        author_info = await user_elem.inner_text()
                        lines = author_info.split('\n')
                        author = lines[0] if len(lines) > 0 else ""
                        handle = lines[1] if len(lines) > 1 else ""
                    else:
                        author, handle = "", ""
                    
                    # Get URL
                    time_elem = await tweet.query_selector('time')
                    full_url = ""
                    date = ""
                    if time_elem:
                        url_elem = await time_elem.evaluate_handle('el => el.parentElement')
                        url = await url_elem.get_attribute('href')
                        date = await time_elem.get_attribute('datetime')
                        full_url = f"https://twitter.com{url}" if url else ""
                        
                    if full_url and full_url not in seen_tweets and text:
                        seen_tweets.add(full_url)
                        tweets_data.append({
                            'url': full_url,
                            'date': date,
                            'author': author,
                            'handle': handle,
                            'text': text.replace('\n', ' ')
                        })
                        print(f"Scraped {len(tweets_data)}/100 tweets: {author} ({handle})")
                        
                        if len(tweets_data) >= 100:
                            break
                            
                except Exception as e:
                    continue
            
            # Scroll down to load more tweets
            await page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
            await page.wait_for_timeout(2000)
            
        # Save results to CSV
        output_file = 'rare_rabbit_tweets.csv'
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            if not tweets_data:
                print("No tweets were found.")
            else:
                writer = csv.DictWriter(f, fieldnames=['url', 'date', 'author', 'handle', 'text'])
                writer.writeheader()
                writer.writerows(tweets_data)
            
        print(f"Finished scraping. Saved {len(tweets_data)} tweets to {output_file}")
        await browser.close()

if __name__ == "__main__":
    asyncio.run(scrape_twitter())
