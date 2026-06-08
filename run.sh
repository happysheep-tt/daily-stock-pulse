#!/bin/bash
# Daily Stock Pulse — full pipeline in one shot.
#
#   1. parse the raw movers dump      -> stocks.txt
#   2. fetch realtime market data     -> market_data.txt
#   3. fetch the last 7 days of news  -> news_data.txt
#   4. generate the briefs            -> output/YYYY-MM-DD_HHMM.md (+ .original.md)
#
# Then review/edit the .md, build the copy-helper page, and log your edits:
#   python scripts/generate_review.py output/<file>.md
#   python scripts/learn_from_edits.py output/<file>.md
#
# Usage: ./run.sh [raw_movers_file]   (defaults to raw/raw_AM.txt)

set -e
cd "$(dirname "${BASH_SOURCE[0]}")"

RAW_FILE="${1:-raw/raw_AM.txt}"

if [ -f ".env" ]; then
  set -a; source .env; set +a
  echo "Loaded .env"
else
  echo "No .env found — copy .env.example to .env first."
  exit 1
fi

echo ""
echo "==================================="
echo " Daily Stock Pulse — $(date +%Y-%m-%d_%H%M)"
echo "==================================="

echo ""
echo "1/4  Parsing $RAW_FILE -> stocks.txt"
python scripts/parse_stocks.py "$RAW_FILE" -o stocks.txt

echo ""
echo "2/4  Fetching market data (Tiger / yfinance) -> market_data.txt"
python scripts/fetch_data.py

echo ""
echo "3/4  Fetching news (Finnhub / Yahoo RSS) -> news_data.txt"
python scripts/fetch_news.py

echo ""
echo "4/4  Generating briefs -> output/"
python scripts/generate_content.py

echo ""
echo "==================================="
echo " Done. Next:"
echo "   1. review/edit the new file in output/"
echo "   2. python scripts/generate_review.py output/<file>.md"
echo "   3. python scripts/learn_from_edits.py output/<file>.md"
echo "==================================="
