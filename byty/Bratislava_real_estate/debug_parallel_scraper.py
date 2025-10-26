"""
Debug Parallel Scraper for reality.sk

This script is designed to diagnose silent errors during parallel execution.
It scrapes only ONE page and uses a highly verbose worker function to track
every step of the process.
"""

import time
import os
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock

# Import the necessary functions from the other files
from batch_scraper import extract_listing_urls_from_search_page, get_existing_listing_ids, extract_listing_id_from_url, get_next_page_url
from json_extractor import extract_json_from_url

def scrape_single_listing_verbose(url, output_dir):
    """
    A highly verbose version of the scraping worker function to diagnose issues.
    """
    thread_id = os.getpid()
    listing_id = extract_listing_id_from_url(url) or "unknown"
    
    print(f"[WORKER {thread_id}] STARTING for listing: {listing_id}")
    
    try:
        # Step 1: Announce the network request
        print(f"[WORKER {thread_id}] Fetching URL: {url}")
        
        # Step 2: Call the core extraction logic
        print(f"[WORKER {thread_id}] Calling extract_json_from_url...")
        data = extract_json_from_url(url, output_dir=output_dir, quiet=True)
        print(f"[WORKER {thread_id}] JSON extraction complete, data received.")
        
        # Step 3: Confirm the listing ID from the data
        final_listing_id = data.get('listing_id', 'unknown_after_scrape')
        print(f"[WORKER {thread_id}] Data processed for listing: {final_listing_id}")
        
        # Step 4: Announce completion
        print(f"[WORKER {thread_id}] FINISHED for listing: {final_listing_id}")
        return (True, final_listing_id, None)

    except Exception as e:
        # Step 5: Catch and report any and all errors with a full traceback
        print(f"\n" + "!"*80)
        print(f"! [WORKER {thread_id}] CRASHED while processing listing: {listing_id}")
        print(f"! URL: {url}")
        import traceback
        traceback.print_exc()
        print("!"*80 + "\n")
        return (False, listing_id, str(e))

def main_debug():
    """
    Main function for the debug scraper.
    """
    base_url = "https://www.reality.sk/bratislava/predaj/?order=updated_date-newest"
    output_dir = "data"
    parallel_downloads = 10
    num_pages_to_scrape = 1000    

    print("="*80)
    print("🚀 DEBUG PARALLEL SCRAPER")
    print("="*80)
    print(f"Scraping {num_pages_to_scrape} pages starting from: {base_url}")
    print(f"Output directory: {output_dir}")
    print(f"Parallel downloads: {parallel_downloads}")
    print("="*80)

    # Get existing listing IDs to avoid re-downloading
    existing_ids = get_existing_listing_ids(output_dir)
    print(f"Found {len(existing_ids)} existing listings in '{output_dir}'.")

    total_new_listings_found = 0
    total_successful_scrapes = 0
    total_failed_scrapes = 0

    for page_num in range(1, num_pages_to_scrape + 1):
        page_url = get_next_page_url(base_url, page_num)
        urls_to_scrape = [] # Initialize here to prevent UnboundLocalError
        
        print(f"\n" + "-"*80)
        print(f"📄 Processing Page {page_num}/{num_pages_to_scrape}: {page_url}")
        print("-"*80)

        try:
            # 1. Get URLs from the current page
            urls_on_page = extract_listing_urls_from_search_page(page_url)
            if not urls_on_page:
                print("⚠️ No listing URLs found on this page. It might be the last page.")
                break # Stop if a page has no listings

            # 2. Filter out existing listings
            urls_to_scrape = [u for u in urls_on_page if extract_listing_id_from_url(u) not in existing_ids]
            
            print(f"Found {len(urls_on_page)} total listings on page. {len(urls_to_scrape)} are new.")
            
            if not urls_to_scrape:
                print("✅ All listings from this page are already downloaded.")
                continue # Move to the next page

            # Add new listings to the set of existing IDs to avoid processing them again if they appear on subsequent pages
            new_ids_on_page = {extract_listing_id_from_url(u) for u in urls_to_scrape}
            existing_ids.update(new_ids_on_page)
            total_new_listings_found += len(urls_to_scrape)

            # 3. Scrape new listings in parallel
            print(f"🔄 Launching {len(urls_to_scrape)} verbose workers for this page...")
            
            with ThreadPoolExecutor(max_workers=parallel_downloads) as executor:
                future_to_url = {executor.submit(scrape_single_listing_verbose, url, output_dir): url for url in urls_to_scrape}
                
                page_successful = 0
                page_failed = 0

                for future in as_completed(future_to_url):
                    try:
                        success, listing_id, error_msg = future.result()
                        if success:
                            page_successful += 1
                        else:
                            page_failed += 1
                    except Exception as exc:
                        page_failed += 1
                        print(f"‼️ A future generated an exception: {exc}")

            print(f"🏁 Page {page_num} complete. Success: {page_successful}, Failed: {page_failed}")
            total_successful_scrapes += page_successful
            total_failed_scrapes += page_failed

        except requests.exceptions.ConnectionError as e:
            print(f"\n" + "🔥"*80)
            print(f"🔥 A NETWORK CONNECTION ERROR occurred while processing page {page_num}.")
            print(f"🔥 ERROR: {e}")
            print(f"🔥 This is likely a DNS or internet connectivity issue. SKIPPING THIS PAGE.")
            print("🔥"*80 + "\n")
            continue # Skip to the next page

        except Exception as e:
            print(f"\n" + "🔥"*80)
            print(f"🔥 A critical error occurred while processing page {page_num}: {e}")
            import traceback
            traceback.print_exc()
            print("🔥"*80 + "\n")
            # Assume all listings that were meant to be scraped on this page have failed
            total_failed_scrapes += len(urls_to_scrape) 
            continue # Continue to the next page

    print("\n\n" + "="*80)
    print("🎉 SCRAPING COMPLETE")
    print("="*80)
    print(f"Total pages processed: {num_pages_to_scrape}")
    print(f"Total new listings found: {total_new_listings_found}")
    print(f"Total successful scrapes: {total_successful_scrapes}")
    print(f"Total failed scrapes: {total_failed_scrapes}")
    print("="*80)

if __name__ == "__main__":
    main_debug()
