"""
Control de acceso en los endpoints que antes solo pedían iniciar sesión: rutas, conductores,
incidencias, catálogos, perfiles y mensajes. Usa la base real y limpia lo que crea.

    cd C:\\Claude\\muevo-backend
    .venv\\Scripts\\python test_accesos.py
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
NAMES = ("a", "b", "t1", "t2", "solover", "tviewer", "d1", "d1b", "d2", "dx")
EMAIL = {k: f"acc.{k}.{stamp}@example.test" for k in NAMES}
PW = "ClaveSegura1"
apps, companies, vtypes = {"transport": [], "company": []}, [], []


def new_warehouse(key, n, muevo):
    body = {"company_name": f"Acc Bodega {key}", "legal_name": f"Acc Bodega {key} LLC", "tax_id": f"{stamp[-8:]}{n}",
            "service_types": ["mensajeria"], "contact_name": "Acc", "contact_email": EMAIL[key], "contact_phone": "+1 407 555 0100",
            "address_line1": "1 Main St", "city": "Orlando", "state": "FL", "warehouse_name": "Almacen Acc",
            "warehouse_address_line1": "2 Main St", "warehouse_city": "Orlando", "warehouse_state": "FL",
            "admin_full_name": f"Acc {key}", "admin_email": EMAIL[key], "admin_password": PW}
    app_id = need("registro bodega", client.post("/api/v1/warehouse/register", json=body), 201)["id"]
    apps["company"].append(app_id)
    ids = need("aprobar bodega", client.post(f"/api/v1/admin/company-applications/{app_id}/approve", headers=muevo), 200)
    companies.append(ids)
    return ids


def new_carrier(key, n, muevo):
    body = {"company_name": f"Acc Transporte {key}", "legal_name": f"Acc Transporte {key} LLC", "tax_id": f"{stamp[-8:]}{n}",
            "dot_number": "1234567", "mc_number": None, "insurance_policy_number": "P-1", "insurance_expires": "2031-01-31",
            "service_modes": ["mensajeria"], "fleet_size": 1, "contact_name": "Acc", "contact_email": EMAIL[key],
            "contact_phone": "+1 407 555 0101", "city": "Orlando", "state": "FL", "admin_full_name": f"Acc {key}",
            "admin_email": EMAIL[key], "admin_password": PW}
    app_id = need("registro transporte", client.post("/api/v1/transport/register", json=body), 201)["id"]
    apps["transport"].append(app_id)
    return need("aprobar transporte", client.post(f"/api/v1/admin/transport-applications/{app_id}/approve", headers=muevo),
                200)["transport_company_id"]


def new_user(db, key):
    user = main.User(id=uuid.uuid4(), email=EMAIL[key], full_name=f"Acc {key}", is_active=True,
                     hashed_password=main.hash_password(PW), role=main.UserRole.DRIVER)
    db.add(user)
    db.flush()
    return user


def new_driver(key, tc_id, approved=True):
    with Session(main.engine) as db:
        driver = main.Driver(id=uuid.uuid4(), user_id=new_user(db, key).id, transport_company_id=uuid.UUID(tc_id),
                             is_online=True, is_approved=approved)
        db.add(driver)
        db.commit()
        return str(driver.id)


def set_route(route_id, tc_id, driver_id=None, status="PUBLISHED"):
    """Deja la ruta en un estado conocido antes de cada intento que la modifica."""
    with Session(main.engine) as db:
        route = db.get(main.RouteHeader, uuid.UUID(route_id))
        route.transport_company_id = uuid.UUID(tc_id)
        route.driver_id = uuid.UUID(driver_id) if driver_id else None
        route.status = main.RouteStatus[status]
        route.actual_start = route.actual_end = None
        db.commit()


def route_state(route_id):
    return tuple(q("select status::text, transport_company_id::text, driver_id::text from route_headers where id=cast(:r as uuid)",
                   r=route_id)[0])


def cleanup():
    """Borra por patrón, así también se lleva los restos de una corrida interrumpida."""
    with Session(main.engine) as db:
        run = lambda sql, **p: db.execute(text(sql), p)
        users = [r[0] for r in run("select id from users where email like 'acc.%'").all()]
        hu = [r[0] for r in run("select id from holding_users where user_id = any(cast(:u as uuid[]))", u=users).all()]
        tcs = [r[0] for r in run("select transport_company_id from transport_applications where admin_email like 'acc.%' and transport_company_id is not null").all()]
        holdings = [r[0] for r in run("select distinct holding_id from holding_users where id = any(cast(:h as uuid[]))", h=hu).all()]
        found = run("select id::text, holding_id::text from companies where name like 'Acc Bodega %'").all()
        cids = [c for c, _ in found]
        app_ids = [r[0] for r in run("""select id::text from transport_applications where admin_email like 'acc.%'
                   union select id::text from company_applications where admin_email like 'acc.%'""").all()]
        vtypes = [r[0] for r in run("select id::text from vehicle_types where code like 'tacc\\_%'").all()]
        routes = [r[0] for r in run("select id from route_headers where company_id = any(cast(:c as uuid[]))", c=cids).all()]
        batches = [r[0] for r in run("select id from route_batches where company_id = any(cast(:c as uuid[]))", c=cids).all()]
        incidents = [r[0] for r in run("select id from incidents where reported_by_user_id = any(cast(:u as uuid[])) or route_header_id = any(cast(:r as uuid[]))", u=users, r=routes).all()]
        ids = [str(x) for x in users + hu + tcs + routes + batches + incidents] + cids + vtypes + app_ids
        run("delete from notifications where user_id = any(cast(:u as uuid[])) or entity_id::text = any(cast(:i as text[]))", u=users, i=ids)
        run("delete from incidents where id = any(cast(:i as uuid[]))", i=incidents)
        run("delete from deliveries where route_detail_id in (select id from route_details where route_header_id = any(cast(:r as uuid[])))", r=routes)
        run("delete from route_batch_items where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_batches where company_id = any(cast(:c as uuid[]))", c=cids)
        run("delete from shipment_items where route_detail_id in (select id from route_details where route_header_id = any(cast(:r as uuid[])))", r=routes)
        run("delete from route_details where route_header_id = any(cast(:r as uuid[]))", r=routes)
        run("delete from route_headers where id = any(cast(:r as uuid[]))", r=routes)
        run("delete from drivers where user_id = any(cast(:u as uuid[]))", u=users)
        for t in ("holding_user_profiles", "holding_user_companies"):
            run(f"delete from {t} where holding_user_id = any(cast(:h as uuid[]))", h=hu)
        run("delete from holding_users where id = any(cast(:h as uuid[]))", h=hu)
        run("delete from transport_company_admins where user_id = any(cast(:u as uuid[]))", u=users)
        run("delete from transport_applications where admin_email like 'acc.%'")
        run("delete from company_applications where admin_email like 'acc.%'")
        run("delete from transport_companies where id = any(cast(:t as uuid[]))", t=tcs)
        for cid, _ in found:
            run("delete from audit_logs where company_id=:c", c=cid)
            run("delete from warehouses where company_id=:c", c=cid)
            run("delete from companies where id=:c", c=cid)
        run("delete from holdings where id = any(cast(:h as uuid[])) and name like 'Acc %'", h=holdings + [h for _, h in found])
        run("delete from vehicle_types where code like 'tacc\\_%'")
        run("delete from audit_logs where changed_by_user_id = any(cast(:u as uuid[])) or record_id::text = any(cast(:i as text[]))",
            u=users, i=ids)
        run("delete from users where id = any(cast(:u as uuid[]))", u=users)
        run("ALTER TABLE profile_change_history DISABLE TRIGGER trg_profile_change_history_rows")
        run("delete from profile_change_history where target_user_email like 'acc.%'")
        run("ALTER TABLE profile_change_history ENABLE TRIGGER trg_profile_change_history_rows")
        db.commit()
        left = run("""select (select count(*) from users where email like 'acc.%'), (select count(*) from companies where name like 'Acc %'),
                             (select count(*) from transport_companies where name like 'Acc %'), (select count(*) from holdings where name like 'Acc %'),
                             (select count(*) from vehicle_types where code like 'tacc\\_%')""").one()
    print("   datos de prueba eliminados; restos:", tuple(left))


cleanup()
try:
    muevo = login("admin@muevo.app")
    A = new_warehouse("a", 1, muevo)
    B = new_warehouse("b", 2, muevo)
    t1_id, t2_id = new_carrier("t1", 3, muevo), new_carrier("t2", 4, muevo)

    with Session(main.engine) as db:
        # Usuario de A que solo puede ver
        hu = main.HoldingUser(id=uuid.uuid4(), holding_id=uuid.UUID(A["holding_id"]), user_id=new_user(db, "solover").id,
                              role="operator", is_super_admin=False, is_active=True)
        db.add(hu)
        db.flush()
        db.add(main.HoldingUserCompany(id=uuid.uuid4(), holding_user_id=hu.id, company_id=uuid.UUID(A["company_id"]),
                                       can_view=True, can_operate=False))
        # Usuario de T1 con perfil Solo Lectura de Transporte
        tviewer = new_user(db, "tviewer")
        db.add(main.TransportCompanyAdmin(id=uuid.uuid4(), transport_company_id=uuid.UUID(t1_id), user_id=tviewer.id,
                                          is_primary=False))
        base = db.execute(text("select holding_id from holding_users h join users u on u.id=h.user_id where u.email=:e"),
                          {"e": EMAIL["t1"]}).scalar_one()
        thu = main.HoldingUser(id=uuid.uuid4(), holding_id=base, user_id=tviewer.id, role="operator",
                               is_super_admin=False, is_active=True)
        db.add(thu)
        db.flush()
        profile = db.execute(text("select id from profiles where code='transport_viewer'")).scalar_one()
        db.add(main.HoldingUserProfile(id=uuid.uuid4(), holding_user_id=thu.id, profile_id=profile))
        db.commit()

    d1, d1b = new_driver("d1", t1_id), new_driver("d1b", t1_id)
    d2, dx = new_driver("d2", t2_id), new_driver("dx", t1_id, approved=False)
    H = {k: login(EMAIL[k], PW) for k in NAMES}
    HA = {**H["a"], "X-Company-ID": A["company_id"]}

    stop = lambda n: {"destino": f"Cliente {n}", "direccion": f"{n} Orange Ave", "ciudad": "Orlando", "estado": "FL",
                      "lat": 28.54 + n / 1000, "lng": -81.38, "peso_lbs": 5, "volumen_ft3": 1, "hora_limite": "17:00"}
    plan = need("planificar", client.post("/api/v1/warehouse/batches/plan", headers=HA, json={
        "service_type": "mensajeria", "vehicle_type": "furgoneta", "peso_max_lbs": 2000, "volumen_max_ft3": 200,
        "max_stops_per_route": 2, "paradas": [stop(n) for n in (1, 2, 3, 4)]}), 200)
    r1, r2 = need("crear lote", client.post("/api/v1/warehouse/batches/confirm", headers=HA, json={
        "nombre": "Lote Accesos", "fecha": "2031-03-10", "vehicle_type": "furgoneta", "service_type": "mensajeria",
        "scheduled_start": "08:00", "scheduled_end": "17:00", "grupos": plan["rutas"]}), 201)["route_ids"]
    stops = lambda r: [x[0] for x in q("select id::text from route_details where route_header_id=cast(:r as uuid) order by sequence_order", r=r)]

    print("\n-- Ver una ruta --")
    set_route(r1, t1_id)
    for label, who, status in (("otra compañía", H["b"], 404), ("otro transportista", H["t2"], 404),
                               ("conductor de otro transportista", H["d2"], 404), ("conductor sin aprobar", H["dx"], 404),
                               ("la compañía", H["a"], 200), ("el transportista", H["t1"], 200),
                               ("conductor del transportista", H["d1"], 200), ("admin de Muevo", muevo, 200)):
        expect(label, client.get(f"/api/v1/routes/{r1}", headers=who), status)

    print("\n-- Tomar una ruta --")
    for label, who, status in (("conductor de otro transportista", H["d2"], 404), ("conductor sin aprobar", H["dx"], 403),
                               ("la compañía (no es conductor)", H["a"], 403)):
        set_route(r1, t1_id)
        expect(label, client.post(f"/api/v1/routes/{r1}/accept", headers=who), status)
    set_route(r1, t1_id, d1)
    expect("ruta ya asignada a un compañero", client.post(f"/api/v1/routes/{r1}/accept", headers=H["d1b"]), 403)
    set_route(r1, t1_id)
    expect("conductor del transportista", client.post(f"/api/v1/routes/{r1}/accept", headers=H["d1"]), 200)

    print("\n-- Iniciar una ruta --")
    for label, who, status in (("la compañía", H["a"], 403), ("conductor de otro transportista", H["d2"], 404),
                               ("un compañero del asignado", H["d1b"], 403), ("conductor sin aprobar", H["dx"], 403)):
        set_route(r1, t1_id, d1, "ASSIGNED")
        expect(label, client.post(f"/api/v1/routes/{r1}/start", headers=who), status)
    set_route(r1, t1_id, d1, "ASSIGNED")
    expect("el conductor asignado", client.post(f"/api/v1/routes/{r1}/start", headers=H["d1"]), 200)
    set_route(r2, t1_id, None, "ASSIGNED")
    expect("ruta sin conductor: la inicia uno de la flota", client.post(f"/api/v1/routes/{r2}/start", headers=H["d1b"]), 200)
    check("y queda como su conductor", route_state(r2)[2] == d1b, route_state(r2))

    print("\n-- Entregar una parada --")
    pod = {"pod_type": "signature", "signer_name": "Cliente"}
    set_route(r1, t1_id, d1, "IN_PROGRESS")
    own, other = stops(r1)[0], stops(r2)[0]
    for label, who, status in (("conductor de otro transportista", H["d2"], 404), ("un compañero del asignado", H["d1b"], 403),
                               ("la compañía (no es conductor)", H["a"], 403)):
        expect(label, client.post(f"/api/v1/routes/{r1}/stops/{own}/complete", headers=who, json=pod), status)
    expect("parada de otra ruta", client.post(f"/api/v1/routes/{r1}/stops/{other}/complete", headers=H["d1"], json=pod), 404)
    expect("el conductor asignado", client.post(f"/api/v1/routes/{r1}/stops/{own}/complete", headers=H["d1"], json=pod), 200)

    print("\n-- Avisar al conductor --")
    notify = f"/api/v1/routes/{r1}/notify-driver"
    for label, who, status in (("otra compañía", H["b"], 404), ("otro transportista", H["t2"], 404),
                               ("conductor cualquiera", H["d2"], 404), ("usuario de A que solo puede ver", H["solover"], 404),
                               ("transportista Solo Lectura", H["tviewer"], 403),
                               ("el transportista", H["t1"], 200), ("la compañía", H["a"], 200)):
        expect(label, client.post(notify, headers=who), status)

    print("\n-- Incidencias --")
    itype = q("select id::text from incident_types where code='traffic_delay'")[0][0]
    body = {"incident_type_id": itype, "route_header_id": r1, "title": "Prueba accesos", "description": "temporal"}
    for label, who in (("otra compañía", H["b"]), ("otro transportista", H["t2"]), ("conductor de otro transportista", H["d2"])):
        expect(f"reportar: {label}", client.post("/api/v1/incidents", headers=who, json=body), 404)
    expect("reportar: parada ajena sin indicar ruta", client.post("/api/v1/incidents", headers=H["b"], json={
        **body, "route_header_id": None, "route_detail_id": own}), 404)
    expect("reportar: transportista Solo Lectura", client.post("/api/v1/incidents", headers=H["tviewer"], json=body), 403)
    expect("reportar: usuario de A que solo puede ver", client.post("/api/v1/incidents", headers=H["solover"], json=body), 404)
    inc = need("reportar (conductor)", client.post("/api/v1/incidents", headers=H["d1"], json=body), 201)["incident_id"]
    expect("reportar: la compañía", client.post("/api/v1/incidents", headers=H["a"], json=body), 201)

    listed = lambda who, extra="": [i["id"] for i in client.get("/api/v1/incidents" + extra, headers=who).json()]
    for label, who, sees in (("otra compañía", H["b"], False), ("otro transportista", H["t2"], False),
                             ("la compañía", H["a"], True), ("el transportista", H["t1"], True),
                             ("el conductor", H["d1"], True), ("admin de Muevo", muevo, True)):
        check(f"listar: {label} {'la ve' if sees else 'no la ve'}", (inc in listed(who)) is sees)
    check("listar por ruta ajena no devuelve nada", listed(H["b"], f"?route_id={r1}") == [])

    status_url = f"/api/v1/incidents/{inc}/status"
    under = {"status": "under_review", "resolution_notes": "x"}
    for label, who, status in (("otra compañía", H["b"], 404), ("otro transportista", H["t2"], 404),
                               ("el conductor", H["d1"], 404), ("usuario de A que solo puede ver", H["solover"], 404),
                               ("transportista Solo Lectura", H["tviewer"], 403)):
        with Session(main.engine) as db:
            db.execute(text("update incidents set status='open' where id=cast(:i as uuid)"), {"i": inc})
            db.commit()
        expect(f"cambiar estado: {label}", client.patch(status_url, headers=who, json=under), status)
    with Session(main.engine) as db:
        db.execute(text("update incidents set status='open' where id=cast(:i as uuid)"), {"i": inc})
        db.commit()
    expect("cambiar estado: la compañía", client.patch(status_url, headers=H["a"], json=under), 200)
    expect("cambiar estado: el transportista", client.patch(status_url, headers=H["t1"],
           json={"status": "resolved", "resolution_notes": "x"}), 200)

    print("\n-- Catálogo de tipos de vehículo --")
    vt = lambda n: {"code": f"tacc_{n}_{stamp}", "name": f"Acc {n}"}
    for label, key in (("admin de una compañía", "a"), ("conductor", "d1")):
        r = client.post("/api/v1/vehicle-types", headers=H[key], json=vt(key))
        if r.status_code == 201:
            vtypes.append(r.json()["id"])
        expect(f"crear: {label}", r, 403)
    created = need("crear tipo (Muevo)", client.post("/api/v1/vehicle-types", headers=muevo, json=vt("m")), 201)["id"]
    vtypes.append(created)
    expect("editar: conductor", client.patch(f"/api/v1/vehicle-types/{created}", headers=H["d1"], json={"name": "x"}), 403)
    expect("editar: admin de Muevo", client.patch(f"/api/v1/vehicle-types/{created}", headers=muevo, json={"name": "y"}), 200)
    expect("leer sigue abierto", client.get("/api/v1/vehicle-types", headers=H["d1"]), 200)

    print("\n-- Perfiles y catálogo de permisos --")
    hu_a = q("select h.id::text from holding_users h join users u on u.id=h.user_id where u.email=:e", e=EMAIL["a"])[0][0]
    url = f"/api/v1/admin/users/{hu_a}/profiles"
    expect("perfiles ajenos: otra compañía", client.get(url, headers=H["b"]), 403)
    expect("perfiles ajenos: conductor", client.get(url, headers=H["d1"]), 403)
    expect("perfiles propios", client.get(url, headers=H["a"]), 200)
    expect("perfiles: admin de Muevo", client.get(url, headers=muevo), 200)
    for name in ("modules", "actions", "permissions", "profiles"):
        expect(f"{name}: conductor", client.get(f"/api/v1/admin/{name}", headers=H["d1"]), 403)
        expect(f"{name}: admin de Muevo", client.get(f"/api/v1/admin/{name}", headers=muevo), 200)

    print("\n-- Mensajes y conductores cercanos --")
    expect("mensajes: conductor", client.get("/api/v1/messages", headers=H["d1"]), 403)
    expect("mensajes: transportista", client.get("/api/v1/messages", headers=H["t1"]), 403)
    expect("mensajes: la compañía", client.get("/api/v1/messages?all=true", headers=H["a"]), 200)
    expect("mensajes: admin de Muevo", client.get("/api/v1/messages", headers=muevo), 200)
    expect("cercanos: compañía", client.get("/api/v1/drivers/nearby", headers=H["a"]), 403)
    expect("cercanos: conductor", client.get("/api/v1/drivers/nearby", headers=H["d1"]), 403)
    r = client.get("/api/v1/drivers/nearby", headers=H["t1"])
    seen = {x["id"] for x in r.json()} if r.status_code == 200 else set()
    check("el transportista ve solo su flota", r.status_code == 200 and d1 in seen and d2 not in seen, f"{r.status_code} {seen}")

    print("\n-- Datos de prueba (/dev/seed) --")
    os.environ.pop("MUEVO_DEV_SEED", None)
    before = q("select count(*) from users")[0][0]
    for path in ("seed", "seed-routes"):
        expect(f"sin MUEVO_DEV_SEED, /dev/{path}", client.post(f"/api/v1/dev/{path}"), 404)
    check("no se creó ningún usuario", q("select count(*) from users")[0][0] == before)
    os.environ["MUEVO_DEV_SEED"] = "1"
    try:
        main.require_dev_seed()      # se comprueba el control sin sembrar datos en la base
        check("con MUEVO_DEV_SEED=1 el control deja pasar", True)
    except main.HTTPException as e:
        check("con MUEVO_DEV_SEED=1 el control deja pasar", False, e.detail)
    finally:
        del os.environ["MUEVO_DEV_SEED"]

    print("\nTODO OK" if not fallos else f"\n{len(fallos)} FALLOS")
finally:
    print("--- Limpieza ---")
    cleanup()

sys.exit(1 if fallos else 0)
