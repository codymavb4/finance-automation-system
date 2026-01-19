import sys
import os
import sys
import os
from unittest.mock import MagicMock
from datetime import datetime

# Context setup
sys.path.append(os.getcwd())

try:
    from src.settings import Settings
    from src.logic.processor import TransactionProcessor
    
    print("[OK] Imports successful.")
    
    # Mock Settings to avoid real credentials request if missing
    config = MagicMock()
    config.TIMEZONE = datetime.now().astimezone().tzinfo
    config.PRIORITY_KEYWORDS = {'test': 'Test'}
    config.STANDARD_KEYWORDS = {'others': 'Otros'}
    config.GOOGLE_API_KEY = "dummy_key" # To bypass instant return if None
    
    # Instantiate Processor
    processor = TransactionProcessor(config)
    print("[OK] TransactionProcessor instantiated.")
    
    # Test Fallback Logic (Regex) since we don't assume valid API Key for real LLM in this test env
    # We pass a row that forces fallback or just runs through the method
    dummy_row = ["2024-01-01", "Compra Coto $15000"]
    
    # Mock LLM to fail/return empty so we test robustness or fallback
    processor.llm_parser.parse_batch = MagicMock(return_value=[])
    
    clean_rows, metas = processor.process_batch([dummy_row])
    
    print("[OK] process_batch executed without crash.")
    print("Test passed.")

except Exception as e:
    # We might expect some errors if dependencies (like datetime) aren't imported in this script perfectly
    # But main code imports should be fine.
    from datetime import datetime # Fix for my mock config above
    
    # Re-try or just report error
    print(f"[FAIL] Test Failed: {e}")
    sys.exit(1)
