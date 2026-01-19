import sys
import os

# Add project root to path
sys.path.append(os.getcwd())

print(">>> Verifying Import Integrity...")

try:
    print("1. Testing src.settings...")
    from src.settings import Settings
    s = Settings()
    print(f"   [OK] Settings loaded. Source: {s.CONFIG_SOURCE}")
except Exception as e:
    print(f"   [FAIL] src.settings: {e}")
    sys.exit(1)

try:
    print("2. Testing src.app...")
    from src.app import FinanceApp
    print("   [OK] src.app imported.")
except Exception as e:
    print(f"   [FAIL] src.app: {e}")
    sys.exit(1)

try:
    print("3. Testing src.logic.dashboard...")
    from src.logic.dashboard import DashboardBuilder
    print("   [OK] src.logic.dashboard imported.")
except Exception as e:
    print(f"   [FAIL] src.logic.dashboard: {e}")
    sys.exit(1)

print(">>> ALL SYSTEMS GO. Code is valid.")
