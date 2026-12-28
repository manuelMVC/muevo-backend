"""
Permisos sobre lotes de rutas en los endpoints sin prefijo /warehouse: crear, ofrecer, ver
el detalle y responder un ítem. Usa la base real y limpia lo que crea.

    cd C:\\Claude\\muevo-backend
    .venv\\Scripts\\python test_lotes_permisos.py
"""
import os, sys, time, uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

import main
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

client = TestClient(main.app, raise_server_exceptions=False)
main._REGISTER_ATTEMPTS.clear()
fallos = []


def check(label, cond, extra=""):
    """Anota el fallo y sigue, para ver todos los huecos en una sola corrida."""
    print(f"[{'OK' if cond else 'FALLO'}] {label}" + ("" if cond else f"  -> {str(extra)[:150]}"))
    if not cond:
        fallos.append(label)


def need(label, r, status):
    """Para la preparación: sin esto no se puede seguir."""
    if r.status_code != status:
        raise AssertionError(f"{label}: {r.status_code} {r.text[:200]}")
    return r.json()


def expect(label, r, status):
    check(f"{label} -> {status}", r.status_code == status, f"{r.status_code} {r.text}")


def login(email, pw="muevo123"):
    r = client.post("/api/v1/auth/token", data={"username": email, "password": pw})
    return {"Authorization": f"Bearer {need('login ' + email, r, 200)['access_token']}"}


def q(sql, **params):
    with Session(main.engine) as db:
        return db.execute(text(sql), params).all()


stamp = str(int(time.time()))
EMAIL = {k: f"lote.{k}.{stamp}@example.test" for k in ("a", "b", "t", "solover", "lector")}
PW = "ClaveSegura1"
apps, companies = {"transport": [], "company": []}, []


def new_warehouse(key, n, muevo):
    body = {"company_name": f"Lote Bodega {key}", "legal_name": f"Lote Bodega {key} LLC", "tax_id": f"{stamp[-8:]}{n}",
            "service_types": ["mensajeria"], "contact_name": "Lote", "contact_email": EMAIL[key], "contact_phone": "+1 407 555 0100",
            "address_line1": "1 Main St", "city": "Orlando", "state": "FL", "warehouse_name": "Almacen Lote",
            "warehouse_address_line1": "2 Main St", "warehouse_city": "Orlando", "warehouse_state": "FL",
            "admin_full_name": f"Lote {key}", "admin_email": EMAIL[key], "admin_password": PW}
    app_id = need("registro bodega", client.post("/api/v1/warehouse/register", json=body), 201)["id"]
    apps["company"].append(app_id)
    ids = need("aprobar bodega", client.post(f"/api/v1/admin/company-applications/{app_id}/approve", headers=muevo), 200)
    companies.append(ids)
    return ids


def new_carrier(muevo):
    body = {"company_name": "Lote Transporte", "legal_name": "Lote Transporte LLC", "tax_id": f"{stamp[-8:]}3",
            "dot_number": "1234567", "mc_number": None, "insurance_policy_number": "P-1", "insurance_expires": "2031-01-31",
            "service_modes": ["mensajeria"], "fleet_size": 1, "contact_name": "Lote", "contact_email": EMAIL["t"],
            "contact_phone": "+1 407 555 0101", "city": "Orlando", "state": "FL", "admin_full_name": "Lote T",
            "admin_email": EMAIL["t"], "admin_password": PW}
    app_id = need("registro transporte", client.post("/api/v1/transport/register", json=body), 201)["id"]
    apps["transport"].append(app_id)
    return need("aprobar transporte", client.post(f"/api/v1/admin/transport-applications/{app_id}/approve", headers=muevo),
                200)["transport_company_id"]


def assign_items(batch_id, tc_id):
    """Deja los ítems pendientes y asignados a un transportista. Se hace en la base porque el endpoint
    de oferta no puede hacerlo: usa BatchStatus.OFFERED, que no existe."""
    with Session(main.engine) as db:
        for item in db.get(main.RouteBatch, uuid.UUID(batch_id)).items:
            item.status, item.transport_company_id = main.BatchItemStatus.PENDING, uuid.UUID(tc_id)
            route = db.get(main.RouteHeader, item.route_header_id)
            route.status, route.transport_company_id = main.RouteStatus.PUBLISHED, uuid.UUID(tc_id)
        db.commit()


try:
    muevo = login("admin@muevo.app")
    A = new_warehouse("a", 1, muevo)
    B = new_warehouse("b", 2, muevo)
    tc_id = new_carrier(muevo)
    a, b, t = (login(EMAIL[k], PW) for k in ("a", "b", "t"))
    other_carrier = login("transport@muevo.app")
    HA = {**a, "X-Company-ID": A["company_id"]}

    # Usuarios de la empresa A con permisos limitados
    def limited_user(key, can_operate):
        """El admin de una empresa recién aprobada no es super-admin, así que se crean directo en la base."""
        with Session(main.engine) as db:
            user = main.User(id=uuid.uuid4(), email=EMAIL[key], full_name=f"Lote {key}", is_active=True,
                             hashed_password=main.hash_password(PW), role=main.UserRole.DRIVER)
            db.add(user)
            db.flush()
            hu = main.HoldingUser(id=uuid.uuid4(), holding_id=uuid.UUID(A["holding_id"]), user_id=user.id,
                                  role="operator", is_super_admin=False, is_active=True)
            db.add(hu)
            db.flush()
            db.add(main.HoldingUserCompany(id=uuid.uuid4(), holding_user_id=hu.id, company_id=uuid.UUID(A["company_id"]),
                                           can_view=True, can_operate=can_operate))
            db.commit()
            return str(hu.id)

    limited_user("solover", False)
    lector_hu = limited_user("lector", True)
    viewer_profile = q("select id::text from profiles where code='viewer'")[0][0]
    need("perfil Solo Lectura", client.post("/api/v1/admin/users/profiles", headers=muevo, json={
        "holding_user_id": lector_hu, "profile_id": viewer_profile, "company_id": A["company_id"]}), 201)
    solover, lector = login(EMAIL["solover"], PW), login(EMAIL["lector"], PW)

    stop = lambda n: {"destino": f"Cliente {n}", "direccion": f"{n} Orange Ave", "ciudad": "Orlando", "estado": "FL",
                      "lat": 28.54 + n / 1000, "lng": -81.38, "peso_lbs": 5, "volumen_ft3": 1, "hora_limite": "17:00"}
    plan = need("planificar", client.post("/api/v1/warehouse/batches/plan", headers=HA, json={
        "service_type": "mensajeria", "vehicle_type": "furgoneta", "peso_max_lbs": 2000, "volumen_max_ft3": 200,
        "max_stops_per_route": 1, "paradas": [stop(1), stop(2)]}), 200)
    created = need("crear lote", client.post("/api/v1/warehouse/batches/confirm", headers=HA, json={
        "nombre": "Lote Permisos", "fecha": "2031-03-10", "vehicle_type": "furgoneta", "service_type": "mensajeria",
        "scheduled_start": "08:00", "scheduled_end": "17:00", "grupos": plan["rutas"]}), 201)
    batch_id, route_ids = created["batch_id"], created["route_ids"]

    print("\n-- Crear un lote con rutas ajenas (POST /api/v1/batches) --")
    body = {"route_ids": route_ids}
    expect("otra empresa, con su compañía", client.post("/api/v1/batches", headers={**b, "X-Company-ID": B["company_id"]}, json=body), 400)
    expect("otra empresa, haciéndose pasar por A", client.post("/api/v1/batches", headers={**b, "X-Company-ID": A["company_id"]}, json=body), 403)
    expect("un transportista", client.post("/api/v1/batches", headers={**t, "X-Company-ID": A["company_id"]}, json=body), 403)

    print("\n-- Ofrecer el lote (POST /api/v1/batches/{id}/offer) --")
    for who, headers, status in (("otra empresa", b, 404), ("un transportista", t, 404),
                                 ("usuario de A que solo puede ver", solover, 404),
                                 ("usuario de A con perfil Solo Lectura", lector, 403)):
        expect(who, client.post(f"/api/v1/batches/{batch_id}/offer", headers=headers, json={"transport_company_id": tc_id}), status)

    print("\n-- Ver el detalle (GET /api/v1/batches/{id}) --")
    expect("otra empresa", client.get(f"/api/v1/batches/{batch_id}", headers=b), 404)
    expect("un transportista", client.get(f"/api/v1/batches/{batch_id}", headers=other_carrier), 404)
    expect("la dueña del lote", client.get(f"/api/v1/batches/{batch_id}", headers=a), 200)
    expect("usuario de A que solo puede ver", client.get(f"/api/v1/batches/{batch_id}", headers=solover), 200)

    intacto = q("""select b.status::text, count(i.transport_company_id) from route_batches b
                   join route_batch_items i on i.batch_id=b.id where b.id=cast(:b as uuid) group by 1""", b=batch_id)[0]
    check("el lote sigue intacto", tuple(intacto) == ("draft", 0), tuple(intacto))
    r = client.post(f"/api/v1/batches/{batch_id}/offer", headers=a, json={"transport_company_id": tc_id})
    check("la dueña pasa los permisos", r.status_code not in (401, 403, 404), f"{r.status_code} {r.text}")

    print("\n-- Responder un ítem (POST /api/v1/batches/{id}/items/{item}/respond) --")
    assign_items(batch_id, tc_id)
    items = [r[0] for r in q("select id::text from route_batch_items where batch_id=cast(:b as uuid) order by id", b=batch_id)]
    check("el lote tiene 2 ítems", len(items) == 2, items)
    respond = lambda item, headers, action: client.post(f"/api/v1/batches/{batch_id}/items/{item}/respond",
                                                        headers=headers, json={"action": action})
    expect("otro transportista", respond(items[0], other_carrier, "accept"), 403)
    expect("la empresa dueña del lote (no es transportista)", respond(items[0], a, "accept"), 403)

    set_profile = """update holding_user_profiles set profile_id=(select id from profiles where code=:code)
                     where holding_user_id in (select h.id from holding_users h join users u on u.id=h.user_id where u.email=:e)"""
    def carrier_profile(code):
        with Session(main.engine) as db:
            assert db.execute(text(set_profile), {"code": code, "e": EMAIL["t"]}).rowcount == 1
            db.commit()

    carrier_profile("transport_viewer")
    for item, action in zip(items, ("accept", "reject")):
        expect(f"transportista Solo Lectura intenta {action}", respond(item, t, action), 403)
    carrier_profile("transport_admin")
    assign_items(batch_id, tc_id)
    expect("acción inventada", respond(items[0], t, "borrar"), 400)
    expect("el transportista acepta", respond(items[0], t, "accept"), 200)
    expect("el transportista rechaza", respond(items[1], t, "reject"), 200)

    print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS")
finally:
    print("--- Limpieza ---")
    with Session(main.engine) as db:
        run = lambda sql, **p: db.execute(text(sql), p)
        users = [r[0] for r in run("select id from users where email like 'lote.%'").all()]
        hu = [r[0] for r in run("select id from holding_users where user_id = any(cast(:u as uuid[]))", u=users).all()]
        tcs = [r[0] for r in run("select transport_company_id from transport_applications where admin_email like 'lote.%' and transport_company_id is not null").all()]
        holdings = [r[0] for r in run("select distinct holding_id from holding_users where id = any(cast(:h as uuid[]))", h=hu).all()]
        cids = [c["company_id"] for c in companies]
        routes = [r[0] for r in run("select id from route_headers where company_id = any(cast(:c as uuid[]))", c=cids).all()]
        batches = [r[0] for r in run("select id from route_batches where company_id = any(cast(:c as uuid[]))", c=cids).all()]
        ids = [str(x) for x in users + hu + tcs + routes + batches] + cids + apps["transport"] + apps["company"]
        run("delete from notifications where user_id = any(cast(:u as uuid[])) or entity_id::text = any(cast(:i as text[]))", u=users, i=ids)
        run("delete from route_batch_items where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_batches where company_id = any(cast(:c as uuid[]))", c=cids)
        run("delete from shipment_items where route_detail_id in (select id from route_details where route_header_id = any(cast(:r as uuid[])))", r=routes)
        run("delete from route_details where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_headers where id = any(cast(:r as uuid[]))", r=routes)
        for t_ in ("holding_user_profiles", "holding_user_companies"):
            run(f"delete from {t_} where holding_user_id = any(cast(:h as uuid[]))", h=hu)
        run("delete from holding_users where id = any(cast(:h as uuid[]))", h=hu)
        run("delete from transport_company_admins where user_id = any(cast(:u as uuid[]))", u=users)
        run("delete from transport_applications where admin_email like 'lote.%'")
        run("delete from company_applications where admin_email like 'lote.%'")
        run("delete from transport_companies where id = any(cast(:t as uuid[]))", t=tcs)
        for c in companies:
            run("delete from audit_logs where company_id=:c", c=c["company_id"])
            run("delete from warehouses where company_id=:c", c=c["company_id"])
            run("delete from companies where id=:c", c=c["company_id"])
        run("delete from holdings where id = any(cast(:h as uuid[])) and name like 'Lote %'", h=holdings)
        run("delete from audit_logs where changed_by_user_id = any(cast(:u as uuid[])) or record_id::text = any(cast(:i as text[]))",
            u=users, i=ids)
        run("delete from users where id = any(cast(:u as uuid[]))", u=users)
        run("ALTER TABLE profile_change_history DISABLE TRIGGER trg_profile_change_history_rows")
        run("delete from profile_change_history where target_user_email like 'lote.%'")
        run("ALTER TABLE profile_change_history ENABLE TRIGGER trg_profile_change_history_rows")
        db.commit()
        left = run("""select (select count(*) from users where email like 'lote.%'), (select count(*) from companies where name like 'Lote %'),
                             (select count(*) from transport_companies where name like 'Lote %'), (select count(*) from holdings where name like 'Lote %')""").one()
    print("   datos de prueba eliminados; restos:", tuple(left))

sys.exit(1 if fallos else 0)
