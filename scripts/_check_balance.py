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
client = ClobClient(
    host=settings.polymarket_clob_url or "https://clob.polymarket.com",
    key=settings.polymarket_private_key,
    chain_id=137,
    creds=creds,
)

r1 = client.get_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.COLLATERAL))
print("COLLATERAL:", r1)

r2 = client.get_balance_allowance(params=BalanceAllowanceParams(asset_type=AssetType.CONDITIONAL))
print("CONDITIONAL:", r2)
