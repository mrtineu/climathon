"""
Extract all JSON-LD structured data from reality.sk listings
This is more reliable than HTML parsing as it uses official schema.org data
"""

import requests
from bs4 import BeautifulSoup
import json
import os
import re
from datetime import datetime


def extract_json_from_url(url, output_dir="data", quiet=False):
    """
    Extract all JSON-LD structured data from a reality.sk listing
    
    Args:
        url: Full URL of the reality.sk listing
        output_dir: Directory to save JSON files
        quiet: If True, suppress output messages (for parallel processing)
    """
    if not quiet:
        print(f"🔍 Extracting JSON data from: {url}\n")
    
    # Fetch the page
    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
    }
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    
    soup = BeautifulSoup(response.text, 'html.parser')
    
    # Find all JSON-LD script tags
    json_scripts = soup.find_all('script', type='application/ld+json')
    
    if not quiet:
        print(f"✓ Found {len(json_scripts)} JSON-LD structured data blocks\n")
    
    # Extract listing ID from URL
    listing_id_match = re.search(r'/([A-Za-z0-9]+)/?$', url)
    listing_id = listing_id_match.group(1) if listing_id_match else 'unknown'
    
    # Create output directory
    os.makedirs(output_dir, exist_ok=True)
    
    # Combine all useful data into one structured document
    combined_data = {
        "listing_id": listing_id,
        "url": url,
        "scraped_at": datetime.utcnow().isoformat() + "Z",
        "json_ld_data": []
    }
    
    # Parse each JSON-LD block
    for i, script in enumerate(json_scripts, 1):
        try:
            json_data = json.loads(script.string)
            json_type = json_data.get('@type', 'Unknown')
            
            if not quiet:
                print(f"📄 JSON #{i} - Type: {json_type}")
            
            # Add to combined data
            combined_data["json_ld_data"].append(json_data)
            
            # Extract specific useful data based on type
            if json_type == "Product":
                combined_data["product"] = json_data
                combined_data["title"] = json_data.get("name")
                combined_data["images"] = json_data.get("image", [])
                if "offers" in json_data:
                    offer = json_data["offers"]
                    combined_data["price"] = {
                        "value": offer.get("price"),
                        "currency": offer.get("priceCurrency", "EUR"),
                        "type": "monthly" if "měsíc" in offer.get("description", "") or "mesiac" in offer.get("description", "") else "total"
                    }
            
            elif json_type == "SingleFamilyResidence" or json_type == "Residence":
                combined_data["property_details"] = json_data
                
                # Extract address
                if "address" in json_data:
                    addr = json_data["address"]
                    combined_data["address"] = {
                        "street": addr.get("streetAddress", addr.get("name", "")),
                        "locality": addr.get("addressLocality", ""),
                        "region": addr.get("addressRegion", "")
                    }
                
                # Extract floor size
                if "floorSize" in json_data:
                    floor_size = json_data["floorSize"]
                    combined_data["floor_size_m2"] = floor_size.get("value")
                
                # Extract amenities/features
                if "amenityFeature" in json_data:
                    combined_data["features"] = {}
                    for feature in json_data["amenityFeature"]:
                        name = feature.get("name", "")
                        value = feature.get("value", "")
                        combined_data["features"][name] = value
            
            elif json_type == "BreadcrumbList":
                combined_data["breadcrumb"] = [
                    item.get("name") for item in json_data.get("itemListElement", [])
                ]
        
        except Exception as e:
            if not quiet:
                print(f"  ⚠️  Error parsing JSON #{i}: {e}")
    
    # Also extract coordinates from HTML (not in JSON-LD)
    lat_elem = soup.find(attrs={'data-latitude': True})
    lng_elem = soup.find(attrs={'data-longitude': True})
    if lat_elem and lng_elem:
        combined_data["coordinates"] = {
            "latitude": float(lat_elem['data-latitude']),
            "longitude": float(lng_elem['data-longitude']),
            "location": {
                "type": "Point",
                "coordinates": [
                    float(lng_elem['data-longitude']),
                    float(lat_elem['data-latitude'])
                ]
            }
        }
    
    # Extract posting and update dates
    text = soup.get_text()
    
    # Pattern: "Aktualizovaný: 12. 10. 2025" and "1. publikácia: 18. 09. 2025"
    updated_match = re.search(r'Aktualizovaný:\s*(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})', text)
    published_match = re.search(r'publikácia:\s*(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})', text)
    
    if updated_match:
        date_str = updated_match.group(1).replace(' ', '')  # Remove spaces
        combined_data["date_updated"] = date_str
        # Try to parse to ISO format
        try:
            from datetime import datetime as dt
            parsed_date = dt.strptime(date_str, '%d.%m.%Y')
            combined_data["date_updated_iso"] = parsed_date.isoformat()
        except:
            pass
    
    if published_match:
        date_str = published_match.group(1).replace(' ', '')  # Remove spaces
        combined_data["date_published"] = date_str
        # Try to parse to ISO format
        try:
            from datetime import datetime as dt
            parsed_date = dt.strptime(date_str, '%d.%m.%Y')
            combined_data["date_published_iso"] = parsed_date.isoformat()
        except:
            pass
    
    # Extract "Základné informácie" (Basic Information)
    combined_data["basic_info"] = {}
    
    # Find the section with "Základné informácie"
    basic_info_section = soup.find(string=re.compile('Základné informácie', re.IGNORECASE))
    if basic_info_section:
        # Find the parent container
        parent = basic_info_section.find_parent()
        if parent:
            # Look for the next rows with info-title class
            info_rows = parent.find_next_siblings() or parent.find_parent().find_all('div', class_='row')
            
            for row in info_rows[:10]:  # Limit to first 10 rows to avoid going too far
                # Look for info-title (label) and its value
                title_elem = row.find('div', class_=re.compile('info-title'))
                if title_elem:
                    # Get the label text
                    label = title_elem.get_text(strip=True).rstrip(':').strip()
                    
                    # Find the corresponding value (next sibling)
                    value_elem = title_elem.find_next_sibling('div')
                    if value_elem:
                        value = value_elem.get_text(strip=True)
                        # Clean up the value (remove extra whitespace, convert &sup2; etc)
                        value = re.sub(r'\s+', ' ', value).strip()
                        combined_data["basic_info"][label] = value
    
    # Also try to extract from visible text patterns
    basic_info_patterns = {
        'Druh': r'Druh:\s*([^\n]+)',
        'Typ': r'Typ:\s*([^\n]+)',
        'Úžitková plocha': r'Úžitková plocha:\s*(\d+\s*m[²2])',
    }
    
    for key, pattern in basic_info_patterns.items():
        if key not in combined_data["basic_info"]:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                combined_data["basic_info"][key] = match.group(1).strip()
    
    # Save only the full combined data (not individual JSON-LD blocks)
    filename = f"{listing_id}_full.json"
    filepath = os.path.join(output_dir, filename)
    
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(combined_data, f, indent=2, ensure_ascii=False)
        # Ensure data is flushed from Python buffers and written to disk
        f.flush()
        try:
            # os.fsync may not be available on some platforms, guard it
            os.fsync(f.fileno())
        except Exception:
            pass

    if not quiet:
        print(f"\n💾 Saved complete data to: {filepath}")
    
    return combined_data


def main():
    """Example usage"""
    url = "https://www.reality.sk/byty/metropolitan-pekny-2i-byt-s-balkonom-a-parkovanim-ruzinov/Ju8zfXElPMp/"
    
    try:
        data = extract_json_from_url(url)
        
        print("\n" + "="*80)
        print("📊 EXTRACTED DATA SUMMARY:")
        print("="*80)
        print(f"Listing ID: {data.get('listing_id')}")
        print(f"Title: {data.get('title')}")
        print(f"Address: {data.get('address')}")
        print(f"Price: {data.get('price')}")
        print(f"Floor Size: {data.get('floor_size_m2')} m²")
        print(f"Coordinates: {data.get('coordinates', {}).get('latitude')}, {data.get('coordinates', {}).get('longitude')}")
        print(f"Date Published: {data.get('date_published', 'N/A')}")
        print(f"Date Updated: {data.get('date_updated', 'N/A')}")
        
        # Show basic info
        basic_info = data.get('basic_info', {})
        if basic_info:
            print(f"\nBasic Info:")
            for key, value in basic_info.items():
                print(f"  - {key}: {value}")
        
        print(f"\nFeatures: {len(data.get('features', {}))} properties")
        print(f"Images: {len(data.get('images', []))} images")
        print(f"JSON-LD blocks: {len(data.get('json_ld_data', []))}")
        print("="*80)
        
        print("\n✅ Extraction completed successfully!")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

