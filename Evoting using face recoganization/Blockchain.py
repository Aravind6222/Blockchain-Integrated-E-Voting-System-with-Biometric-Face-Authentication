"""Tamper-evident vote ledger: a hash chain stored as signed JSON.

No pickle (loading a pickle can run code). Each block links to the one before
it, and the whole file carries an HMAC made with the application's secret key.
"""
import hashlib
import hmac
import json
import os
import time
from pathlib import Path


class LedgerError(Exception):
    """The ledger file is unreadable or has been altered."""


def _block_hash(block):
    body = {key: value for key, value in block.items() if key != 'hash'}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


class Blockchain:
    def __init__(self, path, key):
        self.path = Path(path)
        self.key = key.encode()

    def _sign(self, chain):
        data = json.dumps(chain, sort_keys=True).encode()
        return hmac.new(self.key, data, hashlib.sha256).hexdigest()

    def load(self):
        """Read and verify the chain. Never silently replaces a bad file."""
        if not self.path.exists():
            return []
        try:
            stored = json.loads(self.path.read_text(encoding='utf-8'))
            chain = stored['chain']
            if not hmac.compare_digest(stored['signature'], self._sign(chain)):
                raise LedgerError('Ledger signature does not match')
            previous = '0'
            for index, block in enumerate(chain):
                if (block['index'] != index or block['previous_hash'] != previous
                        or block['hash'] != _block_hash(block)):
                    raise LedgerError(f'Ledger block {index} is invalid')
                previous = block['hash']
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise LedgerError('Ledger file is damaged') from exc
        return chain

    def append(self, ballot):
        chain = self.load()
        block = {
            'index': len(chain),
            'ballot': ballot,
            'timestamp': time.time(),
            'previous_hash': chain[-1]['hash'] if chain else '0',
        }
        block['hash'] = _block_hash(block)
        chain.append(block)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(
            json.dumps({'chain': chain, 'signature': self._sign(chain)}),
            encoding='utf-8',
        )
        os.replace(temporary, self.path)  # atomic: no half-written ledger
        return block
