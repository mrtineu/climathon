"""
Reality.sk Real Estate Scraper
Scrapes a single real estate listing and stores it in MongoDB
"""

import requests
from bs4 import BeautifulSoup
from datetime import datetime
import re

try:
    from pymongo import MongoClient
except ImportError:
    MongoClient = None


class RealitySkScraper:
    def __init__(self, mongodb_uri="mongodb://localhost:27017/", db_name="bratislava_real_estate"):
        """Initialize scraper with MongoDB connection"""
        if MongoClient is None:
            raise ImportError("pymongo is not installed. Install it with: pip install pymongo")
        self.client = MongoClient(mongodb_uri)
        self.db = self.client[db_name]
        self.collection = self.db["properties"]
        
    def scrape_listing(self, url):
        """
        Scrape a single reality.sk listing
        
        Args:
            url: Full URL of the reality.sk listing
            
        Returns:
            dict: Parsed property data
        """
        print(f"Scraping: {url}")
        
        # Fetch the page
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        }
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Extract data
        property_data = {
            "url": url,
            "scraped_at": datetime.utcnow(),
        }
        
        # Extract listing ID from URL
        listing_id_match = re.search(r'/([A-Za-z0-9]+)/?$', url)
        if listing_id_match:
            property_data["listing_id"] = listing_id_match.group(1)
        
        # Extract title
        title_tag = soup.find('h1')
        if title_tag:
            property_data["title"] = title_tag.text.strip()
        
        # Extract price
        price_section = soup.find('div', string=re.compile('€/mesiac'))
        if not price_section:
            price_section = soup.find('div', class_=re.compile('price'))
        if price_section:
            price_text = price_section.text.strip()
            price_match = re.search(r'(\d+[\s\d]*)\s*€', price_text)
            if price_match:
                property_data["price_eur"] = int(price_match.group(1).replace(' ', ''))
                property_data["price_type"] = "monthly" if "mesiac" in price_text else "total"
        
        # Extract coordinates
        lat_elem = soup.find(attrs={'data-latitude': True})
        lng_elem = soup.find(attrs={'data-longitude': True})
        if lat_elem and lng_elem:
            property_data["location"] = {
                "type": "Point",
                "coordinates": [
                    float(lng_elem['data-longitude']),  # GeoJSON format: [longitude, latitude]
                    float(lat_elem['data-latitude'])
                ]
            }
            property_data["latitude"] = float(lat_elem['data-latitude'])
            property_data["longitude"] = float(lng_elem['data-longitude'])
        
        # Extract address/location
        location_tag = soup.find('a', href=re.compile('Bratislava'))
        if location_tag:
            property_data["address"] = location_tag.text.strip()
            
        # Extract characteristics (площадь, этажи, комнаты и т.д.)
        property_data["characteristics"] = {}
        
        # Find all characteristic rows
        char_rows = soup.find_all('div', class_=re.compile('row'))
        for row in char_rows:
            label = row.find('dt') or row.find('div', class_=re.compile('label'))
            value = row.find('dd') or row.find('div', class_=re.compile('value'))
            if label and value:
                key = label.text.strip().rstrip(':')
                val = value.text.strip()
                property_data["characteristics"][key] = val
        
        # Try alternative method - look for specific fields
        fields_map = {
            'Úžitková plocha': 'usable_area_m2',
            'Podlažie': 'floor',
            'Počet nadzemných podlaží': 'total_floors',
            'Počet izieb / miestností': 'rooms',
            'Rok výstavby': 'year_built',
            'Energie': 'energy_cost',
            'Stav nehnuteľnosti': 'condition',
            'Vlastníctvo': 'ownership'
        }
        
        for slovak_label, eng_key in fields_map.items():
            element = soup.find(string=re.compile(slovak_label))
            if element:
                parent = element.find_parent()
                if parent:
                    # Try to find the value in the next sibling or parent's next sibling
                    value_elem = parent.find_next_sibling() or parent.find_next()
                    if value_elem:
                        value = value_elem.text.strip()
                        property_data[eng_key] = value
                        
                        # Parse area to number
                        if 'area' in eng_key:
                            area_match = re.search(r'(\d+)', value)
                            if area_match:
                                property_data[eng_key + '_numeric'] = int(area_match.group(1))
        
        # Extract description
        desc_section = soup.find('div', class_=re.compile('info|description'))
        if desc_section:
            property_data["description"] = desc_section.get_text(strip=True, separator=' ')
        
        # Extract property type
        breadcrumb = soup.find('ol', class_=re.compile('breadcrumb'))
        if breadcrumb:
            crumbs = [item.text.strip() for item in breadcrumb.find_all('a')]
            property_data["breadcrumb"] = crumbs
            if len(crumbs) > 1:
                property_data["property_type"] = crumbs[1] if len(crumbs) > 1 else None
        
        # Extract images
        img_tags = soup.find_all('img', src=re.compile('reality\.sk|cdn'))
        property_data["images"] = [img['src'] for img in img_tags if 'src' in img.attrs][:10]
        
        # Extract contact info
        contact_section = soup.find('div', class_=re.compile('contact'))
        if contact_section:
            property_data["contact"] = {}
            company = contact_section.find('h4') or contact_section.find(class_=re.compile('company'))
            if company:
                property_data["contact"]["company"] = company.text.strip()
        
        return property_data
    
    def save_to_db(self, property_data):
        """
        Save property data to MongoDB
        Uses listing_id as unique identifier
        """
        listing_id = property_data.get('listing_id')
        
        if listing_id:
            # Upsert: update if exists, insert if not
            result = self.collection.update_one(
                {"listing_id": listing_id},
                {"$set": property_data},
                upsert=True
            )
            
            if result.upserted_id:
                print(f"✓ Inserted new property: {listing_id}")
            else:
                print(f"✓ Updated existing property: {listing_id}")
        else:
            # No listing_id, just insert
            result = self.collection.insert_one(property_data)
            print(f"✓ Inserted property with ID: {result.inserted_id}")
        
        return property_data
    
    def create_indexes(self):
        """Create useful indexes for the collection"""
        self.collection.create_index("listing_id", unique=True)
        self.collection.create_index([("location", "2dsphere")])  # Geospatial index
        self.collection.create_index("price_eur")
        self.collection.create_index("scraped_at")
        print("✓ Created database indexes")
    
    def close(self):
        """Close MongoDB connection"""
        self.client.close()


def main(save_to_file=True, output_dir="data"):
    """Example usage"""
    # Example listing URL
    url = "https://www.reality.sk/byty/metropolitan-pekny-2i-byt-s-balkonom-a-parkovanim-ruzinov/Ju8zfXElPMp/"
    
    try:
        # Scrape the listing
        import requests
        from bs4 import BeautifulSoup
        from datetime import datetime
        import json
        import os
        
        print(f"🔍 Scraping: {url}\n")
        
        # Fetch the page
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36'
        }
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Extract data
        property_data = {
            "url": url,
            "scraped_at": datetime.utcnow().isoformat() + "Z",
        }
        
        # Extract listing ID from URL
        listing_id_match = re.search(r'/([A-Za-z0-9]+)/?$', url)
        if listing_id_match:
            property_data["listing_id"] = listing_id_match.group(1)
        
        # Extract title
        title_tag = soup.find('h1')
        if title_tag:
            property_data["title"] = title_tag.text.strip()
        
        # Extract price
        price_section = soup.find(string=re.compile('€/mesiac'))
        if price_section:
            parent = price_section.find_parent()
            if parent:
                price_text = parent.text.strip()
                price_match = re.search(r'(\d+[\s\d]*)\s*€', price_text)
                if price_match:
                    property_data["price_eur"] = int(price_match.group(1).replace(' ', ''))
                    property_data["price_type"] = "monthly" if "mesiac" in price_text else "total"
        
        # Extract coordinates
        lat_elem = soup.find(attrs={'data-latitude': True})
        lng_elem = soup.find(attrs={'data-longitude': True})
        if lat_elem and lng_elem:
            property_data["location"] = {
                "type": "Point",
                "coordinates": [
                    float(lng_elem['data-longitude']),  # GeoJSON format: [longitude, latitude]
                    float(lat_elem['data-latitude'])
                ]
            }
            property_data["latitude"] = float(lat_elem['data-latitude'])
            property_data["longitude"] = float(lng_elem['data-longitude'])
        
        # Extract address/location
        location_tag = soup.find(string=re.compile('Jégeho|Bratislava'))
        if location_tag:
            parent = location_tag.find_parent('a')
            if parent:
                property_data["address"] = parent.text.strip()
        
        # Extract characteristics
        property_data["characteristics"] = {}
        
        # Try to find characteristic rows
        text = soup.get_text()
        
        # Parse specific fields
        fields_patterns = {
            'usable_area_m2': r'Úžitková plocha[:\s]*(\d+\s*m²)',
            'floor': r'Podlažie[:\s]*(\d+)',
            'total_floors': r'Počet nadzemných podlaží[:\s]*(\d+)',
            'rooms': r'Počet izieb[^\d]*(\d+)',
            'year_built': r'Rok výstavby[:\s]*(\d{4})',
            'energy_cost': r'Energie[:\s]*(\d+\s*€)',
            'balcony_area': r'balkón[^\d]*(\d+\s*m²)',
        }
        
        for field, pattern in fields_patterns.items():
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                property_data[field] = match.group(1).strip()
        
        # Parse condition/state
        condition_match = re.search(r'Stav nehnuteľnosti[:\s]*([\w\s]+?)(?:\n|Vlastníctvo)', text)
        if condition_match:
            property_data["condition"] = condition_match.group(1).strip()
        
        # Extract description
        desc_patterns = [
            r'METROPOLITAN.*?(?=Charakteristika|Prečítať)',
            r'Info\s+(.*?)(?=Charakteristika|Prečítať)',
        ]
        for pattern in desc_patterns:
            desc_match = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
            if desc_match:
                desc = desc_match.group(0 if 'METROPOLITAN' in pattern else 1).strip()
                # Clean up the description
                desc = re.sub(r'\s+', ' ', desc)
                if len(desc) > 50:
                    property_data["description"] = desc[:500]
                    break
        
        # Extract property type
        if '2 izbový' in text or '2i' in text:
            property_data["property_type"] = "2-izbový byt"
        
        # Extract images
        img_tags = soup.find_all('img')
        images = []
        for img in img_tags:
            if 'src' in img.attrs:
                src = img['src']
                if 'cdn' in src or 'reality' in src:
                    if not any(x in src for x in ['logo', 'icon', 'avatar']):
                        images.append(src)
        property_data["images"] = images[:10]
        
        # Extract contact info
        property_data["contact"] = {}
        company_match = re.search(r'(Metropolitan Estates|METROPOLITAN)', text)
        if company_match:
            property_data["contact"]["company"] = company_match.group(1)
        
        # Print JSON output
        print("="*80)
        print("📄 EXTRACTED JSON DATA:")
        print("="*80)
        print(json.dumps(property_data, indent=2, ensure_ascii=False))
        print("="*80)
        
        if save_to_file:
            # Create output directory if it doesn't exist
            os.makedirs(output_dir, exist_ok=True)
            
            # Generate filename from listing_id
            listing_id = property_data.get('listing_id', 'unknown')
            filename = f"{listing_id}.json"
            filepath = os.path.join(output_dir, filename)
            
            # Save to JSON file
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(property_data, f, indent=2, ensure_ascii=False)
            
            print(f"\n💾 Saved to file: {filepath}")
        
        print("\n✅ Scraping completed successfully!")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()

