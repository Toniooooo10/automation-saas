"""Email flows: trigger -> wait -> check -> send.

- definitions.py  what each flow is (steps, delays, consent rules)
- engine.py       enrolling customers and sending due steps
- seasonal.py     the seasonal campaign calendar
- scans.py        periodic jobs: win-back, seasonal and daily summary
"""
