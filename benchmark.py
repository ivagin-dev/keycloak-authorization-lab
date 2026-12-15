"""Локальная модель стоимости одной проверки. pip install argon2-cffi"""
import hashlib
import statistics
import time
from argon2.low_level import Type, hash_secret_raw

args = (b'demo-benchmark', b'0123456789abcdef')
for name, fn in [
    ('Argon2id', lambda: hash_secret_raw(*args, 3, 65536, 1, 32, Type.ID)),
    ('PBKDF2-SHA512', lambda: hashlib.pbkdf2_hmac('sha512', *args, 210000, 32))
]:
    fn()
    samples = []
    for _ in range(5):
        start = time.process_time()
        for _ in range(5):
            fn()
        samples.append((time.process_time() - start)/5)
    print(name, 'median CPU ms', round(1000 * statistics.median(samples), 2))
