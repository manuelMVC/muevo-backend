"""
countries.py — Países donde opera Muevo y lo que cambia en cada uno.

La URL de cada país es /<slug> (/us, /ve). Para sumar un país: agregarlo acá,
cargar su geografía (data/<iso2>_geography.json + seed_geography.py) y listo,
las rutas y los formularios salen de esta tabla.
"""

import re

DEFAULT_COUNTRY = "US"

COUNTRIES = {
    "US": {
        "iso2": "US", "slug": "us", "name": "Estados Unidos", "flag": "🇺🇸",
        "state_label": "Estado", "zip_label": "Código postal", "has_zip": True,
        "tax_label": "EIN", "tax_placeholder": "12-3456789",
        "tax_error": "El EIN debe tener 9 dígitos (ej. 12-3456789)",
        "phone_placeholder": "+1 407 555 0140",
        "carrier_ids": True,   # exige número DOT o MC
    },
    "VE": {
        "iso2": "VE", "slug": "ve", "name": "Venezuela", "flag": "🇻🇪",
        "state_label": "Estado", "zip_label": "Código postal", "has_zip": False,
        "tax_label": "RIF", "tax_placeholder": "J-12345678-9",
        "tax_error": "El RIF debe ser una letra (J, G, V, E, P o C) y 9 dígitos (ej. J-12345678-9)",
        "phone_placeholder": "+58 412 555 0140",
        "carrier_ids": False,
    },
}


def normalize_tax_id(country_iso2: str, value: str):
    """Identificación fiscal en forma canónica, o None si no es válida para el país."""
    if country_iso2 == "VE":
        rif = re.sub(r"[^A-Za-z0-9]", "", value or "").upper()
        return rif if re.fullmatch(r"[JGVEPC]\d{9}", rif) else None
    ein = re.sub(r"\D", "", value or "")
    return ein if len(ein) == 9 else None
