import requests
import csv
import time
import os
import shutil

def get_comments(permalink, headers):
    url = f"https://www.reddit.com{permalink}.json"
    comments_data = []
    try:
        response = requests.get(url, headers=headers)
        if response.status_code == 429:
            print("Rate limited on comments! Waiting 5 seconds...")
            time.sleep(5)
            response = requests.get(url, headers=headers)
            
        if response.status_code != 200:
            return comments_data
            
        data = response.json()
        if len(data) > 1:
            # First element is the post, second element contains the comments tree
            children = data[1].get('data', {}).get('children', [])
            for child in children:
                if child['kind'] == 't1': # 't1' means comment
                    c_data = child['data']
                    text = c_data.get('body', '').strip()
                    if text and text != '[deleted]' and text != '[removed]':
                        comments_data.append({
                            'type': 'Comment',
                            'title': '', # Will be filled by caller
                            'author': c_data.get('author', ''),
                            'subreddit': c_data.get('subreddit_name_prefixed', ''),
                            'upvotes': c_data.get('ups', 0),
                            'num_comments': '',
                            'url': f"https://www.reddit.com{c_data.get('permalink', '')}",
                            'text': text.replace('\n', ' ')
                        })
                        # Limit comments per thread to avoid skewing sentiment from a single massive thread
                        if len(comments_data) >= 20: 
                            break
    except Exception as e:
        print(f"Error fetching comments for {permalink}: {e}")
        
    time.sleep(1) # delay to be polite to Reddit API
    return comments_data

def scrape_reddit(query, target_count=800):
    url = "https://www.reddit.com/search.json"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }
    
    all_data = []
    after = None
    
    print(f"Scraping Reddit posts & comments for '{query}'...")
    
    while len(all_data) < target_count:
        params = {
            'q': query,
            'limit': 50,
            'type': 'link'
        }
        if after:
            params['after'] = after
            
        try:
            response = requests.get(url, headers=headers, params=params)
            
            if response.status_code == 429:
                print("Rate limited on search! Waiting 10 seconds before retrying...")
                time.sleep(10)
                continue
                
            if response.status_code != 200:
                print(f"Error {response.status_code}: {response.text}")
                break
                
            data = response.json()
            children = data.get('data', {}).get('children', [])
            
            if not children:
                print("No more posts found in search.")
                break
                
            for child in children:
                post = child.get('data', {})
                post_text = post.get('selftext', '').replace('\n', ' ').strip()
                post_title = post.get('title', '')
                permalink = post.get('permalink', '')
                
                # Add the Post itself if it has text
                if post_text or post_title:
                    all_data.append({
                        'type': 'Post',
                        'title': post_title.replace('\n', ' '),
                        'author': post.get('author', ''),
                        'subreddit': post.get('subreddit_name_prefixed', ''),
                        'upvotes': post.get('ups', 0),
                        'num_comments': post.get('num_comments', 0),
                        'url': f"https://www.reddit.com{permalink}",
                        'text': post_text if post_text else post_title.replace('\n', ' ')
                    })
                
                if len(all_data) >= target_count:
                    break
                    
                # Fetch Comments for this post if there are any
                if post.get('num_comments', 0) > 0 and len(all_data) < target_count:
                    comments = get_comments(permalink, headers)
                    for c in comments:
                        c['title'] = "Comment on: " + post_title.replace('\n', ' ')
                        all_data.append(c)
                        if len(all_data) >= target_count:
                            break
                            
                print(f"Progress: Collected {len(all_data)} data points...")
                            
            after = data.get('data', {}).get('after')
            if not after or len(all_data) >= target_count:
                break
                
            time.sleep(2)
            
        except Exception as e:
            print(f"An error occurred: {e}")
            break
            
    # Cleanup: move prior scripts if they exist in the parent folder into the current RR folder
    parent_dir = os.path.dirname(os.getcwd())
    files_to_move = ['scrape_twitter.py', 'scrape_reddit.py', 'rare_rabbit_reddit.csv']
    for f in files_to_move:
        src = os.path.join(parent_dir, f)
        if os.path.exists(src):
            try:
                shutil.move(src, f)
                print(f"Moved {f} to RR directory.")
            except Exception as e:
                pass
                
    # Save to CSV
    output_file = 'rare_rabbit_dataset.csv'
    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        if not all_data:
            print("No data found.")
        else:
            writer = csv.DictWriter(f, fieldnames=[
                'type', 'title', 'author', 'subreddit', 'upvotes', 'num_comments', 'url', 'text'
            ])
            writer.writeheader()
            writer.writerows(all_data)
            print(f"Successfully saved {len(all_data)} rows to {output_file}")

if __name__ == "__main__":
    scrape_reddit("Rare Rabbit", 800)
