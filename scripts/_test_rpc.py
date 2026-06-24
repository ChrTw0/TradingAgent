from web3 import Web3

rpcs = [
    "https://rpc.ankr.com/polygon",
    "https://polygon-rpc.com",
    "https://1rpc.io/matic",
    "https://polygon.drpc.org",
    "https://rpc-mainnet.matic.quiknode.pro",
]

for rpc in rpcs:
    try:
        w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 10}))
        connected = w3.is_connected()
        block = w3.eth.block_number if connected else None
        print(f"{'✓' if connected else '✗'} {rpc} — block={block}")
    except Exception as e:
        print(f"✗ {rpc} — {e}")
