"""Clients for free Swiss geodata services: geo.admin.ch (swisstopo and other federal offices) and the cantonal ÖREB
cadastre services. Plain functions over httpx, no state: the caller caches what it keeps (modules/site.py).

Only what the caller passes leaves the office: an address, coordinates or an EGRID. Never files or file names.
Access terms of each service: docs/grundstueck.md.
"""
