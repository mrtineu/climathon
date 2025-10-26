"""
Generate an interactive geological map of Bratislava real estate
Uses OpenStreetMap background and visualizes properties by price per m²
"""

import json
import os
import re
import folium
from folium.plugins import HeatMap
import numpy as np
from datetime import datetime


def extract_construction_year(data):
    """
    Extract construction year from property data (use lowest year found)
    
    Args:
        data: Property data dictionary
        
    Returns:
        int: Construction year or None
    """
    years = []
    
    # Check features
    features = data.get('features', {})
    if 'Rok výstavby' in features:
        try:
            match = re.search(r'\d{4}', str(features['Rok výstavby']))
            if match:
                year = int(match.group())
                years.append(year)
        except Exception:
            pass
    
    if 'Rok kolaudácie' in features:
        try:
            match = re.search(r'\d{4}', str(features['Rok kolaudácie']))
            if match:
                year = int(match.group())
                years.append(year)
        except Exception:
            pass
    
    # Check year_built field
    if 'year_built' in data:
        try:
            match = re.search(r'\d{4}', str(data['year_built']))
            if match:
                year = int(match.group())
                years.append(year)
        except Exception:
            pass
    
    # Check property_details amenityFeature
    property_details = data.get('property_details', {})
    if 'amenityFeature' in property_details:
        for feature in property_details['amenityFeature']:
            if isinstance(feature, dict):
                feature_name = feature.get('name', '')
                feature_value = feature.get('value', '')
                if 'Rok výstavby' in feature_name or 'Rok kolaudácie' in feature_name:
                    try:
                        match = re.search(r'\d{4}', str(feature_value))
                        if match:
                            year = int(match.group())
                            years.append(year)
                    except Exception:
                        pass
    
    # Last resort: check Product description in json_ld_data
    if not years:
        json_ld_data = data.get('json_ld_data', [])
        for item in json_ld_data:
            if isinstance(item, dict) and item.get('@type') == 'Product':
                description = item.get('description', '')
                if description:
                    # Find all 4-digit numbers that could be years
                    year_matches = re.findall(r'\b(19[2-9]\d|20[0-2]\d)\b', description)
                    for year_str in year_matches:
                        year = int(year_str)
                        if 1920 <= year <= 2030:
                            years.append(year)
    
    # Return the lowest (oldest) year found
    if years:
        # Filter out unrealistic years
        valid_years = [y for y in years if 1920 <= y <= 2030]
        return min(valid_years) if valid_years else None
    
    return None


def load_all_listings(data_dir="data"):
    """
    Load all listing JSON files from the data directory
    
    Args:
        data_dir: Directory containing JSON files
        
    Returns:
        list: List of property data dictionaries
    """
    listings = []
    
    json_files = [f for f in os.listdir(data_dir) 
                  if f.endswith('_full.json') and f != 'listing_urls.json']
    
    print(f"📂 Loading {len(json_files)} listings from {data_dir}/")
    
    for filename in json_files:
        try:
            filepath = os.path.join(data_dir, filename)
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                
                # Extract relevant data
                coords = data.get('coordinates', {})
                price_info = data.get('price', {})
                basic_info = data.get('basic_info', {})
                
                # Only include if we have coordinates and price
                if coords.get('latitude') and coords.get('longitude'):
                    try:
                        price = float(price_info.get('value', 0))
                        floor_size = data.get('floor_size_m2', 0)
                        
                        # Calculate price per m²
                        if floor_size and floor_size > 0 and price > 0:
                            price_per_m2 = price / floor_size
                        else:
                            price_per_m2 = 0
                        
                        # Only include sales (Predaj), not rentals (Prenájom)
                        transaction_type = basic_info.get('Typ', 'Unknown')
                        
                        if transaction_type != 'Predaj':
                            continue
                        
                        # Filter by property type - only residential properties
                        property_type = basic_info.get('Druh', '').lower()
                        
                        # Must include one of these (case insensitive)
                        include_keywords = ['byt', 'dom', 'garsónka']
                        # Must NOT include any of these
                        exclude_keywords = ['pozemok', 'pôda', 'záhrada', 'zóna', 'objekt']
                        
                        # Check if property type includes required keywords
                        has_include = any(keyword in property_type for keyword in include_keywords)
                        has_exclude = any(keyword in property_type for keyword in exclude_keywords)
                        
                        if not has_include or has_exclude:
                            continue
                        
                        # Extract construction year
                        construction_year = extract_construction_year(data)
                        
                        listing = {
                            'listing_id': data.get('listing_id'),
                            'title': data.get('title', 'N/A'),
                            'latitude': coords['latitude'],
                            'longitude': coords['longitude'],
                            'price': price,
                            'floor_size': floor_size,
                            'price_per_m2': price_per_m2,
                            'property_type': basic_info.get('Druh', 'Unknown'),
                            'transaction_type': transaction_type,
                            'address': data.get('address', {}),
                            'url': data.get('url', ''),
                            'construction_year': construction_year
                        }
                        
                        listings.append(listing)
                    except (ValueError, TypeError):
                        continue
                        
        except Exception as e:
            print(f"  ⚠️  Error loading {filename}: {e}")
            continue
    
    print(f"✓ Loaded {len(listings)} residential sale listings (apartments, houses, studios only)")
    
    return listings


def get_color_for_price(price_per_m2, min_price=2000, max_price=6000):
    """
    Get color based on price per m² using gradient from green (cheap) to red (expensive)
    Fixed scale: 2000 EUR/m² (green) to 6000 EUR/m² (red)
    
    Args:
        price_per_m2: Price per square meter
        min_price: Minimum price for scale (default: 2000)
        max_price: Maximum price for scale (default: 6000)
        
    Returns:
        str: HTML color code
    """
    if price_per_m2 == 0:
        return '#gray'
    
    # Clamp values to the fixed range
    clamped_price = max(min_price, min(price_per_m2, max_price))
    
    # Normalize to 0-1
    normalized = (clamped_price - min_price) / (max_price - min_price) if max_price > min_price else 0.5
    
    # Color gradient: green -> yellow -> orange -> red
    if normalized < 0.33:
        # Green to Yellow
        r = int(255 * (normalized / 0.33))
        g = 255
        b = 0
    elif normalized < 0.66:
        # Yellow to Orange
        r = 255
        g = int(255 * (1 - (normalized - 0.33) / 0.33))
        b = 0
    else:
        # Orange to Red
        r = 255
        g = int(100 * (1 - (normalized - 0.66) / 0.34))
        b = 0
    
    return f'#{r:02x}{g:02x}{b:02x}'


def get_color_for_age(year, min_year=1970, max_year=None):
    """
    Get color based on construction year: green (new) to red (old)
    Fixed scale: 1970 (old/red) to current year (new/green)
    
    Args:
        year: Construction year
        min_year: Oldest year for scale (default: 1970)
        max_year: Newest year for scale (default: current year)
        
    Returns:
        str: HTML color code or None if year is None
    """
    if year is None:
        return None  # Return None instead of gray
    
    # Use current year if not specified
    if max_year is None:
        max_year = datetime.now().year
    
    # Clamp values to the range
    clamped_year = max(min_year, min(year, max_year))
    
    # Normalize to 0-1 (0 = old, 1 = new)
    normalized = (clamped_year - min_year) / (max_year - min_year) if max_year > min_year else 0.5
    
    # Color gradient: Azure (new) -> Mid-blue -> Deep blue (old)
    # Invert normalized so 1 = new, 0 = old
    # We want: new (1) = azure, old (0) = deep blue
    
    # Azure (light blue): RGB(0, 191, 255) - for new buildings
    # Mid blue: RGB(0, 100, 200) - for average
    # Deep blue: RGB(0, 0, 139) - for old buildings
    
    if normalized > 0.5:
        # New to Average: Azure to Mid-blue
        # normalized: 0.5-1.0 maps to mid-blue to azure
        t = (normalized - 0.5) * 2  # 0 to 1
        r = int(0 * (1-t) + 0 * t)
        g = int(100 * (1-t) + 191 * t)
        b = int(200 * (1-t) + 255 * t)
    else:
        # Old to Average: Deep blue to Mid-blue
        # normalized: 0-0.5 maps to deep blue to mid-blue
        t = normalized * 2  # 0 to 1
        r = 0
        g = int(0 * (1-t) + 100 * t)
        b = int(139 * (1-t) + 200 * t)
    
    return f'#{r:02x}{g:02x}{b:02x}'


def create_map(listings, output_file="bratislava_real_estate_map.html"):
    """
    Create an interactive map with property markers
    
    Args:
        listings: List of property data
        output_file: Output HTML file name
    """
    if not listings:
        print("❌ No listings to map!")
        return
    
    # Calculate center of Bratislava (average of all coordinates)
    center_lat = sum(l['latitude'] for l in listings) / len(listings)
    center_lon = sum(l['longitude'] for l in listings) / len(listings)
    
    # Create base map
    print(f"\n🗺️  Creating map centered at: {center_lat:.4f}, {center_lon:.4f}")
    m = folium.Map(
        location=[center_lat, center_lon],
        zoom_start=12,
        tiles='OpenStreetMap'
    )
    
    # Get price range for coloring (fixed scale: 2000-6000)
    min_price = 2000
    max_price = 6000
    
    valid_prices = [l['price_per_m2'] for l in listings if l['price_per_m2'] > 0]
    
    if valid_prices:
        actual_min = min(valid_prices)
        actual_max = max(valid_prices)
        avg_price = sum(valid_prices) / len(valid_prices)
        
        print(f"💰 Actual price range: {actual_min:.0f} - {actual_max:.0f} EUR/m²")
        print(f"📊 Average: {avg_price:.0f} EUR/m²")
        print(f"🎨 Color scale fixed: {min_price:.0f} - {max_price:.0f} EUR/m²")
    else:
        avg_price = 4000
    
    # Create two feature groups for different visualizations
    price_layer = folium.FeatureGroup(name='Price per m² View', show=True)
    age_layer = folium.FeatureGroup(name='Building Age View', show=False)
    
    # Get year range for age coloring (fixed scale: 1970 to current year)
    min_year_scale = 1970
    max_year_scale = datetime.now().year
    
    years_with_data = [l['construction_year'] for l in listings if l['construction_year']]
    if years_with_data:
        actual_min_year = min(years_with_data)
        actual_max_year = max(years_with_data)
        print(f"📅 Actual construction year range: {actual_min_year} - {actual_max_year}")
        print(f"📊 Properties with year data: {len(years_with_data)}/{len(listings)}")
        print(f"🎨 Age color scale fixed: {min_year_scale} - {max_year_scale}")
    
    # Add circles for each property
    print(f"\n📍 Adding {len(listings)} property markers (2 layers)...")
    
    for listing in listings:
        if listing['price_per_m2'] > 0:
            # Determine circle size based on floor area
            radius = np.sqrt(listing['floor_size']) * 2  # Scale radius by sqrt of area
            
            # PRICE VIEW - Get color based on price per m²
            color_price = get_color_for_price(listing['price_per_m2'])
            
            # AGE VIEW - Get color based on construction year
            color_age = get_color_for_age(listing['construction_year'], min_year_scale, max_year_scale)
            
            # Create popup with property details (including year if available)
            year_info = f"<b>Built:</b> {listing['construction_year']}<br>" if listing['construction_year'] else ""
            
            popup_html = f"""
            <div style="width: 300px;">
                <h4>{listing['title'][:50]}...</h4>
                <b>Price:</b> {listing['price']:,.0f} EUR<br>
                <b>Size:</b> {listing['floor_size']:.1f} m²<br>
                <b>Price/m²:</b> {listing['price_per_m2']:,.0f} EUR/m²<br>
                {year_info}
                <b>Type:</b> {listing['property_type']}<br>
                <b>Location:</b> {listing['address'].get('locality', 'N/A')}<br>
                <a href="{listing['url']}" target="_blank">View listing</a>
            </div>
            """
            
            # Add circle marker to PRICE layer
            folium.CircleMarker(
                location=[listing['latitude'], listing['longitude']],
                radius=radius,
                popup=folium.Popup(popup_html, max_width=300),
                color=color_price,
                fill=True,
                fillColor=color_price,
                fillOpacity=0.6,
                weight=2
            ).add_to(price_layer)
            
            # Add circle marker to AGE layer (only if construction year is known)
            if color_age is not None:
                folium.CircleMarker(
                    location=[listing['latitude'], listing['longitude']],
                    radius=radius,
                    popup=folium.Popup(popup_html, max_width=300),
                    color=color_age,
                    fill=True,
                    fillColor=color_age,
                    fillOpacity=0.6,
                    weight=2
                ).add_to(age_layer)
    
    # Add feature groups to map
    price_layer.add_to(m)
    age_layer.add_to(m)
    
    # Add dual legend (both price and age scales)
    mid_price = (min_price + max_price) / 2
    mid_year = (min_year_scale + max_year_scale) // 2
    
    legend_html = f'''
    <div style="position: fixed; 
                bottom: 50px; right: 50px; width: 220px; height: auto; 
                background-color: white; border:2px solid grey; z-index:9999; 
                font-size:13px; padding: 10px">
        
        <!-- Price Legend -->
        <div id="price-legend">
            <h4 style="margin-top:0; margin-bottom: 8px;">💰 Price per m²</h4>
            <div style="display: flex; align-items: center;">
                <div style="background: linear-gradient(to top, #00ff00, #ffff00, #ff6600, #ff0000); 
                            height: 90px; width: 25px; margin-right: 10px;">
                </div>
                <div>
                    <div style="margin-bottom: 16px;">≥ {max_price:.0f}</div>
                    <div style="margin-bottom: 16px;">{mid_price:.0f}</div>
                    <div>≤ {min_price:.0f}</div>
                </div>
            </div>
        </div>
        
        <hr style="margin: 15px 0;">
        
        <!-- Age Legend -->
        <div id="age-legend">
            <h4 style="margin-top:0; margin-bottom: 8px;">📅 Building Age</h4>
            <div style="display: flex; align-items: center;">
                <div style="background: linear-gradient(to top, #00008B, #0064C8, #00BFFF); 
                            height: 90px; width: 25px; margin-right: 10px;">
                </div>
                <div>
                    <div style="margin-bottom: 16px; color: #00BFFF;">{max_year_scale}</div>
                    <div style="margin-bottom: 16px; color: #0064C8;">{mid_year}</div>
                    <div style="color: #00008B;">≤ {min_year_scale}</div>
                </div>
            </div>
            <div style="font-size: 11px; color: #666; margin-top: 5px;">
                Azure = new, Deep blue = old<br>
                Properties without year data<br>are not shown
            </div>
        </div>
        
        <div style="margin-top: 12px; font-size: 11px; color: #666;">
            Circle size = floor area<br>
            Toggle layers in top-right corner
        </div>
    </div>
    '''
    m.get_root().html.add_child(folium.Element(legend_html))
    
    # Add heat map layer (optional, can be toggled) using fixed scale
    heat_data = [[l['latitude'], l['longitude'], 
                  min(1.0, max(0.0, (l['price_per_m2'] - min_price) / (max_price - min_price)))] 
                 for l in listings if l['price_per_m2'] > 0]
    
    HeatMap(
        heat_data,
        name='Heat Map (Price)',
        min_opacity=0.3,
        radius=15,
        blur=20,
        show=False  # Hidden by default
    ).add_to(m)
    
    # Add layer control to toggle between visualizations
    folium.LayerControl(
        position='topright',
        collapsed=False
    ).add_to(m)
    
    # Save map
    m.save(output_file)
    print(f"\n✅ Map saved to: {output_file}")
    print(f"📂 Open this file in your browser to view the interactive map!")
    
    return m


def generate_statistics(listings):
    """
    Generate statistics about the listings
    
    Args:
        listings: List of property data
    """
    print("\n" + "="*80)
    print("📊 REAL ESTATE STATISTICS")
    print("="*80)
    
    valid_prices = [l['price_per_m2'] for l in listings if l['price_per_m2'] > 0]
    
    if valid_prices:
        print(f"\n💰 Price per m² Statistics:")
        print(f"  Count: {len(valid_prices)} properties")
        print(f"  Min: {min(valid_prices):,.0f} EUR/m²")
        print(f"  Max: {max(valid_prices):,.0f} EUR/m²")
        print(f"  Average: {sum(valid_prices)/len(valid_prices):,.0f} EUR/m²")
        print(f"  Median: {sorted(valid_prices)[len(valid_prices)//2]:,.0f} EUR/m²")
    
    # Group by location
    from collections import Counter
    locations = Counter(l['address'].get('locality', 'Unknown') for l in listings)
    
    print(f"\n📍 Properties by Location:")
    for loc, count in locations.most_common(10):
        avg_price = np.mean([l['price_per_m2'] for l in listings 
                            if l['address'].get('locality') == loc and l['price_per_m2'] > 0])
        print(f"  {loc}: {count} properties (avg {avg_price:,.0f} EUR/m²)")
    
    # Group by property type
    property_types = Counter(l['property_type'] for l in listings)
    
    print(f"\n🏠 Properties by Type:")
    for ptype, count in property_types.most_common():
        avg_price = np.mean([l['price_per_m2'] for l in listings 
                            if l['property_type'] == ptype and l['price_per_m2'] > 0])
        if not np.isnan(avg_price):
            print(f"  {ptype}: {count} properties (avg {avg_price:,.0f} EUR/m²)")
    
    # Year statistics
    years = [l['construction_year'] for l in listings if l['construction_year']]
    if years:
        print(f"\n📅 Construction Year Statistics:")
        print(f"  Properties with year data: {len(years)}/{len(listings)} ({len(years)/len(listings)*100:.1f}%)")
        print(f"  Oldest: {min(years)}")
        print(f"  Newest: {max(years)}")
        print(f"  Average: {sum(years)/len(years):.0f}")
        
        # Count by decade
        from collections import Counter
        decades = Counter((y // 10) * 10 for y in years)
        print(f"\n  By Decade (top 5):")
        for decade, count in decades.most_common(5):
            print(f"    {decade}s: {count} properties")
    
    print("="*80)


def main():
    """Main function"""
    print("="*80)
    print("🗺️  BRATISLAVA REAL ESTATE MAP GENERATOR")
    print("="*80)
    
    # Load data
    data_dir = "data"
    listings = load_all_listings(data_dir)
    
    if not listings:
        print("❌ No valid listings found!")
        return
    
    # Generate statistics
    generate_statistics(listings)
    
    # Create map
    output_file = "bratislava_real_estate_map.html"
    create_map(listings, output_file)
    
    print("\n✅ Done!")
    print(f"🌐 Open '{output_file}' in your browser to view the map")


if __name__ == "__main__":
    main()

