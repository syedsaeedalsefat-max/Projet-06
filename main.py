"""CLI entry point for the Books to Scrape fault-tolerant web scraper."""

import sys

from core.scraper import main

if __name__ == "__main__":
    sys.exit(main())
