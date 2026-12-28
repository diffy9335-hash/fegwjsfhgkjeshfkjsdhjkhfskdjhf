"""Shared season-eight fitness rules. Energy is percentage points, not OVR."""
from datetime import datetime, date, timedelta, timezone
import re
MSK = timezone(timedelta(hours=3))
RECOVERY = 15.0
COST_90 = 24.0

def today():
    return datetime.now(MSK).date().isoformat()

def bounded(value):
    return max(0.0, min(100.0, float(value)))

def energy_at(player, day=None):
    p = dict(player)
    day = day or today()
    last = p.get('energy_day')
    elapsed = max(0, (date.fromisoformat(day) - date.fromisoformat(last)).days) if last else 0
    return round(bounded(p.get('energy', 100.0) + RECOVERY * elapsed), 4)

def intensity(tactic):
    # Use accepted tactical text, not prohibited fragments. High wins on conflict.
    text = str(tactic or '').lower().replace('ё', 'е')
    if re.search(r'высок\w*\s+(?:прессинг\w*|интенсивност\w*|темп\w*)|интенсивн\w*\s+прессинг\w*|агрессивн\w*\s+прессинг\w*', text):
        return 1.2
    if re.search(r'низк\w*\s+(?:интенсивност\w*|темп\w*)|экономн\w*\s+режим\w*|эконом\w*\s+энерги\w*', text):
        return 0.9
    return 1.0

def cost(minutes, position, factor=1.0):
    return COST_90 * max(0, min(120, int(minutes))) / 90 * (0.5 if position in ('GK', 'ВР') else 1.0) * factor

def energy_after(start, minutes, position, factor=1.0):
    return round(bounded(start - cost(minutes, position, factor)), 4)

def label(value):
    return f'{bounded(value):.1f}'.rstrip('0').rstrip('.') + '%'
