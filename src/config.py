"""
Central configuration for the live dashboard.
"""

REFRESH_INTERVAL_SEC = 10  # background collector interval
UI_REFRESH_MS = 4000       # Streamlit auto-refresh
COINS = ["tether", "usd-coin", "dai"]
VS_CURRENCY = "usd"

# Volatility settings
VOL_WINDOW = 20           # rolling window length (samples)
VOL_MIN_PERIODS = 10      # minimum samples before showing volatility

# Risk thresholds
PEG_MED = 0.2   # % deviation
PEG_HIGH = 0.5
VOL_MED = 0.005   # ~0.5% std in price
VOL_HIGH = 0.010  # ~1% std in price
LIQ_MED = 0.005
LIQ_HIGH = 0.002

# Database
DB_PATH = "data/live.db"
