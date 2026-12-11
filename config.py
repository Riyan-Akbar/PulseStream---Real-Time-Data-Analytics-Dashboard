"""Central configuration for PulseStream.

Everything that a student might want to tweak lives here: file paths,
default generator/refresh settings, the product catalogue, cities, etc.
"""

import os
from pathlib import Path

# ----------------------------------------------------------------------------
# General
# ----------------------------------------------------------------------------
APP_TITLE = "PulseStream"
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "pulsestream.db"
DB_TIMEOUT_SECONDS = 10  # how long SQLite waits if the DB is briefly locked

# ----------------------------------------------------------------------------
# Event generator defaults (can be changed from the dashboard)
# ----------------------------------------------------------------------------
AUTO_START_GENERATOR = True      # start generating as soon as the app starts
DEFAULT_GEN_INTERVAL = 1.0       # seconds between batches
GEN_INTERVAL_RANGE = (0.5, 5.0)
DEFAULT_BATCH_SIZE = 5           # events per batch in normal mode
BATCH_SIZE_RANGE = (1, 20)

# Sale burst: batch size is multiplied by "intensity" for "duration" seconds
DEFAULT_BURST_INTENSITY = 10
BURST_INTENSITY_RANGE = (2, 50)
DEFAULT_BURST_DURATION = 15      # seconds
BURST_DURATION_RANGE = (5, 120)

USER_POOL_SIZE = 300             # number of synthetic users

# ----------------------------------------------------------------------------
# Dashboard refresh (this is only how often the screen is redrawn,
# it does NOT change how many events are generated)
# ----------------------------------------------------------------------------
DEFAULT_REFRESH_SECONDS = 2.0
REFRESH_RANGE = (1.0, 10.0)

# window name -> (window length in seconds, bucket size in seconds)
TIME_WINDOWS = {
    "60 seconds": (60, 1),
    "1 hour": (3600, 60),
    "5 hours": (18000, 300),
}

RECENT_EVENTS_LIMIT = 20
PURCHASE_STREAM_LIMIT = 10
EXPORT_ROW_LIMIT = 50000         # max rows in the raw-events CSV export

# ----------------------------------------------------------------------------
# Authentication (single admin account)
# ----------------------------------------------------------------------------
# These defaults are used ONLY the first time the app creates the database.
# The password is stored as a PBKDF2 hash, never as plain text.
# Change the password from the dashboard after your first login.
DEFAULT_ADMIN_USERNAME = os.environ.get("PULSESTREAM_ADMIN_USER", "admin")
DEFAULT_ADMIN_PASSWORD = os.environ.get("PULSESTREAM_ADMIN_PASSWORD", "Admin@123")
MIN_PASSWORD_LENGTH = 8
PBKDF2_ITERATIONS = 200_000

# ----------------------------------------------------------------------------
# Synthetic data catalogue
# ----------------------------------------------------------------------------
EVENT_TYPES = ["view", "add_to_cart", "purchase", "return"]
# Relative probability of each event type (returns also need an earlier purchase)
EVENT_WEIGHTS = [76, 14, 9, 1]

DEVICES = ["Android", "iOS", "Desktop", "Tablet"]
DEVICE_WEIGHTS = [45, 25, 22, 8]

# (city, state, relative traffic weight)
CITIES = [
    ("Mumbai", "Maharashtra", 14), ("Delhi", "Delhi", 14),
    ("Bengaluru", "Karnataka", 13), ("Hyderabad", "Telangana", 9),
    ("Chennai", "Tamil Nadu", 8), ("Kolkata", "West Bengal", 8),
    ("Pune", "Maharashtra", 7), ("Ahmedabad", "Gujarat", 6),
    ("Jaipur", "Rajasthan", 4), ("Lucknow", "Uttar Pradesh", 4),
    ("Surat", "Gujarat", 3), ("Kochi", "Kerala", 3),
    ("Chandigarh", "Chandigarh", 3), ("Indore", "Madhya Pradesh", 3),
    ("Bhopal", "Madhya Pradesh", 2), ("Patna", "Bihar", 2),
    ("Guwahati", "Assam", 2), ("Nagpur", "Maharashtra", 2),
    ("Coimbatore", "Tamil Nadu", 2), ("Bhubaneswar", "Odisha", 2),
]

# (product_id, product name, category, unit price in INR)
PRODUCTS = [
    # Electronics
    ("P001", "Wireless Earbuds", "Electronics", 2499),
    ("P002", "5G Smartphone 128GB", "Electronics", 17999),
    ("P003", "Bluetooth Speaker", "Electronics", 1999),
    ("P004", "Smart Watch", "Electronics", 3499),
    ("P005", "Power Bank 20000mAh", "Electronics", 1799),
    ("P006", "4K Action Camera", "Electronics", 6999),
    # Fashion
    ("P007", "Men's Cotton Shirt", "Fashion", 899),
    ("P008", "Women's Cotton Kurti", "Fashion", 1199),
    ("P009", "Running Shoes", "Fashion", 2799),
    ("P010", "Denim Jeans", "Fashion", 1599),
    ("P011", "Leather Wallet", "Fashion", 699),
    ("P012", "Banarasi Silk Saree", "Fashion", 5499),
    # Home & Kitchen
    ("P013", "Non-stick Cookware Set", "Home & Kitchen", 2299),
    ("P014", "Mixer Grinder", "Home & Kitchen", 3299),
    ("P015", "Cotton Bedsheet Set", "Home & Kitchen", 1299),
    ("P016", "LED Table Lamp", "Home & Kitchen", 849),
    ("P017", "Air Fryer", "Home & Kitchen", 5999),
    ("P018", "Steel Water Bottle", "Home & Kitchen", 499),
    # Beauty
    ("P019", "Vitamin C Face Serum", "Beauty", 749),
    ("P020", "Herbal Shampoo", "Beauty", 349),
    ("P021", "Matte Lipstick", "Beauty", 599),
    ("P022", "Sunscreen SPF 50", "Beauty", 449),
    ("P023", "Eau de Parfum", "Beauty", 1499),
    ("P024", "Beard Trimmer", "Beauty", 1299),
    # Books
    ("P025", "Python Programming Guide", "Books", 599),
    ("P026", "Data Science Handbook", "Books", 899),
    ("P027", "Indian History Collection", "Books", 499),
    ("P028", "Fiction Bestseller", "Books", 349),
    ("P029", "Children's Story Collection", "Books", 299),
    ("P030", "Competitive Exam Guide", "Books", 1099),
    # Sports & Fitness
    ("P031", "Yoga Mat", "Sports & Fitness", 799),
    ("P032", "Cricket Bat", "Sports & Fitness", 2499),
    ("P033", "Dumbbell Set 10kg", "Sports & Fitness", 1999),
    ("P034", "Badminton Racket", "Sports & Fitness", 1299),
    ("P035", "Football", "Sports & Fitness", 899),
    ("P036", "Resistance Bands", "Sports & Fitness", 599),
]
