import hashlib
import json


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), default=str).encode()).hexdigest()


def source_snapshot(submission):
    return digest({key: submission.get(key) for key in ('id', 'documents', 'observations', 'properties', 'claims', 'findings', 'reviews')})
