"""Verifica el precio real del token YES vs NO para USD.AI en el CLOB."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from py_clob_client_v2.client import ClobClient
from py_clob_client_v2.clob_types import BookParams

client = ClobClient(host='https://clob.polymarket.com', chain_id=137)

tid_yes = '115560595042019261720577517240793369157855792950143381646532365138624467597100'

# Buscar token_no desde sampling markets
raw = client.get_sampling_simplified_markets()
all_markets = raw if isinstance(raw, list) else raw.get('data', [])

for m in all_markets:
    tokens = m.get('tokens', [])
    yes_token = next((t for t in tokens if t.get('outcome') == 'Yes'), None)
    no_token  = next((t for t in tokens if t.get('outcome') == 'No'), None)
    if yes_token and str(yes_token.get('token_id')) == tid_yes:
        tid_no = str(no_token['token_id'])
        print(f"condition_id : {m.get('condition_id')}")
        print(f"token_id YES : {tid_yes}")
        print(f"token_id NO  : {tid_no}")
        print(f"clob YES price (simplified): {yes_token.get('price')}")
        print(f"clob NO  price (simplified): {no_token.get('price')}")
        print()

        for label, tid in [('YES', tid_yes), ('NO', tid_no)]:
            buys  = client.get_prices([{"token_id": tid, "side": "BUY"}])
            sells = client.get_prices([{"token_id": tid, "side": "SELL"}])
            bid = float(buys.get(tid,  {}).get('BUY',  0) or 0)
            ask = float(sells.get(tid, {}).get('SELL', 1) or 1)
            print(f"  {label} token â€” bid={bid:.4f}  ask={ask:.4f}  mid={(bid+ask)/2:.4f}")
        break
