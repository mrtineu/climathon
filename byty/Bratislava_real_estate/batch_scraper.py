"""
Batch scraper for reality.sk
Scrapes search results pages and extracts all listings
"""

import requests
from bs4 import BeautifulSoup
import re
import time
import json
import os
from json_extractor import extract_json_from_url
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock


def extract_listing_urls_from_search_page(search_url):
    """
    Extract all listing URLs from a search results page
    
    Args:
        search_url: URL of the search results page
        
    Returns:
        list: List of listing URLs
    """
    print(f"🔍 Fetching search page: {search_url}")
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
    }
    
    response = requests.get(search_url, headers=headers, timeout=15)
    response.raise_for_status()
    
    soup = BeautifulSoup(response.text, 'html.parser')
    
    listing_urls = []
    
    # Find all links that match listing pattern
    # Listings typically have URLs like: /byty/..../ListingId/
    links = soup.find_all('a', href=re.compile(r'/(byty|domy|pozemky|garaz|objekty)/[^/]+/[A-Za-z0-9]+/?$'))
    
    for link in links:
        href = link.get('href')
        if href:
            # Make absolute URL if relative
            if href.startswith('/'):
                href = 'https://www.reality.sk' + href
            
            # Avoid duplicates
            if href not in listing_urls:
                listing_urls.append(href)
    
    print(f"✓ Found {len(listing_urls)} listings on this page")
    
    return listing_urls


def get_next_page_url(current_url, page_number):
    """
    Generate the URL for the next page
    
    Args:
        current_url: Current page URL
        page_number: Page number to generate
        
    Returns:
        str: URL for the specified page
    """
    # Add or modify page parameter
    if '?' in current_url:
        base_url = current_url.split('?')[0]
        params = current_url.split('?')[1]
        
        # Check if page parameter exists
        if 'page=' in params:
            # Replace existing page parameter
            params = re.sub(r'page=\d+', f'page={page_number}', params)
        else:
            # Add page parameter
            params += f'&page={page_number}'
        
        return f"{base_url}?{params}"
    else:
        return f"{current_url}?page={page_number}"


def get_existing_listing_ids(output_dir="data"):
    """
    Get a set of listing IDs that are already downloaded
    
    Args:
        output_dir: Directory containing JSON files
        
    Returns:
        set: Set of existing listing IDs
    """
    existing_ids = set()
    
    if not os.path.exists(output_dir):
        return existing_ids
    
    for filename in os.listdir(output_dir):
        if filename.endswith('_full.json') and filename != 'listing_urls.json':
            # Extract listing ID from filename (remove _full.json)
            listing_id = filename.replace('_full.json', '')
            existing_ids.add(listing_id)
    
    return existing_ids


def extract_listing_id_from_url(url):
    """
    Extract listing ID from URL
    
    Args:
        url: Listing URL
        
    Returns:
        str: Listing ID or None
    """
    match = re.search(r'/([A-Za-z0-9]+)/?$', url)
    return match.group(1) if match else None


def scrape_single_listing(url, output_dir, delay=0):
    """
    Scrape a single listing (for parallel execution)
    
    Args:
        url: Listing URL
        output_dir: Output directory
        delay: Delay after scraping (for rate limiting)
        
    Returns:
        tuple: (success: bool, listing_id: str, error: str or None)
    """
    try:
        data = extract_json_from_url(url, output_dir=output_dir, quiet=True)
        listing_id = data.get('listing_id', 'unknown')
        
        if delay > 0:
            time.sleep(delay)
        
        return (True, listing_id, None)
    except Exception as e:
        listing_id = extract_listing_id_from_url(url)
        return (False, listing_id, str(e))


def scrape_multiple_pages(base_url, num_pages=5, output_dir="data", delay=1, parallel_downloads=10):
    """
    Scrape multiple pages of search results
    
    Args:
        base_url: Base URL of the search results
        num_pages: Number of pages to scrape (default: 5)
        output_dir: Directory to save JSON files
        delay: Delay between requests in seconds (default: 1)
        parallel_downloads: Number of parallel downloads (default: 10)
    """
    print("="*80)
    print("🚀 BATCH SCRAPER FOR REALITY.SK")
    print("="*80)
    print(f"Base URL: {base_url}")
    print(f"Pages to scrape: {num_pages}")
    print(f"Output directory: {output_dir}")
    print(f"Parallel downloads: {parallel_downloads}")
    print(f"Delay between requests: {delay}s")
    print("="*80)
    
    # Get existing listing IDs to skip
    existing_ids = get_existing_listing_ids(output_dir)
    print(f"\n📂 Found {len(existing_ids)} existing listings (will skip)")
    print("-"*80)
    
    all_listing_urls = []
    
    # Scrape each page of search results
    for page_num in range(1, num_pages + 1):
        print(f"\n📄 PAGE {page_num}/{num_pages}")
        print("-"*80)
        
        if page_num == 1:
            search_url = base_url
        else:
            search_url = get_next_page_url(base_url, page_num)
        
        try:
            listing_urls = extract_listing_urls_from_search_page(search_url)

            if page_num == 1 and not listing_urls:
                print("\n" + "!"*80)
                print("! CRITICAL: Found 0 listing URLs on the first page.")
                print("! This likely means the website's structure has changed and the scraper's selectors are outdated.")
                print("! Please check the regex in `extract_listing_urls_from_search_page`.")
                print("! Aborting script.")
                print("!"*80)
                return []

            all_listing_urls.extend(listing_urls)
            
            print(f"✓ Total listings so far: {len(all_listing_urls)}")
            
            # Delay between page requests
            if page_num < num_pages:
                print(f"⏳ Waiting {delay}s before next page...")
                time.sleep(delay)
                
        except Exception as e:
            print(f"❌ Error scraping page {page_num}: {e}")
            continue
    
    # Remove duplicates
    all_listing_urls = list(set(all_listing_urls))
    
    # Filter out already downloaded listings
    urls_to_scrape = []
    skipped = 0
    
    for url in all_listing_urls:
        listing_id = extract_listing_id_from_url(url)
        if listing_id and listing_id in existing_ids:
            skipped += 1
        else:
            urls_to_scrape.append(url)
    
    print("\n" + "="*80)
    print(f"📊 SEARCH RESULTS SUMMARY")
    print("="*80)
    print(f"Total unique listings found: {len(all_listing_urls)}")
    print(f"Already downloaded: {skipped}")
    print(f"To download: {len(urls_to_scrape)}")
    print("="*80)
    
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    
    # Save the list of URLs
    urls_file = os.path.join(output_dir, "listing_urls.json")
    with open(urls_file, 'w', encoding='utf-8') as f:
        json.dump({
            "base_url": base_url,
            "pages_scraped": num_pages,
            "total_listings": len(all_listing_urls),
            "already_downloaded": skipped,
            "to_download": len(urls_to_scrape),
            "urls": all_listing_urls
        }, f, indent=2, ensure_ascii=False)
    
    print(f"💾 Saved listing URLs to: {urls_file}")
    
    if not urls_to_scrape:
        print("\n✅ All listings already downloaded! Nothing to do.")
        return all_listing_urls
    
    # Now scrape each individual listing sequentially
    print("\n" + "="*80)
    print(f"🔄 SCRAPING {len(urls_to_scrape)} NEW LISTINGS (sequentially)")
    print("="*80)
    
    successful = 0
    failed = 0
    
    for i, url in enumerate(urls_to_scrape, 1):
        print(f"[{i}/{len(urls_to_scrape)}] -> Starting: {url}")
        try:
            # Adding a small delay to be polite to the server
            time.sleep(0.5)
            success, listing_id, error = scrape_single_listing(url, output_dir, delay=0)
            if success:
                successful += 1
                print(f"[{i}/{len(urls_to_scrape)}] ✓ SUCCESS: {listing_id}")
            else:
                failed += 1
                print(f"[{i}/{len(urls_to_scrape)}] ❌ FAILED: {listing_id} - {error}")
        except Exception as e:
            failed += 1
            print(f"[{i}/{len(urls_to_scrape)}] ❌ CRASH: An error occurred for URL: {url}")
            import traceback
            traceback.print_exc()
    
    # Final summary
    print("\n" + "="*80)
    print("📊 FINAL SUMMARY")
    print("="*80)
    print(f"Total listings found: {len(all_listing_urls)}")
    print(f"Already existed: {skipped}")
    print(f"Newly downloaded: {successful}")
    print(f"Failed: {failed}")
    if len(urls_to_scrape) > 0:
        print(f"Success rate: {(successful/len(urls_to_scrape)*100):.1f}%")
    print("="*80)
    
    return all_listing_urls


def main():
    """Example usage"""
    # Starting URL
    base_url = "https://www.reality.sk/bratislava/predaj/?order=updated_date-newest"
    
    # Number of pages to scrape
    num_pages = 10
    
    # Output directory
    output_dir = "data"
    
    # Delay between requests (in seconds) - be respectful!
    delay = 1
    
    # Number of parallel downloads
    parallel_downloads = 8
    
    # Set to True to get detailed logs from each worker thread
    verbose_workers = False
    
    try:
        scrape_multiple_pages(
            base_url=base_url,
            num_pages=num_pages,
            output_dir=output_dir,
            delay=delay,
            parallel_downloads=parallel_downloads,
        )
        
        print("\n✅ Batch scraping completed successfully!")
        
    except KeyboardInterrupt:
        print("\n⚠️  Scraping interrupted by user")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

