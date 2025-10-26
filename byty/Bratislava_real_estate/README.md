# Bratislava Real Estate Scraper

A Python-based web scraper for reality.sk real estate listings with MongoDB storage.

## Features

- ✅ Scrapes individual reality.sk listings
- ✅ Extracts key data: price, location, coordinates, characteristics
- ✅ Stores data in MongoDB (NoSQL)
- ✅ GeoJSON support for location-based queries
- ✅ Automatic deduplication using listing IDs

## Requirements

- Python 3.8+
- MongoDB (running locally or remote)

## Installation

1. **Install Python dependencies:**
```bash
pip install -r requirements.txt
```

2. **Install and start MongoDB:**

**macOS (using Homebrew):**
```bash
brew tap mongodb/brew
brew install mongodb-community
brew services start mongodb-community
```

**Ubuntu/Debian:**
```bash
sudo apt-get install mongodb
sudo systemctl start mongodb
```

**Windows:**
Download from https://www.mongodb.com/try/download/community

**Docker:**
```bash
docker run -d -p 27017:27017 --name mongodb mongo:latest
```

## Usage

### Basic Usage

Run the scraper with the example listing:

```bash
python scraper.py
```

### Scrape a Different Listing

Edit `scraper.py` and change the URL in the `main()` function:

```python
url = "https://www.reality.sk/byty/your-listing-url-here/ListingId/"
```

### Use as a Module

```python
from scraper import RealitySkScraper

# Initialize
scraper = RealitySkScraper()

# Scrape a listing
data = scraper.scrape_listing("https://www.reality.sk/...")

# Save to database
scraper.save_to_db(data)

# Close connection
scraper.close()
```

## Database Structure

See `database_schema.md` for detailed schema documentation.

**Database:** `bratislava_real_estate`  
**Collection:** `properties`

Each document represents one real estate listing with:
- Basic info (title, price, address)
- Geographic coordinates (with GeoJSON for geospatial queries)
- Property characteristics (area, rooms, floor, etc.)
- Images and contact information
- Scraping metadata

## Example Queries

### Using MongoDB Shell

```bash
# Connect to MongoDB
mongosh

# Use the database
use bratislava_real_estate

# Find all properties
db.properties.find()

# Find properties under 700€/month
db.properties.find({ price_eur: { $lt: 700 }, price_type: "monthly" })

# Find properties within 2km of a point
db.properties.find({
  location: {
    $near: {
      $geometry: { type: "Point", coordinates: [17.1361617, 48.1563468] },
      $maxDistance: 2000
    }
  }
})
```

### Using Python (PyMongo)

```python
from pymongo import MongoClient

client = MongoClient("mongodb://localhost:27017/")
db = client["bratislava_real_estate"]
properties = db["properties"]

# Find cheap apartments
cheap = properties.find({"price_eur": {"$lt": 700}})

# Find 2-room apartments
two_rooms = properties.find({"rooms": "2"})

# Find properties near coordinates
nearby = properties.find({
    "location": {
        "$near": {
            "$geometry": {
                "type": "Point",
                "coordinates": [17.1361617, 48.1563468]
            },
            "$maxDistance": 2000
        }
    }
})
```

## Configuration

### Custom MongoDB Connection

```python
scraper = RealitySkScraper(
    mongodb_uri="mongodb://username:password@host:port/",
    db_name="my_database"
)
```

## Project Structure

```
Bratislava_real_estate/
├── scraper.py           # Main scraper script
├── requirements.txt     # Python dependencies
├── database_schema.md   # MongoDB schema documentation
├── README.md           # This file
└── LICENSE
```

## Next Steps

To scale this to multiple listings:

1. **Search page scraper** - Extract listing URLs from search results
2. **Batch processing** - Loop through multiple URLs
3. **Error handling** - Handle missing fields, blocked requests
4. **Rate limiting** - Add delays to avoid being blocked
5. **Scheduling** - Run daily/weekly with cron or Celery

## License

See LICENSE file.

## Notes

- Respect reality.sk's robots.txt and terms of service
- Add delays between requests when scraping multiple pages
- The scraper extracts publicly available data only

