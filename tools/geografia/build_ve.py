"""
build_ve.py — Arma data/ve_geography.json a partir de los volcados de GeoNames
(CC BY 4.0, https://download.geonames.org/export/dump/).

Uso:
    python -I tools\\geografia\\build_ve.py <VE.zip> <admin1CodesASCII.txt>

Estados: los 23 estados, el Distrito Capital y las Dependencias Federales, con
su código ISO 3166-2:VE (sin el prefijo "VE-").
Ciudades: capitales (nacional, de estado y de municipio) y todo lugar poblado
con al menos MIN_HABITANTES. GeoNames no publica códigos postales de Venezuela,
así que zip_codes queda vacío.
"""

import io, json, os, sys, unicodedata, zipfile

MIN_HABITANTES = 2000
CAPITALES = {"PPLC", "PPLA", "PPLA2"}
EXCLUIR = {"PPLX", "PPLH", "PPLQ", "PPLW"}   # barrios, históricos, abandonados, destruidos

ESTADOS = {
    "A": "Distrito Capital", "B": "Anzoátegui", "C": "Apure", "D": "Aragua", "E": "Barinas",
    "F": "Bolívar", "G": "Carabobo", "H": "Cojedes", "I": "Falcón", "J": "Guárico", "K": "Lara",
    "L": "Mérida", "M": "Miranda", "N": "Monagas", "O": "Nueva Esparta", "P": "Portuguesa",
    "R": "Sucre", "S": "Táchira", "T": "Trujillo", "U": "Yaracuy", "V": "Zulia",
    "W": "Dependencias Federales", "X": "La Guaira", "Y": "Delta Amacuro", "Z": "Amazonas",
}
# Sectores de Ciudad Guayana que en las direcciones se usan como ciudad
INCLUIR = {("F", "puerto ordaz"), ("F", "san felix")}
RENOMBRAR = {"Lecherías": "Lechería"}
# Errata de GeoNames: duplica a El Palmar (Bolívar)
DESCARTAR = {("F", "el palmer")}
# Nombres con los que GeoNames puede llamar a una entidad
ALIAS = {"capital": "A", "distrito federal": "A", "vargas": "X", "federal dependencies": "W"}

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "data", "ve_geography.json")


def plano(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    for pre in ("estado ", "state of "):
        if s.startswith(pre):
            s = s[len(pre):]
    return " ".join(s.split())


def main(ve_zip: str, admin1_txt: str):
    por_nombre = {plano(n): c for c, n in ESTADOS.items()} | ALIAS

    admin1 = {}
    with open(admin1_txt, encoding="utf-8") as f:
        for linea in f:
            clave, nombre = linea.split("\t")[:2]
            if not clave.startswith("VE."):
                continue
            codigo = por_nombre.get(plano(nombre))
            if not codigo:
                sys.exit(f"Entidad de GeoNames sin equivalente: {clave} {nombre}")
            admin1[clave[3:]] = codigo
    faltan = set(ESTADOS) - set(admin1.values())
    if faltan:
        print("Aviso: sin ciudades en GeoNames para:", ", ".join(ESTADOS[c] for c in sorted(faltan)))

    lugares = []
    with zipfile.ZipFile(ve_zip) as z, z.open("VE.txt") as raw:
        for linea in io.TextIOWrapper(raw, encoding="utf-8"):
            p = linea.rstrip("\n").split("\t")
            nombre, lat, lng, clase, tipo, a1, habitantes = p[1], p[4], p[5], p[6], p[7], p[10], int(p[14] or 0)
            if clase != "P" or a1 not in admin1:
                continue
            if (admin1[a1], plano(nombre)) in DESCARTAR:
                continue
            forzado = (admin1[a1], plano(nombre)) in INCLUIR
            if not forzado and (tipo in EXCLUIR or (tipo not in CAPITALES and habitantes < MIN_HABITANTES)):
                continue
            nombre = RENOMBRAR.get(nombre, nombre)
            lugares.append((habitantes, tipo in CAPITALES, admin1[a1], nombre, float(lat), float(lng)))

    # Ante nombres repetidos en un estado gana la capital y después la más poblada
    ciudades, vistos = [], set()
    for habitantes, capital, estado, nombre, lat, lng in sorted(lugares, key=lambda x: (not x[1], -x[0])):
        if (estado, plano(nombre)) in vistos:
            continue
        vistos.add((estado, plano(nombre)))
        ciudades.append({"state": estado, "name": nombre, "lat": lat, "lng": lng, "zip_codes": []})
    ciudades.sort(key=lambda c: (c["state"], plano(c["name"])))

    data = {
        "country": {"iso2": "VE", "iso3": "VEN", "name": "Venezuela"},
        "states": [{"code": c, "name": n} for c, n in ESTADOS.items()],
        "cities": ciudades,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(data['states'])} entidades, {len(ciudades)} ciudades -> {os.path.normpath(OUT)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
