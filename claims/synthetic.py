"""No inputs from real claims. Money is always integer cents."""

import csv
from datetime import date, timedelta
from io import StringIO
from random import Random

from .models import SERVICES

FIELDS = ("claim_id", "member", "provider", "service", "day", "billed", "allowed")
BASE = (11500, 48000, 6500, 17800, 9200)
SIZE = 36000


def generate(size=SIZE, seed=721):
    rng = Random(seed)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(FIELDS)
    for number in range(1, size + 1):
        if number == 1 or number % 79:
            idx = rng.choices(range(len(SERVICES)), weights=(34, 15, 24, 12, 15))[0]
            day = date(2025, 1, 1) + timedelta(days=rng.randrange(365))
            allowed = BASE[idx] * rng.randint(56, 150) // 100
            if rng.randrange(100) < (9 if day.month in (3, 8) else 2):
                allowed *= 6
            billed = allowed * rng.randint(112, 170) // 100
            row = (
                f"MB-{rng.randrange(9000):05}",
                f"PR-{rng.randrange(120):03}",
                SERVICES[idx],
                day.isoformat(),
                billed,
                allowed,
            )
        writer.writerow([f"CL-{number:06}", *row])
    output.seek(0)
    return output
