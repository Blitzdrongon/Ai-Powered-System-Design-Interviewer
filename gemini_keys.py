"""Process-wide, thread-safe Gemini credential rotation. Never log credentials."""
import logging
import os
import threading
import time

logger = logging.getLogger('evaluation-api.keys')
_lock = threading.Lock()
_keys = ()
_cursor = 0
_cooldowns = {}


def configured_keys():
    plural = os.getenv('GEMINI_API_KEYS') or os.getenv('GOOGLE_API_KEYS')
    raw = plural or os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY') or ''
    return tuple(dict.fromkeys(key.strip() for key in raw.split(',') if key.strip()))


def next_key(exclude=()):
    global _keys, _cursor
    with _lock:
        keys = configured_keys()
        if not keys:
            raise RuntimeError('Set GEMINI_API_KEYS or GOOGLE_API_KEY in .env.')
        if keys != _keys:
            _keys, _cursor = keys, 0
            _cooldowns.clear()
        for _ in keys:
            index = _cursor
            _cursor = (_cursor + 1) % len(keys)
            key = keys[index]
            if key not in exclude and _cooldowns.get(key, 0) <= time.monotonic():
                logger.info('stage=key_selection slot=%d pool_size=%d', index + 1, len(keys))
                return key
        raise RuntimeError('No Gemini key available: keys are cooling down or already attempted. Retry later.')


def is_quota_error(error):
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if getattr(error, 'code', None) == 429 or getattr(error, 'status_code', None) == 429:
            return True
        error = error.__cause__ or error.__context__
    return False


def mark_quota_exhausted(key):
    with _lock:
        _cooldowns[key] = time.monotonic() + 60
    logger.warning('stage=key_cooldown reason=quota cooldown_s=60')
