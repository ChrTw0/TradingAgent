"""Aprueba allowance USDC para los 3 contratos CTF de Polymarket en Polygon.

Corre UNA SOLA VEZ. Firma 3 transacciones on-chain desde tu EOA.
Requiere un poco de POL en la wallet para gas (~0.01 POL suficiente).
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config.settings import settings
from web3 import Web3

# --- Config ---
RPC_URL = "https://1rpc.io/matic"
USDC_ADDRESS = Web3.to_checksum_address("0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174")  # USDC.e Polygon
CTF_CONTRACTS = [
    Web3.to_checksum_address("0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E"),  # CTF Exchange
    Web3.to_checksum_address("0xC5d563A36AE78145C45a50134d48A1215220f80a"),  # Neg Risk CTF Exchange
    Web3.to_checksum_address("0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296"),  # Neg Risk Adapter
]
MAX_UINT256 = 2**256 - 1

ERC20_ABI = [
    {
        "name": "approve",
        "type": "function",
        "inputs": [
            {"name": "spender", "type": "address"},
            {"name": "amount", "type": "uint256"},
        ],
        "outputs": [{"name": "", "type": "bool"}],
        "stateMutability": "nonpayable",
    },
    {
        "name": "allowance",
        "type": "function",
        "inputs": [
            {"name": "owner", "type": "address"},
            {"name": "spender", "type": "address"},
        ],
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
    },
]

w3 = Web3(Web3.HTTPProvider(RPC_URL))
if not w3.is_connected():
    print("✗ No se pudo conectar a Polygon RPC")
    sys.exit(1)

account = w3.eth.account.from_key(settings.polymarket_private_key)
print(f"Wallet: {account.address}")
print(f"POL balance: {w3.from_wei(w3.eth.get_balance(account.address), 'ether'):.4f} POL")

usdc = w3.eth.contract(address=USDC_ADDRESS, abi=ERC20_ABI)

for contract in CTF_CONTRACTS:
    # Verificar allowance actual
    current = usdc.functions.allowance(account.address, contract).call()
    if current > 0:
        print(f"✓ {contract[:10]}... ya tiene allowance ({current})")
        continue

    print(f"\nAprobando {contract[:10]}...")
    try:
        tx = usdc.functions.approve(contract, MAX_UINT256).build_transaction({
            "from": account.address,
            "nonce": w3.eth.get_transaction_count(account.address),
            "gas": 100_000,
            "gasPrice": w3.to_wei("300", "gwei"),
            "chainId": 137,
        })
        signed = w3.eth.account.sign_transaction(tx, settings.polymarket_private_key)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        print(f"  TX enviada: {tx_hash.hex()}")
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        if receipt.status == 1:
            print(f"  ✓ Aprobado — tx: {tx_hash.hex()}")
        else:
            print(f"  ✗ Transacción fallida — tx: {tx_hash.hex()}")
    except Exception as e:
        print(f"  ✗ Error: {e}")

print("\nDone. Corre _check_balance.py para verificar.")
