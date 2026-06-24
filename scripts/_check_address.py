import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import settings
from py_clob_client_v2.client import ClobClient
from py_clob_client_v2.clob_types import ApiCreds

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

# Ver quÃ© address estÃ¡n usando las keys
try:
    profile = client.get_api_keys()
    print("API keys profile:", profile)
except Exception as e:
    print("get_api_keys error:", e)

# Ver la address derivada de la private key
try:
    from eth_account import Account
    account = Account.from_key(settings.polymarket_private_key)
    print("Address from private key:", account.address)
except Exception as e:
    print("eth_account error:", e)
