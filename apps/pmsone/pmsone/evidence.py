"""Offline local-file evidence verification; no uploads or database mutations."""
import argparse, hashlib, hmac, json, re
from pathlib import Path

def digest_file(path):
    h=hashlib.sha256();size=0
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):
            h.update(block);size+=len(block)
    return {'sha256':h.hexdigest(),'bytes':size}

def verify_file(path, expected):
    if not re.fullmatch('[0-9a-f]{64}',expected):raise ValueError('Expected lowercase SHA-256 digest')
    return hmac.compare_digest(digest_file(path)['sha256'],expected)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('path');p.add_argument('--expected');args=p.parse_args()
    data=digest_file(args.path)
    if args.expected is not None:
        if not re.fullmatch('[0-9a-f]{64}',args.expected):p.error('Expected lowercase SHA-256 digest')
        data['matches']=hmac.compare_digest(data['sha256'],args.expected)
    print(json.dumps(data,sort_keys=True));return 1 if data.get('matches') is False else 0

if __name__=='__main__':raise SystemExit(main())
