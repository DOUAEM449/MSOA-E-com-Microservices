"""Register an external partner (Lab 9). The secret is shown once.

    python create_oauth_client.py stock-partner "Stock partner" inventory:read inventory:update
"""
import sys

import database
import oauth

if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    database.open_pool()
    try:
        database.initialize_database()
        print(oauth.create_client(sys.argv[1], sys.argv[2], sys.argv[3:]))
    finally:
        database.close_pool()
