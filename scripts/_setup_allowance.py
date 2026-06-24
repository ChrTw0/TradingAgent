"""Setup one-shot: sincroniza balance y allowances con el CLOB."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import settings
from py_clob_client_v2.client import ClobClient
from py_clob_client_v2.clob_types import ApiCreds, BalanceAllowanceParams, AssetType

creds = ApiCreds(
    api_key=settings.polymarket_api_key,
    api_secret=settings.polymarket_api_secret,
    api_passphrase=settings.polymarket_api_passphrase,
)

# --- Intentar con signature_type=0 (EOA directo) ---
print("=== Intentando EOA (signature_type=0) ===")
client = ClobClient(
    host=settings.polymarket_clob_url or "https://clob.polymarket.com",
    key=settings.polymarket_private_key,
    chain_id=137,
    creds=creds,
    signature_type=0,
)

print("\n[1] update_balance_allowance COLLATERAL...")
try:
    r = client.update_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
    print(f"  update: {r}")
except Exception as e:
    print(f"  error: {e}")

print("\n[2] get_balance_allowance COLLATERAL...")
try:
    r = client.get_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
    print(f"  balance: {r}")
except Exception as e:
    print(f"  error: {e}")

# --- Intentar con signature_type=2 (proxy wallet) usando EOA como funder ---
from eth_account import Account
eoa_address = Account.from_key(settings.polymarket_private_key).address
print(f"\n=== Intentando proxy (signature_type=2, funder={eoa_address}) ===")
client2 = ClobClient(
    host=settings.polymarket_clob_url or "https://clob.polymarket.com",
    key=settings.polymarket_private_key,
    chain_id=137,
    creds=creds,
    signature_type=2,
    funder=eoa_address,
)

print("\n[3] update_balance_allowance COLLATERAL (proxy)...")
try:
    r = client2.update_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
    print(f"  update: {r}")
except Exception as e:
    print(f"  error: {e}")

print("\n[4] get_balance_allowance COLLATERAL (proxy)...")
try:
    r = client2.get_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
    print(f"  balance: {r}")
except Exception as e:
    print(f"  error: {e}")
