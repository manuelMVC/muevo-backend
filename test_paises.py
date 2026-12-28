"""
Prueba de las URLs por país, el registro en Venezuela y el aislamiento entre países
(un transportista no ve ni recibe rutas de otro país). Usa la base real y limpia lo que crea.

    cd C:\\Claude\\muevo-backend
    .venv\\Scripts\\python test_paises.py
"""
import os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

import main
from countries import normalize_tax_id
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

client = TestClient(main.app)
main._REGISTER_ATTEMPTS.clear()


def check(label, cond, extra=""):
    print(f"[{'OK' if cond else 'FALLO'}] {label} {extra}")
    if not cond:
        raise AssertionError(label + " " + str(extra))


def login(email, pw="muevo123"):
    r = client.post("/api/v1/auth/token", data={"username": email, "password": pw})
    check(f"login {email}", r.status_code == 200, r.text[:80])
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()


def q(sql, **params):
    with Session(main.engine) as db:
        return db.execute(text(sql), params).all()


stamp = str(int(time.time()))
T_VE, W_VE, W_US = (f"pais.{k}.{stamp}@example.test" for k in ("tve", "wve", "wus"))
RIF_T, RIF_W = f"J-{stamp[-8:]}-1", f"J-{stamp[-8:]}-2"
apps, companies = {"transport": [], "company": []}, []


def transport_ve(**over):
    base = {"country": "VE", "company_name": "Pais Transporte VE", "legal_name": "Pais Transporte VE CA", "tax_id": RIF_T,
            "dot_number": None, "mc_number": None, "insurance_policy_number": "RCV-1", "insurance_expires": "2031-01-31",
            "service_modes": ["mensajeria"], "fleet_size": 2, "contact_name": "Ana", "contact_email": T_VE,
            "contact_phone": "+58 412 555 0100", "city": "Valencia", "state": "G", "admin_full_name": "Ana Pais",
            "admin_email": T_VE, "admin_password": "ClaveSegura1"}
    base.update(over)
    return base


def warehouse_ve(**over):
    base = {"country": "VE", "company_name": "Pais Bodega VE", "legal_name": "Pais Bodega VE CA", "tax_id": RIF_W,
            "service_types": ["mensajeria"], "contact_name": "Luz", "contact_email": W_VE, "contact_phone": "+58 412 555 0101",
            "address_line1": "Av. Bolívar", "city": "Valencia", "state": "G", "warehouse_name": "Almacen Pais",
            "warehouse_address_line1": "Zona Industrial", "warehouse_city": "Valencia", "warehouse_state": "G",
            "admin_full_name": "Luz Pais", "admin_email": W_VE, "admin_password": "ClaveSegura1"}
    base.update(over)
    return base


try:
    print("\n-- Páginas por país --")
    for path in ["/", "/country.js"] + [f"/{s}{p}" for s in ("us", "ve") for p in ("", "/register-warehouse", "/register-transport", "/login")]:
        check(f"GET {path}", client.get(path).status_code == 200)
    r = client.get("/register-transport.html", follow_redirects=False)
    check("enlace viejo redirige a /us", r.status_code in (302, 307) and r.headers["location"] == "/us/register-transport")
    check("país inexistente -> 404", client.get("/xx").status_code == 404)
    check("lista de países", [c["slug"] for c in client.get("/api/v1/public/countries").json()] == ["us", "ve"])
    check("25 estados de Venezuela", len(client.get("/api/v1/public/states?country=VE").json()) == 25)
    check("ciudades de Carabobo", "Valencia" in client.get("/api/v1/public/cities?country=VE&state=G").json())
    check("RIF válido se normaliza", normalize_tax_id("VE", "j-12345678-9") == "J123456789")
    check("un EIN no es un RIF", normalize_tax_id("VE", "12-3456789") is None)

    print("\n-- Validaciones --")
    post_t = lambda **o: client.post("/api/v1/transport/register", json=transport_ve(**o))
    check("RIF mal escrito -> 422", post_t(tax_id="12-3456789").status_code == 422)
    check("estado de EE.UU. en Venezuela -> 422", post_t(state="FL").status_code == 422)
    check("país no atendido -> 422", post_t(country="BR").status_code == 422)
    check("en EE.UU. se sigue exigiendo DOT o MC", client.post("/api/v1/transport/register", json=transport_ve(
        country="US", state="FL", city="Orlando", tax_id="12-3456789")).status_code == 422)

    print("\n-- Registro y aprobación en Venezuela --")
    main._REGISTER_ATTEMPTS.clear()
    muevo, _ = login("admin@muevo.app")
    r = post_t()
    check("transporte VE sin DOT/MC", r.status_code == 201, r.text[:100])
    apps["transport"].append(r.json()["id"])
    r = client.post(f"/api/v1/admin/transport-applications/{apps['transport'][0]}/approve", headers=muevo)
    check("aprobado", r.status_code == 200, r.text[:100])
    tc_ve = r.json()["transport_company_id"]

    r = client.post("/api/v1/warehouse/register", json=warehouse_ve())
    check("bodega VE", r.status_code == 201, r.text[:100])
    apps["company"].append(r.json()["id"])
    r = client.post(f"/api/v1/admin/company-applications/{apps['company'][0]}/approve", headers=muevo)
    check("aprobada", r.status_code == 200, r.text[:100])
    ids = r.json()
    companies.append(ids)
    got = q("""select c.country, h.country, w.country, w.city, s.code, t.country
               from companies c join holdings h on h.id=c.holding_id join warehouses w on w.company_id=c.id
               left join cities ci on ci.id=w.city_id left join states s on s.id=ci.state_id,
               transport_companies t where c.id=:c and t.id=:t""", c=ids["company_id"], t=tc_ve)[0]
    check("todo quedó en VE, con la ciudad resuelta", tuple(got) == ("VE", "VE", "VE", "Valencia", "G", "VE"), tuple(got))

    print("\n-- Rutas solo dentro del país --")
    h, _ = login(W_VE, "ClaveSegura1")
    H = {**h, "X-Company-ID": ids["company_id"]}
    stop = {"destino": "Cliente", "direccion": "Av. 1", "ciudad": "Valencia", "estado": "G", "lat": 10.162, "lng": -68.008,
            "peso_lbs": 5, "volumen_ft3": 1, "hora_limite": "17:00"}
    plan = client.post("/api/v1/warehouse/batches/plan", headers=H, json={
        "service_type": "mensajeria", "vehicle_type": "furgoneta", "peso_max_lbs": 2000, "volumen_max_ft3": 200,
        "max_stops_per_route": 12, "paradas": [stop]})
    check("planificar", plan.status_code == 200, plan.text[:120])
    grupos = plan.json()["rutas"]
    r = client.post("/api/v1/warehouse/batches/confirm", headers=H, json={
        "nombre": "Lote Pais", "fecha": "2031-03-10", "vehicle_type": "furgoneta", "service_type": "mensajeria",
        "scheduled_start": "08:00", "scheduled_end": "17:00", "grupos": grupos})
    check("crear lote", r.status_code == 201, r.text[:150])
    batch_id = r.json().get("batch_id") or r.json().get("id")
    route = q("""select r.id::text, d.city, d.state, s.code from route_headers r join route_details d on d.route_header_id=r.id
                 left join cities ci on ci.id=d.city_id left join states s on s.id=ci.state_id where r.company_id=:c""",
              c=ids["company_id"])[0]
    check("la parada se resolvió en Venezuela", (route[1], route[3]) == ("Valencia", "G"), tuple(route))
    route_id = route[0]

    us_carrier, _ = login("transport@muevo.app")
    ve_carrier, _ = login(T_VE, "ClaveSegura1")
    us_tc = q("select a.transport_company_id::text from transport_company_admins a join users u on u.id=a.user_id where u.email='transport@muevo.app'")[0][0]
    r = client.post(f"/api/v1/batches/{batch_id}/offer", headers=H, json={"transport_company_id": us_tc})
    check("no se puede ofrecer el lote a un transportista de EE.UU.", r.status_code == 400, r.text[:100])

    r = client.post(f"/api/v1/warehouse/batches/{batch_id}/status", headers=H, json={"status": "approved"})
    check("aprobar lote (abre el marketplace)", r.status_code == 200, r.text[:120])
    market = lambda who: [x["route_id"] for x in client.get("/api/v1/transport/marketplace", headers=who).json()]
    check("el transportista VE ve la ruta", route_id in market(ve_carrier))
    check("el transportista US no la ve", route_id not in market(us_carrier))
    check("ni puede abrirla", client.get(f"/api/v1/transport/routes/{route_id}/negotiation", headers=us_carrier).status_code == 404)
    r = client.post(f"/api/v1/transport/routes/{route_id}/counter-offer", headers=us_carrier, json={"amount": 10})
    check("ni ofertar", r.status_code == 404, r.text[:100])
    r = client.post(f"/api/v1/transport/routes/{route_id}/counter-offer", headers=ve_carrier, json={"amount": 10})
    check("el transportista VE sí oferta", r.status_code in (200, 201), r.text[:100])
    notified = {row[0] for row in q("""select u.email from notifications n join users u on u.id=n.user_id
                                       where n.type='marketplace_opened' and n.entity_id::text=:b""", b=batch_id)}
    check("el aviso llegó solo a Venezuela", notified == {T_VE}, notified)

    print("\nTODO OK")
finally:
    print("--- Limpieza ---")
    with Session(main.engine) as db:
        run = lambda sql, **p: db.execute(text(sql), p)
        users = [r[0] for r in run("select id from users where email like 'pais.%'").all()]
        hu = [r[0] for r in run("select id from holding_users where user_id = any(cast(:u as uuid[]))", u=users).all()]
        tcs = [r[0] for r in run("select transport_company_id from transport_applications where admin_email like 'pais.%' and transport_company_id is not null").all()]
        cids = [c["company_id"] for c in companies]
        routes = [r[0] for r in run("select id from route_headers where company_id = any(cast(:c as uuid[]))", c=cids).all()]
        run("delete from notifications where user_id = any(cast(:u as uuid[])) or entity_id::text = any(cast(:e as text[]))",
            u=users, e=apps["transport"] + apps["company"] + [str(x) for x in routes]
            + [str(r[0]) for r in run("select id from route_batches where company_id = any(cast(:c as uuid[]))", c=cids).all()])
        run("update route_headers set pending_offer_id=null where id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_price_offers where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_batch_items where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_batches where company_id = any(cast(:c as uuid[]))", c=cids)
        run("delete from shipment_items where route_detail_id in (select id from route_details where route_header_id = any(cast(:r as uuid[])))", r=routes)
        run("delete from route_details where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_headers where id = any(cast(:r as uuid[]))", r=routes)
        for t in ("holding_user_profiles", "holding_user_companies"):
            run(f"delete from {t} where holding_user_id = any(cast(:h as uuid[]))", h=hu)
        run("delete from holding_users where id = any(cast(:h as uuid[]))", h=hu)
        run("delete from transport_company_admins where user_id = any(cast(:u as uuid[]))", u=users)
        run("delete from transport_applications where admin_email like 'pais.%'")
        run("delete from company_applications where admin_email like 'pais.%'")
        run("delete from transport_companies where id = any(cast(:t as uuid[]))", t=tcs)
        for c in companies:
            run("delete from audit_logs where company_id=:c", c=c["company_id"])
            run("delete from warehouses where company_id=:c", c=c["company_id"])
            run("delete from companies where id=:c", c=c["company_id"])
            run("delete from holdings where id=:h", h=c["holding_id"])
        run("delete from audit_logs where changed_by_user_id = any(cast(:u as uuid[])) or record_id::text = any(cast(:i as text[]))",
            u=users, i=[str(x) for x in users + hu + tcs + routes] + cids + apps["transport"] + apps["company"])
        run("delete from users where id = any(cast(:u as uuid[]))", u=users)
        run("ALTER TABLE profile_change_history DISABLE TRIGGER trg_profile_change_history_rows")
        run("delete from profile_change_history where target_user_email like 'pais.%'")
        run("ALTER TABLE profile_change_history ENABLE TRIGGER trg_profile_change_history_rows")
        db.commit()
        left = run("""select (select count(*) from users where email like 'pais.%'), (select count(*) from companies where name like 'Pais %'),
                             (select count(*) from transport_companies where name like 'Pais %')""").one()
    print("   datos de prueba eliminados; restos:", tuple(left))
