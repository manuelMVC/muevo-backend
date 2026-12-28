"""
models.py — Muevo B2B
======================
Modelos de base de datos PostgreSQL con SQLAlchemy ORM.

Tablas principales:
  users          → usuarios (conductores + admins corporativos)
  drivers        → perfil extendido del conductor
  vehicles       → vehículos registrados por conductor
  certifications → permisos y documentos del conductor
  companies      → clientes corporativos B2B
  contracts      → contratos entre empresa y Muevo
  routes         → rutas programadas multi-parada
  stops          → paradas individuales de cada ruta
  deliveries     → confirmaciones de entrega (PoD)
  earnings       → liquidaciones financieras por ruta
  driver_metrics → métricas de eficiencia del conductor

Correr migraciones:
  alembic init alembic
  alembic revision --autogenerate -m "initial"
  alembic upgrade head
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
from enum import Enum as PyEnum
from typing import Optional

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey,
    Integer, Numeric, String, Text, JSON,
    Enum, UniqueConstraint, CheckConstraint, Index, event,
    BigInteger, Identity,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, Session, attributes
from sqlalchemy.sql import func

Base = declarative_base()

# ─── Helpers ──────────────────────────────────────────────────────────────────

def uuid_pk():
    """Primary key UUID generado automáticamente."""
    return Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

def timestamps():
    """Columnas created_at / updated_at automáticas."""
    return (
        Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
        Column("updated_at", DateTime(timezone=True), server_default=func.now(),
               onupdate=func.now(), nullable=False),
    )

# ─── Enums ────────────────────────────────────────────────────────────────────

class UserRole(str, PyEnum):
    DRIVER        = "driver"
    CORP_ADMIN    = "corp_admin"      # admin de empresa cliente
    MUEVO_ADMIN   = "muevo_admin"     # admin interno Muevo
    DISPATCHER    = "dispatcher"      # despachador de rutas

class VehicleType(str, PyEnum):
    MOTO          = "moto"
    SEDAN         = "sedan"
    FURGONETA     = "furgoneta"
    FURGON        = "furgon"          # furgón de carga

class ServiceMode(str, PyEnum):
    MENSAJERIA    = "mensajeria"      # documentos / paquetes
    LOGISTICA     = "logistica"       # almacén / carga / palets
    EMPLEADOS     = "empleados"       # transporte corporativo
    PAQUETERIA    = "paqueteria"      # paquetes medianos / e-commerce
    MIXTO         = "mixto"

class RouteStatus(str, PyEnum):
    DRAFT              = "draft"              # en preparación por el despachador
    PUBLISHED          = "published"          # visible para conductores
    ASSIGNED           = "assigned"           # conductor asignado, pendiente inicio
    IN_PROGRESS        = "in_progress"        # ruta activa
    INCIDENT_REPORTED  = "incident_reported"  # pausada por incidencia activa
    COMPLETED          = "completed"          # todas las paradas confirmadas
    CANCELLED          = "cancelled"
    FAILED             = "failed"             # no completada por fuerza mayor

class BatchStatus(str, PyEnum):
    DRAFT                = "draft"
    APPROVED             = "approved"
    PARTIALLY_ACCEPTED   = "partially_accepted"
    FULLY_ACCEPTED       = "fully_accepted"
    PARTIALLY_COMPLETED  = "partially_completed"
    COMPLETED            = "completed"
    CLOSED_WITH_INCIDENTS= "closed_with_incidents"
    CANCELLED            = "cancelled"
    EXPIRED              = "expired"

class BatchItemStatus(str, PyEnum):
    PENDING              = "pending"
    ACCEPTED             = "accepted"
    REJECTED             = "rejected"
    REASSIGNED           = "reassigned"
    COMPLETED            = "completed"
    CLOSED_WITH_INCIDENTS= "closed_with_incidents"

class IncidentStatus(str, PyEnum):
    OPEN         = "open"
    UNDER_REVIEW = "under_review"
    RESOLVED     = "resolved"
    UNRESOLVED   = "unresolved"

class IncidentSeverity(str, PyEnum):
    LOW      = "low"
    MEDIUM   = "medium"
    HIGH     = "high"
    CRITICAL = "critical"

class ReporterRole(str, PyEnum):
    DRIVER            = "driver"
    TRANSPORT_ADMIN   = "transport_admin"
    WAREHOUSE_ADMIN   = "warehouse_admin"

class ContractStatus(str, PyEnum):
    DRAFT              = "draft"               # en negociación, sin firmar
    PENDING_SIGNATURE  = "pending_signature"   # enviado, esperando firma
    ACTIVE             = "active"              # firmado y vigente
    SUSPENDED          = "suspended"           # pausado temporalmente (vuelve a active)
    EXPIRED            = "expired"             # venció sin renovación
    RENEWED            = "renewed"             # terminó, dio lugar a un contrato nuevo
    CANCELLED          = "cancelled"           # terminado antes de tiempo

class StopStatus(str, PyEnum):
    PENDING       = "pending"
    IN_TRANSIT    = "in_transit"      # conductor en camino a esta parada
    ARRIVED       = "arrived"         # llegó pero aún no confirma
    COMPLETED     = "completed"       # PoD capturado
    SKIPPED       = "skipped"         # omitida con justificación
    FAILED        = "failed"

class PodType(str, PyEnum):
    SIGNATURE     = "signature"
    PHOTO         = "photo"
    BOTH          = "both"
    QR_SCAN       = "qr_scan"
    PIN_CODE      = "pin_code"

class CertStatus(str, PyEnum):
    PENDING       = "pending"
    ACTIVE        = "active"
    EXPIRED       = "expired"
    REJECTED      = "rejected"

class PaymentStatus(str, PyEnum):
    PENDING       = "pending"
    PROCESSING    = "processing"
    PAID          = "paid"
    FAILED        = "failed"
    REFUNDED      = "refunded"

# ─── USERS ────────────────────────────────────────────────────────────────────

class User(Base):
    """
    Tabla base de usuarios. Sirve tanto a conductores como a
    administradores corporativos y staff de Muevo.
    """
    __tablename__ = "users"

    id                = uuid_pk()
    email             = Column(String(255), unique=True, nullable=False, index=True)
    phone             = Column(String(30), unique=True, nullable=True)
    full_name         = Column(String(255), nullable=False)
    avatar_initials   = Column(String(4),   nullable=True)
    avatar_url        = Column(String(512),  nullable=True)
    role              = Column(Enum(UserRole, values_callable=lambda obj: [e.value for e in obj]), nullable=False, default=UserRole.DRIVER)
    hashed_password   = Column(String(255), nullable=False)
    is_active         = Column(Boolean, default=True, nullable=False)
    is_verified       = Column(Boolean, default=False, nullable=False)
    preferred_language= Column(String(10), default="es", nullable=False)
    timezone          = Column(String(64),  default="America/New_York", nullable=False)
    created_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    last_login_at     = Column(DateTime(timezone=True), nullable=True)

    # Relaciones
    driver            = relationship("Driver",  back_populates="user",    uselist=False)
    company_admin     = relationship("CompanyAdmin", back_populates="user", uselist=False)
    transport_company_admin = relationship("TransportCompanyAdmin", back_populates="user", uselist=False)
    holding_user            = relationship("HoldingUser", back_populates="user", uselist=False)

    def __repr__(self):
        return f"<User {self.email} ({self.role})>"

# ─── DRIVERS ──────────────────────────────────────────────────────────────────

class Driver(Base):
    """
    Perfil extendido del conductor. Contiene métricas, estado online
    y la relación con sus certificaciones. Se asigna a rutas (route_headers.driver_id).
    """
    __tablename__ = "drivers"

    id                  = uuid_pk()
    user_id             = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"),
                                 unique=True, nullable=False)
    # Empresa de transporte a la que pertenece (el vehículo ya no lo vincula)
    transport_company_id = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id"), nullable=True)

    # Estado operativo
    is_online           = Column(Boolean, default=False, nullable=False)
    is_approved         = Column(Boolean, default=False, nullable=False)  # aprobado por Muevo
    current_lat         = Column(Float, nullable=True)
    current_lng         = Column(Float, nullable=True)
    last_location_at    = Column(DateTime(timezone=True), nullable=True)

    # Capacidades declaradas
    service_modes       = Column(ARRAY(String), nullable=False, default=list)
    # ["mensajeria", "logistica", "empleados"]

    # Métricas generales
    total_routes        = Column(Integer, default=0, nullable=False)
    completed_routes    = Column(Integer, default=0, nullable=False)
    cancelled_routes    = Column(Integer, default=0, nullable=False)
    avg_rating          = Column(Numeric(3, 2), default=5.00, nullable=False)
    total_earnings_net  = Column(Numeric(12, 2), default=0.00, nullable=False)
    total_km_driven     = Column(Numeric(10, 2), default=0.00, nullable=False)

    # Stripe para pagos al conductor
    stripe_account_id   = Column(String(255), nullable=True)
    stripe_onboarded    = Column(Boolean, default=False, nullable=False)

    created_at          = Column(DateTime(timezone=True), server_default=func.now())
    updated_at          = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    user                = relationship("User",          back_populates="driver")
    certifications      = relationship("Certification",  back_populates="driver", cascade="all, delete-orphan")
    routes              = relationship("Route",          back_populates="driver")
    earnings            = relationship("Earning",        back_populates="driver")
    metrics             = relationship("DriverMetric",   back_populates="driver", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_drivers_is_online", "is_online"),
        Index("ix_drivers_location",  "current_lat", "current_lng"),
    )


# ─── TRANSPORT COMPANIES — Empresas de transporte (modelo B2B2B) ──────────────

class TransportCompany(Base):
    """
    Empresa de transporte con flota propia. Reemplaza al modelo de
    conductor independiente: Muevo conecta clientes corporativos con
    empresas de transporte verificadas, no con personas individuales.
    """
    __tablename__ = "transport_companies"

    id                  = uuid_pk()
    name                 = Column(String(255), nullable=False)
    legal_name            = Column(String(255), nullable=True)
    tax_id                 = Column(String(50), nullable=True, unique=True)   # EIN

    # Verificación regulatoria (anti-fraude)
    dot_number              = Column(String(30), nullable=True)   # DOT number FMCSA
    mc_number                 = Column(String(30), nullable=True)   # MC number (broker/carrier authority)
    insurance_policy_number    = Column(String(100), nullable=True)
    insurance_expires            = Column(DateTime(timezone=True), nullable=True)
    is_verified                    = Column(Boolean, default=False, nullable=False)
    verified_at                      = Column(DateTime(timezone=True), nullable=True)
    verified_by                        = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    # Contacto
    contact_name                         = Column(String(255), nullable=True)
    contact_email                          = Column(String(255), nullable=True)
    contact_phone                            = Column(String(30), nullable=True)

    # Dirección base de operación
    address_line1                              = Column(String(255), nullable=True)
    city                                          = Column(String(100), nullable=True)
    state                                          = Column(String(50), nullable=True)
    zip_code                                        = Column(String(20), nullable=True)
    country                                             = Column(String(2), nullable=False, default="US", server_default="US")
    base_lat                                          = Column(Float, nullable=True)
    base_lng                                           = Column(Float, nullable=True)

    # Estado operativo
    is_active                                            = Column(Boolean, default=True, nullable=False)
    service_modes                                          = Column(ARRAY(String), nullable=False, default=list)
    # ["mensajeria", "logistica", "empleados"]

    # Métricas (usadas por el algoritmo de matching del dispatcher)
    total_routes                                             = Column(Integer, default=0, nullable=False)
    completed_routes                                          = Column(Integer, default=0, nullable=False)
    rejected_routes                                            = Column(Integer, default=0, nullable=False)
    avg_rating                                                  = Column(Numeric(3, 2), default=5.00, nullable=False)
    on_time_pct                                                  = Column(Numeric(5, 2), default=100.00, nullable=False)
    total_earnings_net                                             = Column(Numeric(14, 2), default=0.00, nullable=False)

    # Pagos
    stripe_account_id                                                = Column(String(255), nullable=True)
    stripe_onboarded                                                   = Column(Boolean, default=False, nullable=False)

    notes                                                                = Column(Text, nullable=True)
    created_at                                                            = Column(DateTime(timezone=True), server_default=func.now())
    updated_at                                                             = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    vehicles    = relationship("Vehicle", back_populates="transport_company", cascade="all, delete-orphan")
    admins      = relationship("TransportCompanyAdmin", back_populates="transport_company", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_tc_is_active",   "is_active"),
        Index("ix_tc_is_verified", "is_verified"),
        Index("ix_tc_location",     "base_lat", "base_lng"),
    )

    def __repr__(self):
        return f"<TransportCompany {self.name} verified={self.is_verified}>"

# ─── VEHICLES ─────────────────────────────────────────────────────────────────

class Vehicle(Base):
    """
    Vehículos registrados por la empresa de transporte (modelo B2B2B).
    Una empresa de transporte puede tener múltiples vehículos en su flota.
    El tipo de vehículo determina qué contratos corporativos puede ejecutar.
    El conductor no cuelga del vehículo: se asigna por ruta (route_headers.driver_id).
    """
    __tablename__ = "vehicles"

    id                   = uuid_pk()
    transport_company_id  = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id", ondelete="CASCADE"),
                                  nullable=True)
    is_active              = Column(Boolean, default=True, nullable=False)

    # Identificación
    vehicle_type_code = Column(String(60), ForeignKey("vehicle_types.code"), nullable=True)
    vehicle_type      = Column(Enum(VehicleType, values_callable=lambda obj: [e.value for e in obj]), nullable=False)
    make              = Column(String(100), nullable=False)   # Ford, Toyota...
    model             = Column(String(100), nullable=False)   # Transit, Camry...
    year              = Column(Integer,     nullable=False)
    color             = Column(String(50),  nullable=False)
    plate             = Column(String(20),  nullable=False, unique=True)
    vin               = Column(String(17),  nullable=True)

    # Capacidad de carga (relevante para logística)
    payload_kg        = Column(Numeric(8, 2), nullable=True)   # kg de carga máxima
    volume_m3         = Column(Numeric(6, 2), nullable=True)   # m³ útiles
    passenger_seats   = Column(Integer, default=1, nullable=False)

    # Eficiencia
    mpg               = Column(Numeric(6, 2), nullable=True)
    fuel_type         = Column(String(20), default="gasoline", nullable=False)
    # gasoline | diesel | electric | hybrid

    # Odómetro
    odometer_miles    = Column(Integer, default=0, nullable=False)
    odometer_updated_at = Column(DateTime(timezone=True), nullable=True)

    # Documentos
    insurance_url     = Column(String(512), nullable=True)
    insurance_expires = Column(DateTime(timezone=True), nullable=True)
    inspection_url    = Column(String(512), nullable=True)
    inspection_expires= Column(DateTime(timezone=True), nullable=True)
    registration_url  = Column(String(512), nullable=True)

    created_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    transport_company   = relationship("TransportCompany",  back_populates="vehicles")
    routes              = relationship("Route",             back_populates="vehicle")
    vehicle_type_config = relationship("VehicleTypeConfig", back_populates="vehicles",
                                       foreign_keys=[vehicle_type_code])

    __table_args__ = (
        Index("ix_vehicles_plate",     "plate"),
        CheckConstraint("year >= 2000 AND year <= 2030", name="ck_vehicle_year"),
    )

# ─── CERTIFICATIONS ───────────────────────────────────────────────────────────

class Certification(Base):
    """
    Permisos, licencias y certificaciones del conductor.
    Algunos contratos B2B requieren certificaciones específicas.
    """
    __tablename__ = "certifications"

    id                = uuid_pk()
    driver_id         = Column(UUID(as_uuid=True), ForeignKey("drivers.id", ondelete="CASCADE"),
                               nullable=False)

    cert_type         = Column(String(100), nullable=False)
    # cargo_license | merch_insurance | port_access | hazmat | inspection | cdl

    label             = Column(String(255), nullable=False)
    # "Licencia de transporte de carga", "Seguro de mercancía"...

    status            = Column(Enum(CertStatus, values_callable=lambda obj: [e.value for e in obj]), default=CertStatus.PENDING, nullable=False)
    document_url      = Column(String(512), nullable=True)   # S3 / Cloudflare R2
    issued_at         = Column(DateTime(timezone=True), nullable=True)
    expires_at        = Column(DateTime(timezone=True), nullable=True)
    issuing_authority = Column(String(255), nullable=True)
    notes             = Column(Text, nullable=True)

    # Revisión por staff Muevo
    reviewed_by       = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reviewed_at       = Column(DateTime(timezone=True), nullable=True)
    rejection_reason  = Column(Text, nullable=True)

    created_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    driver            = relationship("Driver", back_populates="certifications")

    __table_args__ = (
        Index("ix_certs_driver_id", "driver_id"),
        Index("ix_certs_expires",   "expires_at"),
    )

# ─── HOLDINGS ─────────────────────────────────────────────────────────────────

class HoldingType(str, PyEnum):
    SINGLE           = "single"            # holding con una sola compañía (default, 90% de clientes)
    MULTI_SUBSIDIARY = "multi_subsidiary"   # holding real con varias subsidiarias (EIN propios)
    FRANCHISE_GROUP  = "franchise_group"    # agrupación administrativa de franquicias independientes

class BillingMode(str, PyEnum):
    PER_COMPANY           = "per_company"            # cada compañía recibe su propia factura
    CONSOLIDATED           = "consolidated"            # una factura para el holding, desglosada por compañía
    CONSOLIDATED_SUMMARY   = "consolidated_summary"    # una factura, solo el total

class Holding(Base):
    """
    Capa superior a Company. TODA compañía pertenece siempre a un holding,
    incluso si ese holding contiene una sola compañía (holding_type='single_entity').
    Esto elimina lógica condicional: el sistema nunca pregunta "¿tiene holding?".
    Los campos de esta clase reflejan EXACTAMENTE las columnas creadas por la
    migración 002_holdings_warehouses.py — no agregar campos sin migrar primero.
    """
    __tablename__ = "holdings"

    id                       = uuid_pk()
    name                     = Column(String(255), nullable=False)
    legal_name               = Column(String(255), nullable=True)
    tax_id                   = Column(String(50), nullable=True, unique=True)  # EIN del holding, si aplica

    holding_type             = Column(String(30), nullable=False, default="single_entity")
    # single_entity | parent_subsidiary | franchise_group

    billing_mode             = Column(String(20), nullable=False, default="per_company")
    # per_company | consolidated | consolidated_simple

    billing_email            = Column(String(255), nullable=True)
    payment_terms_days       = Column(Integer, default=30, nullable=False)
    stripe_customer_id       = Column(String(255), nullable=True)
    credit_limit             = Column(Numeric(14, 2), default=0.00, nullable=False)

    # Contacto del holding (admin master — ve todas las subsidiarias)
    primary_contact_name     = Column(String(255), nullable=True)
    primary_contact_email    = Column(String(255), nullable=True)
    primary_contact_phone    = Column(String(30),  nullable=True)

    # Configuración heredada por defecto a todas las companies del holding
    default_allowed_modes    = Column(ARRAY(String), nullable=False, default=list)
    default_required_certs   = Column(ARRAY(String), nullable=False, default=list)

    industry                 = Column(String(100), nullable=True)
    country                  = Column(String(50), default="US", nullable=False)
    is_active                = Column(Boolean, default=True, nullable=False)
    logo_url                 = Column(String(512), nullable=True)
    notes                    = Column(Text, nullable=True)

    created_at               = Column(DateTime(timezone=True), server_default=func.now())
    updated_at                = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    companies                 = relationship("Company",     back_populates="holding")
    holding_users              = relationship("HoldingUser", back_populates="holding", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Holding {self.name} ({self.holding_type})>"


class HoldingRole(str, PyEnum):
    MASTER_ADMIN  = "master_admin"   # ve y gestiona todas las compañías del holding
    BILLING_ADMIN = "billing_admin"  # solo facturación consolidada
    VIEWER        = "viewer"         # solo lectura de reportes agregados

class HoldingUser(Base):
    """
    Usuario perteneciente a un holding. Puede tener acceso granular a
    una o más compañías del holding, con permisos distintos por compañía.
    """
    __tablename__ = "holding_users"

    id              = uuid_pk()
    holding_id      = Column(UUID(as_uuid=True), ForeignKey("holdings.id", ondelete="CASCADE"), nullable=False)
    user_id         = Column(UUID(as_uuid=True), ForeignKey("users.id",    ondelete="CASCADE"), nullable=False)

    role            = Column(String(30), nullable=False, default="operator")
    # super_admin | admin | operator | viewer

    is_super_admin  = Column(Boolean, default=False, nullable=False)
    is_active       = Column(Boolean, default=True,  nullable=False)

    # Legacy — mantenidos por compatibilidad
    can_create_companies          = Column(Boolean, default=False, nullable=False)
    can_view_consolidated_billing = Column(Boolean, default=True,  nullable=False)

    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    holding         = relationship("Holding", back_populates="holding_users")
    user            = relationship("User", back_populates="holding_user")
    company_access  = relationship("HoldingUserCompany", back_populates="holding_user",
                                   cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("holding_id", "user_id", name="uq_holding_user"),
    )


class HoldingUserCompany(Base):
    """
    Acceso granular de un HoldingUser a una Company específica.
    Permisos:
      can_view    — ver rutas, reportes, facturación de esa compañía
      can_operate — crear rutas, usar dispatcher, subir CSV
      can_invoice — ver y descargar facturas
      is_admin    — gestionar usuarios del holding para esa compañía
    """
    __tablename__ = "holding_user_companies"

    id              = uuid_pk()
    holding_user_id = Column(UUID(as_uuid=True), ForeignKey("holding_users.id", ondelete="CASCADE"), nullable=False)
    company_id      = Column(UUID(as_uuid=True), ForeignKey("companies.id",     ondelete="CASCADE"), nullable=False)

    can_view        = Column(Boolean, default=True,  nullable=False)
    can_operate     = Column(Boolean, default=False, nullable=False)
    can_invoice     = Column(Boolean, default=False, nullable=False)
    is_admin        = Column(Boolean, default=False, nullable=False)

    granted_at      = Column(DateTime(timezone=True), server_default=func.now())
    granted_by_id   = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    holding_user    = relationship("HoldingUser", back_populates="company_access")
    company         = relationship("Company",     foreign_keys=[company_id])
    granted_by      = relationship("User",        foreign_keys=[granted_by_id])

    __table_args__ = (
        UniqueConstraint("holding_user_id", "company_id", name="uq_holding_user_company"),
        Index("ix_huc_holding_user_id", "holding_user_id"),
        Index("ix_huc_company_id",      "company_id"),
    )

# ─── COMPANIES ────────────────────────────────────────────────────────────────

class Company(Base):
    """
    Clientes corporativos B2B — empresas que contratan rutas con Muevo.
    Siempre pertenece a un Holding (holding_id NOT NULL) — ver Holding arriba.
    """
    __tablename__ = "companies"

    id                = uuid_pk()
    holding_id        = Column(UUID(as_uuid=True), ForeignKey("holdings.id"), nullable=True)
    is_primary_company= Column(Boolean, default=True, nullable=False)
    # TRUE  -> única/principal company del holding (caso single_entity)
    # FALSE -> subsidiaria adicional dentro de un parent_subsidiary

    name              = Column(String(255), nullable=False)
    legal_name        = Column(String(255), nullable=True)
    tax_id            = Column(String(50),  nullable=True, unique=True)   # EIN en EEUU
    industry          = Column(String(100), nullable=True)
    # legal | logistics | tech | healthcare | retail...

    # Contacto principal
    contact_name      = Column(String(255), nullable=True)
    contact_email     = Column(String(255), nullable=True)
    contact_phone     = Column(String(30),  nullable=True)

    # Dirección
    address_line1     = Column(String(255), nullable=True)
    address_line2     = Column(String(255), nullable=True)
    city              = Column(String(100), nullable=True)
    state             = Column(String(50),  nullable=True)
    zip_code          = Column(String(20),  nullable=True)
    country           = Column(String(50),  default="US", nullable=False)

    # Configuración de servicios
    allowed_modes     = Column(ARRAY(String), nullable=False, default=list)
    # ["mensajeria", "logistica", "empleados"]
    required_certs    = Column(ARRAY(String), nullable=False, default=list)
    # Certificaciones que deben tener los conductores asignados

    # Límites de carga masiva (CSV) — NULL = usar el default global del sistema
    max_csv_rows          = Column(Integer, nullable=True)
    max_csv_file_size_mb  = Column(Integer, nullable=True)

    # Facturación
    billing_mode      = Column(String(20), default="inherit", nullable=False)
    # inherit | independent | consolidated
    billing_email     = Column(String(255), nullable=True)
    payment_terms_days= Column(Integer, default=30, nullable=False)  # Net 30
    stripe_customer_id= Column(String(255), nullable=True)
    credit_limit      = Column(Numeric(12, 2), default=0.00, nullable=False)

    is_active         = Column(Boolean, default=True, nullable=False)
    logo_url          = Column(String(512), nullable=True)
    notes             = Column(Text, nullable=True)

    created_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    holding           = relationship("Holding",      back_populates="companies")
    admins            = relationship("CompanyAdmin", back_populates="company", cascade="all, delete-orphan")
    routes            = relationship("Route",        back_populates="company")
    contracts         = relationship("Contract",     back_populates="company")
    warehouses        = relationship("Warehouse",    back_populates="company", cascade="all, delete-orphan")

# ─── COMPANY ADMINS ───────────────────────────────────────────────────────────

class CompanyAdmin(Base):
    """Usuarios administradores de una empresa cliente."""
    __tablename__ = "company_admins"

    id          = uuid_pk()
    company_id  = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    user_id     = Column(UUID(as_uuid=True), ForeignKey("users.id",     ondelete="CASCADE"), nullable=False)
    is_primary  = Column(Boolean, default=False, nullable=False)
    can_dispatch= Column(Boolean, default=True,  nullable=False)  # puede crear rutas
    can_invoice = Column(Boolean, default=False, nullable=False)  # puede ver facturas

    created_at  = Column(DateTime(timezone=True), server_default=func.now())

    company     = relationship("Company", back_populates="admins")
    user        = relationship("User",    back_populates="company_admin")

    __table_args__ = (
        UniqueConstraint("company_id", "user_id", name="uq_company_admin"),
    )

class TransportCompanyAdmin(Base):
    """Usuarios administradores de una empresa de transporte — gestionan
    flota, conductores, aceptación de rutas, y facturación de la empresa."""
    __tablename__ = "transport_company_admins"

    id                    = uuid_pk()
    transport_company_id = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id", ondelete="CASCADE"), nullable=False)
    user_id               = Column(UUID(as_uuid=True), ForeignKey("users.id",               ondelete="CASCADE"), nullable=False)
    is_primary            = Column(Boolean, default=False, nullable=False)
    can_accept_routes     = Column(Boolean, default=True,  nullable=False)  # aceptar/rechazar rutas ofrecidas
    can_manage_fleet      = Column(Boolean, default=True,  nullable=False)  # CRUD vehículos/conductores
    can_view_billing      = Column(Boolean, default=False, nullable=False)  # ver facturación consolidada

    created_at            = Column(DateTime(timezone=True), server_default=func.now())

    transport_company     = relationship("TransportCompany", back_populates="admins")
    user                  = relationship("User", back_populates="transport_company_admin")

    __table_args__ = (
        UniqueConstraint("transport_company_id", "user_id", name="uq_transport_company_admin"),
    )

# ─── WAREHOUSES ───────────────────────────────────────────────────────────────

class WarehouseType(str, PyEnum):
    DISTRIBUTION  = "distribution"
    RETAIL_STORE  = "retail_store"
    MEDICAL       = "medical"
    LEGAL_OFFICE  = "legal_office"
    MANUFACTURING = "manufacturing"
    EVENT_VENUE   = "event_venue"

class Warehouse(Base):
    """
    Almacén / sucursal de una compañía. Una Company puede tener N warehouses
    (modelo multi-almacén). El origin_warehouse_id de una ruta apunta aquí.
    """
    __tablename__ = "warehouses"

    id                    = uuid_pk()
    company_id            = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)

    code                  = Column(String(30),  nullable=False)   # código interno (ej: ORL-01)
    name                  = Column(String(255), nullable=False)
    warehouse_type        = Column(String(50), nullable=False, default="distribution")
    # distribution | retail_store | medical | legal_office | manufacturing | event_venue

    # Dirección
    address_line1         = Column(String(255), nullable=False)
    address_line2         = Column(String(255), nullable=True)
    city                  = Column(String(100), nullable=False)
    state                 = Column(String(50),  nullable=False)
    city_id               = Column(UUID(as_uuid=True), ForeignKey("cities.id", ondelete="SET NULL"), nullable=True)
    zip_code              = Column(String(20),  nullable=True)
    country               = Column(String(50),  default="US", nullable=False)
    lat                   = Column(Float, nullable=True)
    lng                   = Column(Float, nullable=True)

    # Contacto operativo
    contact_name          = Column(String(255), nullable=True)
    contact_phone         = Column(String(30),  nullable=True)
    contact_email         = Column(String(255), nullable=True)

    # Operación
    docks_count           = Column(Integer, default=1, nullable=False)
    operating_hours       = Column(JSONB, nullable=True)   # {"mon":"07:00-18:00", ...}
    default_wait_minutes  = Column(Integer, default=15, nullable=False)
    timezone              = Column(String(64), default="America/New_York", nullable=False)

    is_origin_default     = Column(Boolean, default=False, nullable=False)
    requires_appointment   = Column(Boolean, default=False, nullable=False)

    is_active             = Column(Boolean, default=True, nullable=False)
    notes                 = Column(Text, nullable=True)

    created_at            = Column(DateTime(timezone=True), server_default=func.now())
    updated_at            = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    company               = relationship("Company", back_populates="warehouses")
    warehouse_users       = relationship("WarehouseUser", back_populates="warehouse", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("company_id", "code", name="uq_warehouse_code"),
        Index("ix_warehouses_company_id", "company_id"),
        Index("ix_warehouses_city_state", "city", "state"),
        Index("ix_warehouses_location", "lat", "lng"),
    )

    def __repr__(self):
        return f"<Warehouse {self.code} — {self.name}>"


class WarehouseRole(str, PyEnum):
    OPERATOR   = "operator"
    SUPERVISOR = "supervisor"
    VIEWER     = "viewer"

class WarehouseUser(Base):
    """Usuario con acceso a un almacén específico (no a toda la compañía)."""
    __tablename__ = "warehouse_users"

    id                  = uuid_pk()
    warehouse_id        = Column(UUID(as_uuid=True), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False)
    user_id             = Column(UUID(as_uuid=True), ForeignKey("users.id",      ondelete="CASCADE"), nullable=False)
    role                = Column(String(30), nullable=False, default="operator")
    # operator | supervisor | viewer
    can_create_routes   = Column(Boolean, default=True,  nullable=False)
    can_approve_pod     = Column(Boolean, default=False, nullable=False)

    created_at          = Column(DateTime(timezone=True), server_default=func.now())

    warehouse           = relationship("Warehouse", back_populates="warehouse_users")
    user                = relationship("User")

    __table_args__ = (
        UniqueConstraint("warehouse_id", "user_id", name="uq_warehouse_user"),
    )

# ─── CONTRACTS ────────────────────────────────────────────────────────────────

class Contract(Base):
    """
    Contratos marco entre una empresa y Muevo.
    Define tarifas, SLAs y condiciones de servicio.
    """
    __tablename__ = "contracts"

    id                  = uuid_pk()
    company_id          = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)

    contract_number     = Column(String(50), unique=True, nullable=False)
    service_mode        = Column(Enum(ServiceMode, values_callable=lambda obj: [e.value for e in obj]), nullable=False)
    vehicle_type        = Column(Enum(VehicleType, values_callable=lambda obj: [e.value for e in obj]), nullable=True)  # None = cualquier tipo

    # Flujo de estado — ver ContractStatus para las transiciones válidas
    status              = Column(Enum(ContractStatus, values_callable=lambda obj: [e.value for e in obj]),
                                 default=ContractStatus.DRAFT, nullable=False)

    # Tarifas acordadas
    base_rate           = Column(Numeric(10, 2), nullable=False)    # tarifa base por ruta
    rate_per_km         = Column(Numeric(8, 4),  nullable=True)     # costo adicional por km
    rate_per_stop       = Column(Numeric(8, 2),  nullable=True)     # costo por parada
    muevo_commission_pct= Column(Numeric(5, 2),  default=12.00, nullable=False)

    # SLA (Service Level Agreement)
    max_delay_minutes   = Column(Integer, default=15, nullable=False)
    penalty_per_delay   = Column(Numeric(8, 2), default=0.00, nullable=False)
    bonus_on_time       = Column(Numeric(8, 2), default=0.00, nullable=False)

    # Vigencia
    start_date          = Column(DateTime(timezone=True), nullable=False)
    end_date            = Column(DateTime(timezone=True), nullable=True)  # None = indefinido

    # is_active es una columna calculada — un trigger de PostgreSQL la
    # mantiene en True únicamente cuando status='active'. Se conserva
    # por retrocompatibilidad con código que ya filtra por is_active;
    # el código nuevo debería filtrar directamente por status.
    is_active           = Column(Boolean, default=True, nullable=False)

    # Si este contrato fue reemplazado por uno nuevo (status=renewed),
    # apunta al contrato sucesor.
    renewed_into_id      = Column(UUID(as_uuid=True), ForeignKey("contracts.id"), nullable=True)

    signed_document_url = Column(String(512), nullable=True)
    notes               = Column(Text, nullable=True)

    created_at          = Column(DateTime(timezone=True), server_default=func.now())
    updated_at          = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    company             = relationship("Company",  back_populates="contracts")
    routes              = relationship("Route",    back_populates="contract")

# ─── ROUTES ───────────────────────────────────────────────────────────────────

class Route(Base):
    """
    Ruta programada multi-parada. Es la unidad central del módulo Drive B2B.
    Una ruta tiene N paradas ordenadas óptimamente por IA.
    """
    __tablename__ = "routes"

    id                  = uuid_pk()
    company_id          = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)
    contract_id         = Column(UUID(as_uuid=True), ForeignKey("contracts.id"), nullable=True)
    driver_id           = Column(UUID(as_uuid=True), ForeignKey("drivers.id"),   nullable=True)
    vehicle_id          = Column(UUID(as_uuid=True), ForeignKey("vehicles.id"),  nullable=True)
    dispatched_by       = Column(UUID(as_uuid=True), ForeignKey("users.id"),     nullable=True)

    # Identificación
    route_number        = Column(String(50), unique=True, nullable=False)
    title               = Column(String(255), nullable=False)
    service_mode        = Column(Enum(ServiceMode, values_callable=lambda obj: [e.value for e in obj]), nullable=False)
    status              = Column(Enum(RouteStatus, values_callable=lambda obj: [e.value for e in obj]), default=RouteStatus.DRAFT, nullable=False)

    # Programación
    scheduled_date      = Column(DateTime(timezone=True), nullable=False)
    scheduled_start     = Column(DateTime(timezone=True), nullable=False)
    scheduled_end       = Column(DateTime(timezone=True), nullable=False)
    actual_start        = Column(DateTime(timezone=True), nullable=True)
    actual_end          = Column(DateTime(timezone=True), nullable=True)

    # Logística
    total_stops         = Column(Integer, default=0, nullable=False)
    completed_stops     = Column(Integer, default=0, nullable=False)
    total_km_estimated  = Column(Numeric(8, 2), nullable=True)
    total_km_actual     = Column(Numeric(8, 2), nullable=True)
    origin_address      = Column(String(255), nullable=True)  # punto de inicio del conductor

    # Vehículo requerido
    required_vehicle_type = Column(Enum(VehicleType, values_callable=lambda obj: [e.value for e in obj]), nullable=True)
    required_certs        = Column(ARRAY(String), nullable=False, default=list)

    # Financiero
    gross_pay           = Column(Numeric(10, 2), nullable=False)
    muevo_commission    = Column(Numeric(10, 2), nullable=False)
    fuel_cost_estimated = Column(Numeric(8, 2), nullable=True)
    wear_cost_estimated = Column(Numeric(8, 2), nullable=True)
    net_pay_estimated   = Column(Numeric(10, 2), nullable=True)
    net_pay_actual      = Column(Numeric(10, 2), nullable=True)  # post bonos/penalizaciones
    margin_pct          = Column(Numeric(5, 2), nullable=True)

    # SLA
    sla_penalty         = Column(Numeric(8, 2), default=0.00, nullable=False)
    sla_bonus           = Column(Numeric(8, 2), default=0.00, nullable=False)
    on_time_pct         = Column(Numeric(5, 2), nullable=True)

    # Instrucciones
    driver_notes        = Column(Text, nullable=True)
    internal_notes      = Column(Text, nullable=True)

    # Optimización de ruta (resultado del algoritmo IA)
    optimized_order     = Column(JSONB, nullable=True)
    # {"algorithm": "nearest_neighbor", "total_km_saved": 4.2, "computed_at": "..."}

    # Modo logística — instrucciones de carga
    loading_instructions = Column(JSONB, nullable=True)
    # [{"dock": "Muelle 4", "pallets": 3, "wait_minutes": 20}]

    # Modo empleados — lista de pasajeros
    passenger_manifest  = Column(JSONB, nullable=True)
    # [{"name": "...", "stop_id": "...", "checked_in": false}]

    created_at          = Column(DateTime(timezone=True), server_default=func.now())
    updated_at          = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    company             = relationship("Company",  back_populates="routes")
    contract            = relationship("Contract", back_populates="routes")
    driver              = relationship("Driver",   back_populates="routes")
    vehicle             = relationship("Vehicle",  back_populates="routes")
    stops               = relationship("Stop",     back_populates="route",
                                      cascade="all, delete-orphan",
                                      order_by="Stop.sequence_order")
    earnings            = relationship("Earning",  back_populates="route", uselist=False)

    __table_args__ = (
        Index("ix_routes_company_id",       "company_id"),
        Index("ix_routes_driver_id",        "driver_id"),
        Index("ix_routes_status",           "status"),
        Index("ix_routes_scheduled_date",   "scheduled_date"),
        Index("ix_routes_route_number",     "route_number"),
    )

    def __repr__(self):
        return f"<Route {self.route_number} [{self.status}]>"

# ─── STOPS ────────────────────────────────────────────────────────────────────

class Stop(Base):
    """
    Parada individual dentro de una ruta.
    El campo sequence_order es asignado por el algoritmo de optimización.
    """
    __tablename__ = "stops"

    id                  = uuid_pk()
    route_id            = Column(UUID(as_uuid=True), ForeignKey("routes.id", ondelete="CASCADE"),
                                 nullable=False)

    # Orden físico en la ruta (optimizado por IA)
    sequence_order      = Column(Integer, nullable=False)
    original_order      = Column(Integer, nullable=True)  # orden original del cliente

    status              = Column(Enum(StopStatus, values_callable=lambda obj: [e.value for e in obj]), default=StopStatus.PENDING, nullable=False)

    # Destino
    address_line1       = Column(String(255), nullable=False)
    address_line2       = Column(String(255), nullable=True)
    city                = Column(String(100), nullable=False)
    state               = Column(String(50),  nullable=False)
    zip_code            = Column(String(20),  nullable=True)
    lat                 = Column(Float, nullable=True)
    lng                 = Column(Float, nullable=True)

    # Empresa / receptor
    company_name        = Column(String(255), nullable=True)
    contact_name        = Column(String(255), nullable=True)
    contact_phone       = Column(String(30),  nullable=True)
    contact_email       = Column(String(255), nullable=True)
    floor_suite         = Column(String(100), nullable=True)
    access_notes        = Column(Text, nullable=True)

    # Paquete / entrega
    package_code        = Column(String(100), nullable=True, index=True)
    package_description = Column(String(255), nullable=True)
    package_weight_kg   = Column(Numeric(8, 2), nullable=True)
    is_fragile          = Column(Boolean, default=False, nullable=False)
    is_urgent           = Column(Boolean, default=False, nullable=False)

    # Tiempos
    eta_scheduled       = Column(DateTime(timezone=True), nullable=True)
    eta_current         = Column(DateTime(timezone=True), nullable=True)   # actualizado en tiempo real
    arrived_at          = Column(DateTime(timezone=True), nullable=True)
    completed_at        = Column(DateTime(timezone=True), nullable=True)
    wait_minutes_estimated = Column(Integer, default=0, nullable=False)
    wait_minutes_actual    = Column(Integer, nullable=True)

    # Distancia desde parada anterior
    distance_from_prev_km = Column(Numeric(8, 2), nullable=True)

    # Proof of Delivery requerido
    pod_required        = Column(Enum(PodType, values_callable=lambda obj: [e.value for e in obj]), default=PodType.SIGNATURE, nullable=False)
    skip_reason         = Column(Text, nullable=True)

    # Modo empleados — pasajeros en esta parada
    passengers_count    = Column(Integer, default=0, nullable=False)
    passengers_checked_in = Column(Integer, default=0, nullable=False)

    # Modo logística — instrucciones de carga/descarga
    loading_notes       = Column(Text, nullable=True)
    dock_number         = Column(String(50), nullable=True)

    driver_notes        = Column(Text, nullable=True)

    created_at          = Column(DateTime(timezone=True), server_default=func.now())
    updated_at          = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    route               = relationship("Route",    back_populates="stops")
    delivery            = relationship("Delivery", back_populates="stop", uselist=False,
                                      cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_stops_route_id",      "route_id"),
        Index("ix_stops_status",        "status"),
        Index("ix_stops_package_code",  "package_code"),
        UniqueConstraint("route_id", "sequence_order", name="uq_stop_sequence"),
    )

    def __repr__(self):
        return f"<Stop {self.sequence_order} — {self.company_name} [{self.status}]>"

# ─── ROUTE HEADERS — Encabezado de ruta (multi-holding/company/warehouse) ─────

class NegotiationStatus(PyEnum):
    NONE                     = "none"                      # sin negociación iniciada
    SUGGESTED                = "suggested"                 # warehouse sugirió precio — marketplace abierto a pujas
    COUNTERED                = "countered"                 # hay una contraoferta pendiente de respuesta
    PENDING_HOLDING_APPROVAL = "pending_holding_approval"   # warehouse eligió un ganador, en holding hasta que se apruebe
    ACCEPTED                 = "accepted"                   # holding aprobó — precio final cerrado


class RouteHeader(Base):
    """
    Encabezado de la ruta. Reemplaza/complementa a Route para soportar
    el modelo multi-holding -> multi-company -> multi-warehouse con
    detalle de envío (paquetes, peso, volumen, HazMat, etc.)
    """
    __tablename__ = "route_headers"

    id                      = uuid_pk()
    company_id              = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)
    origin_warehouse_id     = Column(UUID(as_uuid=True), ForeignKey("warehouses.id"), nullable=True)
    contract_id             = Column(UUID(as_uuid=True), ForeignKey("contracts.id"),  nullable=True)

    # Asignación (dispatcher)
    transport_company_id    = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id"), nullable=True)
    vehicle_id               = Column(UUID(as_uuid=True), ForeignKey("vehicles.id"), nullable=True)
    driver_id                = Column(UUID(as_uuid=True), ForeignKey("drivers.id"),  nullable=True)
    dispatched_by            = Column(UUID(as_uuid=True), ForeignKey("users.id"),    nullable=True)
    dispatch_mode            = Column(String(20), default="manual", nullable=False)
    # manual | marketplace_auto | direct_negotiation

    # Identificación
    route_number              = Column(String(50), unique=True, nullable=False)
    external_reference        = Column(String(100), nullable=True)   # ID del ERP/WMS del cliente
    source                    = Column(String(20), default="manual", nullable=False)
    # manual | csv_upload | api | webhook

    title                     = Column(String(255), nullable=False)
    service_mode               = Column(Enum(ServiceMode, values_callable=lambda obj: [e.value for e in obj]), nullable=False)
    service_type_id            = Column(UUID(as_uuid=True), ForeignKey("service_types.id"), nullable=True)
    client_code                = Column(String(100), nullable=True)  # propagado desde paradas si todas son del mismo cliente
    negotiation_status         = Column(
        Enum(NegotiationStatus, values_callable=lambda o: [e.value for e in o]),
        default=NegotiationStatus.NONE, nullable=False
    )
    suggested_price             = Column(Numeric(10, 2), nullable=True)  # precio inicial sugerido por el warehouse
    pending_offer_id            = Column(UUID(as_uuid=True), ForeignKey("route_price_offers.id"), nullable=True)
    holding_approved_by         = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    holding_approved_at         = Column(DateTime(timezone=True), nullable=True)
    status                     = Column(Enum(RouteStatus, values_callable=lambda obj: [e.value for e in obj]), default=RouteStatus.DRAFT, nullable=False)

    # Programación
    scheduled_date              = Column(DateTime(timezone=True), nullable=False)
    scheduled_start             = Column(DateTime(timezone=True), nullable=False)
    scheduled_end               = Column(DateTime(timezone=True), nullable=False)
    actual_start                 = Column(DateTime(timezone=True), nullable=True)
    actual_end                   = Column(DateTime(timezone=True), nullable=True)

    # Vehículo / certificaciones requeridas
    required_vehicle_type        = Column(Enum(VehicleType, values_callable=lambda obj: [e.value for e in obj]), nullable=True)
    required_certs                = Column(ARRAY(String), nullable=False, default=list)

    # Totales agregados (mantenidos por triggers a partir de route_details)
    total_stops                   = Column(Integer, default=0, nullable=False)
    completed_stops                = Column(Integer, default=0, nullable=False)
    total_km_estimated              = Column(Numeric(8, 2), nullable=True)
    total_km_actual                  = Column(Numeric(8, 2), nullable=True)

    # Totales de envío (agregados desde shipment_items vía route_details)
    total_packages                    = Column(Integer, default=0, nullable=False)
    total_weight_lbs                   = Column(Numeric(10, 2), default=0.00, nullable=False)
    total_volume_ft3                    = Column(Numeric(10, 2), default=0.00, nullable=False)
    total_cargo_value                    = Column(Numeric(12, 2), default=0.00, nullable=False)

    # Banderas de carga (true si CUALQUIER parada las requiere)
    has_fragile_items                     = Column(Boolean, default=False, nullable=False)
    has_hazmat_items                       = Column(Boolean, default=False, nullable=False)
    requires_temp_control                   = Column(Boolean, default=False, nullable=False)
    requires_insurance                       = Column(Boolean, default=False, nullable=False)
    stackable                                 = Column(Boolean, default=True, nullable=False)

    # Financiero
    gross_pay                                  = Column(Numeric(10, 2), nullable=False)
    muevo_commission_pct                        = Column(Numeric(5, 2), default=12.00, nullable=False)
    muevo_commission_amt                         = Column(Numeric(10, 2), nullable=False)
    fuel_cost_estimated                           = Column(Numeric(8, 2), nullable=True)
    wear_cost_estimated                            = Column(Numeric(8, 2), nullable=True)
    net_pay_estimated                               = Column(Numeric(10, 2), nullable=True)
    net_pay_actual                                   = Column(Numeric(10, 2), nullable=True)
    margin_pct                                        = Column(Numeric(5, 2), nullable=True)

    # SLA
    sla_max_delay_minutes                              = Column(Integer, default=15, nullable=False)
    sla_penalty                                         = Column(Numeric(8, 2), default=0.00, nullable=False)
    sla_bonus                                            = Column(Numeric(8, 2), default=0.00, nullable=False)
    on_time_pct                                           = Column(Numeric(5, 2), nullable=True)

    # Optimización IA
    optimized_order                                        = Column(JSONB, nullable=True)

    # Notas
    driver_notes                                            = Column(Text, nullable=True)
    internal_notes                                           = Column(Text, nullable=True)

    # Datos específicos por modo
    loading_instructions                                      = Column(JSONB, nullable=True)
    passenger_manifest                                         = Column(JSONB, nullable=True)

    created_at                                                  = Column(DateTime(timezone=True), server_default=func.now())
    updated_at                                                   = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    company             = relationship("Company",          foreign_keys=[company_id])
    origin_warehouse    = relationship("Warehouse",         foreign_keys=[origin_warehouse_id])
    service_type_rel    = relationship("ServiceType",       foreign_keys=[service_type_id], viewonly=True)
    transport_company   = relationship("TransportCompany",  foreign_keys=[transport_company_id])
    vehicle             = relationship("Vehicle",           foreign_keys=[vehicle_id])
    driver              = relationship("Driver",            foreign_keys=[driver_id])
    details             = relationship("RouteDetail", back_populates="route_header",
                                       cascade="all, delete-orphan", order_by="RouteDetail.sequence_order")

    __table_args__ = (
        Index("ix_rh_company_id",      "company_id"),
        Index("ix_rh_warehouse_id",     "origin_warehouse_id"),
        Index("ix_rh_status",           "status"),
        Index("ix_rh_scheduled_date",   "scheduled_date"),
        Index("ix_rh_route_number",     "route_number"),
        Index("ix_rh_external_ref",     "external_reference"),
    )

    def __repr__(self):
        return f"<RouteHeader {self.route_number} [{self.status}]>"


# ─── ROUTE DETAILS — Detalle de ruta (1 fila por parada) ──────────────────────

class RouteDetail(Base):
    """
    Detalle de la ruta — una fila por parada. El destino puede ser otro
    warehouse de Muevo (cross-docking entre companies) o una dirección externa.
    """
    __tablename__ = "route_details"

    id                          = uuid_pk()
    route_header_id              = Column(UUID(as_uuid=True), ForeignKey("route_headers.id", ondelete="CASCADE"), nullable=False)
    destination_warehouse_id      = Column(UUID(as_uuid=True), ForeignKey("warehouses.id"), nullable=True)

    # Orden físico (resultado del algoritmo de optimización)
    sequence_order                  = Column(Integer, nullable=False)
    original_order                   = Column(Integer, nullable=True)

    status                            = Column(Enum(StopStatus, values_callable=lambda obj: [e.value for e in obj]), default=StopStatus.PENDING, nullable=False)

    # Dirección de destino
    address_line1                      = Column(String(255), nullable=False)
    address_line2                       = Column(String(255), nullable=True)
    city                                  = Column(String(100), nullable=False)
    state                                 = Column(String(50), nullable=False)
    city_id                               = Column(UUID(as_uuid=True), ForeignKey("cities.id", ondelete="SET NULL"), nullable=True)
    zip_code                              = Column(String(20), nullable=True)
    lat                                     = Column(Float, nullable=True)
    lng                                      = Column(Float, nullable=True)

    # Receptor / contacto
    company_name                              = Column(String(255), nullable=True)
    contact_name                               = Column(String(255), nullable=True)
    contact_phone                               = Column(String(30), nullable=True)
    contact_email                                = Column(String(255), nullable=True)
    floor_suite                                   = Column(String(100), nullable=True)
    codigo_cliente                                = Column(String(100), nullable=True)  # código de cliente del warehouse
    access_notes                                   = Column(Text, nullable=True)

    # Totales de envío de ESTA parada (mantenidos por trigger desde shipment_items)
    packages_count                                  = Column(Integer, default=0, nullable=False)
    weight_lbs                                        = Column(Numeric(10, 2), default=0.00, nullable=False)
    volume_ft3                                         = Column(Numeric(10, 2), default=0.00, nullable=False)
    cargo_value                                         = Column(Numeric(12, 2), default=0.00, nullable=False)

    is_fragile                                           = Column(Boolean, default=False, nullable=False)
    is_hazmat                                             = Column(Boolean, default=False, nullable=False)
    is_temp_controlled                                     = Column(Boolean, default=False, nullable=False)
    is_stackable                                            = Column(Boolean, default=True, nullable=False)
    requires_insurance                                       = Column(Boolean, default=False, nullable=False)

    # Operación de almacén (modo logística)
    dock_number                                               = Column(String(50), nullable=True)
    loading_notes                                              = Column(Text, nullable=True)
    wait_minutes_estimated                                      = Column(Integer, default=0, nullable=False)
    wait_minutes_actual                                          = Column(Integer, nullable=True)

    # Tiempos
    eta_scheduled                                                 = Column(DateTime(timezone=True), nullable=True)
    eta_current                                                    = Column(DateTime(timezone=True), nullable=True)
    arrived_at                                                      = Column(DateTime(timezone=True), nullable=True)
    completed_at                                                     = Column(DateTime(timezone=True), nullable=True)
    distance_from_prev_km                                             = Column(Numeric(8, 2), nullable=True)

    # Proof of Delivery
    pod_required                                                       = Column(Enum(PodType, values_callable=lambda obj: [e.value for e in obj]), default=PodType.SIGNATURE, nullable=False)
    skip_reason                                                         = Column(Text, nullable=True)

    # Modo empleados
    passengers_count                                                     = Column(Integer, default=0, nullable=False)
    passengers_checked_in                                                 = Column(Integer, default=0, nullable=False)

    driver_notes                                                           = Column(Text, nullable=True)

    created_at                                                              = Column(DateTime(timezone=True), server_default=func.now())
    updated_at                                                               = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    route_header             = relationship("RouteHeader", back_populates="details")
    destination_warehouse     = relationship("Warehouse",   foreign_keys=[destination_warehouse_id])
    items                       = relationship("ShipmentItem", back_populates="route_detail",
                                              cascade="all, delete-orphan", order_by="ShipmentItem.line_number")
    delivery                     = relationship("Delivery", back_populates="route_detail", uselist=False,
                                              cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_rd_header_id",      "route_header_id"),
        Index("ix_rd_dest_warehouse", "destination_warehouse_id"),
        Index("ix_rd_status",         "status"),
        UniqueConstraint("route_header_id", "sequence_order", name="uq_route_detail_sequence"),
    )

    def __repr__(self):
        return f"<RouteDetail {self.sequence_order} — {self.company_name} [{self.status}]>"


# ─── SHIPMENT ITEMS — Líneas individuales de paquete/SKU por parada ──────────

class ShipmentItem(Base):
    """
    Nivel más granular del envío: cada caja, pallet o SKU dentro de una parada.
    """
    __tablename__ = "shipment_items"

    id                  = uuid_pk()
    route_detail_id      = Column(UUID(as_uuid=True), ForeignKey("route_details.id", ondelete="CASCADE"), nullable=False)

    line_number            = Column(Integer, nullable=False)
    package_code             = Column(String(100), nullable=True, index=True)
    barcode                    = Column(String(200), nullable=True)   # código de barras
    qr_code                    = Column(String(500), nullable=True)   # contenido del QR
    description                = Column(String(255), nullable=True)

    item_type                    = Column(String(30), default="box", nullable=False)
    # box | pallet | envelope | crate | container | bag

    quantity                       = Column(Integer, default=1, nullable=False)
    weight_lbs                       = Column(Numeric(8, 2), default=0.00, nullable=False)
    length_in                         = Column(Numeric(6, 2), nullable=True)
    width_in                           = Column(Numeric(6, 2), nullable=True)
    height_in                           = Column(Numeric(6, 2), nullable=True)
    volume_ft3                           = Column(Numeric(8, 2), nullable=True)

    declared_value                         = Column(Numeric(10, 2), default=0.00, nullable=False)

    is_fragile                               = Column(Boolean, default=False, nullable=False)
    is_hazmat                                 = Column(Boolean, default=False, nullable=False)
    hazmat_class                               = Column(String(20), nullable=True)
    requires_signature                          = Column(Boolean, default=True, nullable=False)

    picked_up                                    = Column(Boolean, default=False, nullable=False)
    picked_up_at                                   = Column(DateTime(timezone=True), nullable=True)
    delivered                                       = Column(Boolean, default=False, nullable=False)
    delivered_at                                      = Column(DateTime(timezone=True), nullable=True)

    notes                                               = Column(Text, nullable=True)

    created_at                                            = Column(DateTime(timezone=True), server_default=func.now())

    route_detail = relationship("RouteDetail", back_populates="items")

    __table_args__ = (
        Index("ix_si_detail_id",     "route_detail_id"),
        Index("ix_si_package_code",  "package_code"),
        UniqueConstraint("route_detail_id", "line_number", name="uq_shipment_item_line"),
    )

    def __repr__(self):
        return f"<ShipmentItem #{self.line_number} {self.description} x{self.quantity}>"


# ─── DELIVERIES (Proof of Delivery) ──────────────────────────────────────────

class Delivery(Base):
    """
    Confirmación de entrega en una parada.
    Almacena la prueba de entrega: firma digital, foto, QR o PIN.
    Una parada completada tiene exactamente una Delivery.

    Soporta dos modelos de parada en paralelo durante la transición:
    - stop_id          -> modelo legacy (tabla stops)
    - route_detail_id  -> modelo vigente (tabla route_details)
    Al menos uno de los dos debe estar presente (ck_delivery_has_target).
    """
    __tablename__ = "deliveries"

    id                  = uuid_pk()
    stop_id             = Column(UUID(as_uuid=True), ForeignKey("stops.id", ondelete="CASCADE"),
                                 nullable=True)
    route_detail_id     = Column(UUID(as_uuid=True), ForeignKey("route_details.id", ondelete="CASCADE"),
                                 nullable=True)
    driver_id           = Column(UUID(as_uuid=True), ForeignKey("drivers.id"), nullable=False)

    pod_type            = Column(Enum(PodType, values_callable=lambda obj: [e.value for e in obj]), nullable=False)

    # Firma digital (SVG/PNG en base64 o URL)
    signature_url       = Column(String(512), nullable=True)
    signer_name         = Column(String(255), nullable=True)
    signer_id_number    = Column(String(100), nullable=True)  # DNI/pasaporte del receptor

    # Foto de entrega
    photo_url           = Column(String(512), nullable=True)
    photo_url_2         = Column(String(512), nullable=True)  # foto adicional si se requiere

    # Escáner QR / código de barras
    scanned_code        = Column(String(255), nullable=True)
    scan_verified       = Column(Boolean, default=False, nullable=False)

    # PIN confirmación
    pin_code            = Column(String(10), nullable=True)
    pin_verified        = Column(Boolean, default=False, nullable=False)

    # Ubicación GPS al momento de la entrega
    delivery_lat        = Column(Float, nullable=True)
    delivery_lng        = Column(Float, nullable=True)
    location_accuracy_m = Column(Float, nullable=True)  # precisión GPS en metros

    # Tiempo
    delivered_at        = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    on_time             = Column(Boolean, nullable=True)
    delay_minutes       = Column(Integer, default=0, nullable=False)

    # Notas
    driver_notes        = Column(Text, nullable=True)
    recipient_notes     = Column(Text, nullable=True)

    # Validación por el cliente corporativo
    validated_by_client = Column(Boolean, nullable=True)  # None = pendiente revisión
    validated_at        = Column(DateTime(timezone=True), nullable=True)
    dispute_reason      = Column(Text, nullable=True)

    created_at          = Column(DateTime(timezone=True), server_default=func.now())

    # Relaciones
    stop                = relationship("Stop",        back_populates="delivery")
    route_detail        = relationship("RouteDetail", back_populates="delivery")
    driver              = relationship("Driver")

    __table_args__ = (
        Index("ix_deliveries_stop_id",          "stop_id"),
        Index("ix_deliveries_route_detail_id",  "route_detail_id"),
        Index("ix_deliveries_driver_id",        "driver_id"),
        Index("ix_deliveries_delivered_at",     "delivered_at"),
        CheckConstraint("stop_id IS NOT NULL OR route_detail_id IS NOT NULL", name="ck_delivery_has_target"),
    )

    def __repr__(self):
        target = self.route_detail_id or self.stop_id
        return f"<Delivery target={target} type={self.pod_type} at={self.delivered_at}>"

# ─── EARNINGS ─────────────────────────────────────────────────────────────────

class Earning(Base):
    """
    Liquidación financiera del conductor por ruta completada.
    Desglose completo: tarifa bruta, comisión, costos y pago neto.
    Conectado a Stripe para el payout real.
    """
    __tablename__ = "earnings"

    id                  = uuid_pk()
    route_id            = Column(UUID(as_uuid=True), ForeignKey("routes.id"), unique=True, nullable=False)
    driver_id           = Column(UUID(as_uuid=True), ForeignKey("drivers.id"), nullable=False)
    company_id          = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=False)

    # Tarifa
    gross_pay           = Column(Numeric(10, 2), nullable=False)
    muevo_commission_pct= Column(Numeric(5, 2),  nullable=False)
    muevo_commission_amt= Column(Numeric(10, 2), nullable=False)

    # Costos del conductor
    fuel_cost           = Column(Numeric(8, 2), nullable=False)
    wear_cost           = Column(Numeric(8, 2), nullable=False)
    total_costs         = Column(Numeric(10, 2), nullable=False)

    # Ajustes
    sla_bonus           = Column(Numeric(8, 2), default=0.00, nullable=False)
    sla_penalty         = Column(Numeric(8, 2), default=0.00, nullable=False)
    tip_amount          = Column(Numeric(8, 2), default=0.00, nullable=False)

    # Neto final
    net_pay             = Column(Numeric(10, 2), nullable=False)
    margin_pct          = Column(Numeric(5, 2),  nullable=False)

    # Datos de la ruta para el recibo
    total_km            = Column(Numeric(8, 2),  nullable=True)
    total_stops         = Column(Integer,         nullable=True)
    completed_stops     = Column(Integer,         nullable=True)
    gas_price_used      = Column(Numeric(6, 3),   nullable=True)

    # Pago
    payment_status      = Column(Enum(PaymentStatus, values_callable=lambda obj: [e.value for e in obj]), default=PaymentStatus.PENDING, nullable=False)
    stripe_transfer_id  = Column(String(255), nullable=True)
    paid_at             = Column(DateTime(timezone=True), nullable=True)

    # Periodo de liquidación
    period_start        = Column(DateTime(timezone=True), nullable=True)
    period_end          = Column(DateTime(timezone=True), nullable=True)

    created_at          = Column(DateTime(timezone=True), server_default=func.now())
    updated_at          = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    route               = relationship("Route",   back_populates="earnings")
    driver              = relationship("Driver",  back_populates="earnings")

    __table_args__ = (
        Index("ix_earnings_driver_id",      "driver_id"),
        Index("ix_earnings_company_id",     "company_id"),
        Index("ix_earnings_payment_status", "payment_status"),
        Index("ix_earnings_paid_at",        "paid_at"),
    )

# ─── DRIVER METRICS ───────────────────────────────────────────────────────────

class DriverMetric(Base):
    """
    Métricas de eficiencia del conductor por día.
    Permite generar los gráficos del panel financiero:
    tiempo activo vs muerto, ganancia por hora, km por ruta, etc.
    """
    __tablename__ = "driver_metrics"

    id                  = uuid_pk()
    driver_id           = Column(UUID(as_uuid=True), ForeignKey("drivers.id", ondelete="CASCADE"),
                                 nullable=False)
    metric_date         = Column(DateTime(timezone=True), nullable=False)  # fecha del día

    # Actividad
    routes_completed    = Column(Integer, default=0, nullable=False)
    stops_completed     = Column(Integer, default=0, nullable=False)
    km_driven           = Column(Numeric(8, 2), default=0.00, nullable=False)
    active_minutes      = Column(Integer, default=0, nullable=False)
    idle_minutes        = Column(Integer, default=0, nullable=False)

    # Financiero del día
    gross_earned        = Column(Numeric(10, 2), default=0.00, nullable=False)
    net_earned          = Column(Numeric(10, 2), default=0.00, nullable=False)
    fuel_spent          = Column(Numeric(8, 2),  default=0.00, nullable=False)
    bonuses_earned      = Column(Numeric(8, 2),  default=0.00, nullable=False)
    penalties_incurred  = Column(Numeric(8, 2),  default=0.00, nullable=False)

    # KPIs calculados
    avg_net_per_hour    = Column(Numeric(8, 2), nullable=True)
    avg_net_per_km      = Column(Numeric(8, 4), nullable=True)
    on_time_rate        = Column(Numeric(5, 2), nullable=True)   # % de paradas a tiempo
    completion_rate     = Column(Numeric(5, 2), nullable=True)   # % rutas completadas

    created_at          = Column(DateTime(timezone=True), server_default=func.now())

    driver              = relationship("Driver", back_populates="metrics")

    __table_args__ = (
        UniqueConstraint("driver_id", "metric_date", name="uq_driver_metric_date"),
        Index("ix_driver_metrics_driver_id", "driver_id"),
        Index("ix_driver_metrics_date",      "metric_date"),
    )


# ─── VEHICLE TYPES ───────────────────────────────────────────────────────────

class VehicleTypeConfig(Base):
    """
    Catálogo de tipos de vehículo — configurable sin tocar código.
    Reemplaza el enum VehicleType hardcodeado con una tabla configurable.
    """
    __tablename__ = "vehicle_types"

    id              = uuid_pk()
    code            = Column(String(60),   unique=True, nullable=False)
    name            = Column(String(120),  nullable=False)
    description     = Column(Text,         nullable=True)
    peso_max_lbs    = Column(Numeric(10,2), default=0,    nullable=False)
    volumen_max_ft3 = Column(Numeric(10,2), default=0,    nullable=False)
    habilitado      = Column(Boolean,       default=True,  nullable=False)
    maneja_unidades = Column(Boolean,       default=False, nullable=False)
    unidades_max    = Column(Integer,       nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    vehicles        = relationship("Vehicle", back_populates="vehicle_type_config",
                                   foreign_keys="Vehicle.vehicle_type_code")


# ─── SERVICE TYPES ────────────────────────────────────────────────────────────

class ServiceType(Base):
    """
    Catálogo de tipos de servicio — configurable sin tocar código.
    Define la naturaleza de la operación y sus parámetros financieros.
    """
    __tablename__ = "service_types"

    id                = uuid_pk()
    code              = Column(String(60),  unique=True, nullable=False)
    name              = Column(String(120), nullable=False)
    description       = Column(Text,        nullable=True)
    porcentaje_muevo  = Column(Numeric(5,  2), default=5.00, nullable=False)  # comisión Muevo estándar 5%
    importe_minimo    = Column(Numeric(10, 2), default=0.00,  nullable=False)
    importe_maximo    = Column(Numeric(10, 2), nullable=True)
    precio_servicio   = Column(Numeric(10, 2), default=0.00,  nullable=False)  # base fija
    # Tarifas por unidad usadas para sugerir el precio inicial de una ruta
    # (ver calculate_suggested_price() en main.py)
    precio_por_km     = Column(Numeric(8, 2), default=0.00, nullable=False)
    precio_por_lb     = Column(Numeric(8, 2), default=0.00, nullable=False)
    precio_por_ft3    = Column(Numeric(8, 2), default=0.00, nullable=False)
    habilitado        = Column(Boolean, default=True, nullable=False)
    created_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


# ─── INCIDENT TYPES ───────────────────────────────────────────────────────────

class IncidentType(Base):
    """Catálogo de tipos de incidencia — configurable sin tocar código."""
    __tablename__ = "incident_types"

    id                   = uuid_pk()
    code                 = Column(String(60), unique=True, nullable=False)
    name                 = Column(String(120), nullable=False)
    description          = Column(Text, nullable=True)
    severity             = Column(Enum(IncidentSeverity, values_callable=lambda obj: [e.value for e in obj]),
                                  default=IncidentSeverity.MEDIUM, nullable=False)
    affects_route_status = Column(Boolean, default=False, nullable=False)
    is_active            = Column(Boolean, default=True, nullable=False)
    created_at           = Column(DateTime(timezone=True), server_default=func.now())

    incidents = relationship("Incident", back_populates="incident_type")


# ─── INCIDENTS ────────────────────────────────────────────────────────────────

class Incident(Base):
    """Incidencia reportada durante la ejecución de una ruta o parada."""
    __tablename__ = "incidents"

    id                   = uuid_pk()
    incident_type_id     = Column(UUID(as_uuid=True), ForeignKey("incident_types.id"), nullable=False)
    reported_by_user_id  = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    reporter_role        = Column(Enum(ReporterRole,   values_callable=lambda obj: [e.value for e in obj]), nullable=False)

    # Contexto de la incidencia — al menos uno debe estar presente
    route_header_id      = Column(UUID(as_uuid=True), ForeignKey("route_headers.id"), nullable=True)
    route_detail_id      = Column(UUID(as_uuid=True), ForeignKey("route_details.id"), nullable=True)
    batch_item_id        = Column(UUID(as_uuid=True), ForeignKey("route_batch_items.id"), nullable=True)

    status               = Column(Enum(IncidentStatus, values_callable=lambda obj: [e.value for e in obj]),
                                  default=IncidentStatus.OPEN, nullable=False)
    title                = Column(String(200), nullable=False)
    description          = Column(Text, nullable=False)
    evidence_urls        = Column(JSON, default=list, nullable=False)  # lista de URLs de fotos/videos

    # Resolución
    resolved_by_user_id  = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    resolution_notes     = Column(Text, nullable=True)
    resolved_at          = Column(DateTime(timezone=True), nullable=True)

    reported_at          = Column(DateTime(timezone=True), server_default=func.now())
    updated_at           = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    incident_type        = relationship("IncidentType",  back_populates="incidents")
    reported_by          = relationship("User", foreign_keys=[reported_by_user_id])
    resolved_by          = relationship("User", foreign_keys=[resolved_by_user_id])
    route_header         = relationship("RouteHeader",   foreign_keys=[route_header_id])
    route_detail         = relationship("RouteDetail",   foreign_keys=[route_detail_id])

    __table_args__ = (
        Index("ix_incidents_route_header_id", "route_header_id"),
        Index("ix_incidents_status",          "status"),
        Index("ix_incidents_reported_by",     "reported_by_user_id"),
    )


# ─── ROUTE BATCHES ────────────────────────────────────────────────────────────

class RouteBatch(Base):
    """Lote de rutas ofrecido a una o más empresas de transporte."""
    __tablename__ = "route_batches"

    id            = uuid_pk()
    company_id    = Column(UUID(as_uuid=True), ForeignKey("companies.id"),      nullable=False)
    contract_id   = Column(UUID(as_uuid=True), ForeignKey("contracts.id"),      nullable=True)
    client_id     = Column(UUID(as_uuid=True), ForeignKey("batch_clients.id"),  nullable=True)
    batch_number  = Column(String(50),  nullable=True)  # ORL-LOT-0001; único por compañía, no global
    client_code   = Column(String(100), nullable=True)
    vehicle_type  = Column(String(50),  nullable=True)  # tipo de vehículo del lote
    service_type  = Column(String(50),  nullable=True)  # tipo de servicio del lote
    status        = Column(Enum(BatchStatus, values_callable=lambda obj: [e.value for e in obj]),
                           default=BatchStatus.DRAFT, nullable=False)
    notes         = Column(Text, nullable=True)
    offered_at    = Column(DateTime(timezone=True), nullable=True)
    expires_at    = Column(DateTime(timezone=True), nullable=True)

    # Anulación — obligatoria al anular un lote ya aprobado (ver change_batch_status en main.py)
    cancellation_reason = Column(Text, nullable=True)
    cancelled_at         = Column(DateTime(timezone=True), nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    updated_at    = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    company       = relationship("Company",     foreign_keys=[company_id])
    contract      = relationship("Contract",     foreign_keys=[contract_id])
    client        = relationship("BatchClient",  foreign_keys="RouteBatch.client_id", back_populates="batches")
    items         = relationship("RouteBatchItem", back_populates="batch", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("company_id", "batch_number", name="uq_route_batches_company_batch_number"),
        Index("ix_route_batches_company_id", "company_id"),
        Index("ix_route_batches_status",     "status"),
    )


# ─── ROUTE BATCH ITEMS ────────────────────────────────────────────────────────

class RouteBatchItem(Base):
    """
    Ítem individual dentro de un lote — una ruta que puede ser aceptada,
    rechazada, o reasignada a otra empresa de transporte.
    """
    __tablename__ = "route_batch_items"

    id                    = uuid_pk()
    batch_id              = Column(UUID(as_uuid=True), ForeignKey("route_batches.id",    ondelete="CASCADE"), nullable=False)
    route_header_id       = Column(UUID(as_uuid=True), ForeignKey("route_headers.id"),   nullable=False)
    transport_company_id  = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id"), nullable=True)
    status                = Column(Enum(BatchItemStatus, values_callable=lambda obj: [e.value for e in obj]),
                                   default=BatchItemStatus.PENDING, nullable=False)
    assigned_at           = Column(DateTime(timezone=True), nullable=True)
    incident_id           = Column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=True)
    created_at            = Column(DateTime(timezone=True), server_default=func.now())
    updated_at            = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relaciones
    batch                 = relationship("RouteBatch",         back_populates="items")
    route_header          = relationship("RouteHeader",        foreign_keys=[route_header_id])
    transport_company     = relationship("TransportCompany",   foreign_keys=[transport_company_id])
    incident              = relationship("Incident",           foreign_keys=[incident_id])

    __table_args__ = (
        UniqueConstraint("batch_id", "route_header_id", name="uq_batch_route"),
        Index("ix_batch_items_batch_id",            "batch_id"),
        Index("ix_batch_items_route_header_id",     "route_header_id"),
        Index("ix_batch_items_transport_company_id","transport_company_id"),
        Index("ix_batch_items_status",              "status"),
    )

# ─── NEGOCIACIÓN DE PRECIOS ────────────────────────────────────────────────────

class OfferSource(PyEnum):
    WAREHOUSE = "warehouse"
    TRANSPORT = "transport"


class OfferStatus(PyEnum):
    PENDING    = "pending"     # esperando respuesta de la otra parte
    SELECTED   = "selected"    # elegida por el warehouse, en holding hasta que se apruebe
    ACCEPTED   = "accepted"    # esta oferta fue la que cerró la negociación
    REJECTED   = "rejected"    # rechazada explícitamente (o no seleccionada frente a otro hilo)
    SUPERSEDED = "superseded"  # reemplazada por una oferta posterior


class RoutePriceOffer(Base):
    """
    Cada fila es una oferta o contraoferta dentro de la negociación de precio
    de una ruta. El historial completo queda registrado — nunca se borra,
    solo se marca como superseded/rejected/accepted.
    """
    __tablename__ = "route_price_offers"

    id                = uuid_pk()
    route_header_id   = Column(UUID(as_uuid=True), ForeignKey("route_headers.id", ondelete="CASCADE"), nullable=False)
    transport_company_id = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id"), nullable=True)
    # NULL = oferta pública/broadcast del warehouse (el "ask" visible a todos los transportistas).
    # No-nulo = hilo propio de esa empresa de transporte (sus contraofertas y aceptaciones).
    offered_by        = Column(Enum(OfferSource, values_callable=lambda o: [e.value for e in o]), nullable=False)
    offered_by_user_id= Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    amount            = Column(Numeric(10, 2), nullable=False)
    note              = Column(Text, nullable=True)
    status            = Column(
        Enum(OfferStatus, values_callable=lambda o: [e.value for e in o]),
        default=OfferStatus.PENDING, nullable=False
    )
    created_at        = Column(DateTime(timezone=True), server_default=func.now())

    route             = relationship("RouteHeader", foreign_keys=[route_header_id])
    transport_company = relationship("TransportCompany", foreign_keys=[transport_company_id])
    offered_by_user   = relationship("User", foreign_keys=[offered_by_user_id])

    __table_args__ = (
        Index("ix_rpo_route_header_id", "route_header_id"),
        Index("ix_rpo_status",          "status"),
        Index("ix_rpo_transport_company_id", "transport_company_id"),
    )

# ─── WAREHOUSE INVENTORY ──────────────────────────────────────────────────────

class InventoryItemStatus(PyEnum):
    PENDING        = "pending"
    ADDED_TO_BATCH = "added_to_batch"
    CANCELLED      = "cancelled"


class WarehouseInventoryItem(Base):
    """
    Ítem de inventario escaneado en el warehouse.
    Cuando se escanea el mismo código múltiples veces se incrementa quantity.
    Puede vivir como inventario pre-lote (flujo A) o agregarse directo
    a un lote en curso (flujo B).
    """
    __tablename__ = "warehouse_inventory_items"

    id                = uuid_pk()
    company_id        = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)

    # Código crudo escaneado (barcode o QR)
    raw_code          = Column(String(500), nullable=False)

    # Datos parseados del código
    codigo_cliente    = Column(String(100), nullable=True)
    destino           = Column(String(255), nullable=True)
    direccion         = Column(String(500), nullable=True)
    lat               = Column(Float,       nullable=True)
    lng               = Column(Float,       nullable=True)
    peso_lbs_unit     = Column(Numeric(10,2), default=0, nullable=False)
    volumen_ft3_unit  = Column(Numeric(10,2), default=0, nullable=False)
    contacto          = Column(String(255), nullable=True)
    telefono          = Column(String(30),  nullable=True)
    notas             = Column(Text,        nullable=True)

    # Cantidad de cajas con el mismo código
    quantity          = Column(Integer, default=1, nullable=False)

    # Totales calculados (unit * quantity)
    peso_lbs_total    = Column(Numeric(10,2), default=0, nullable=False)
    volumen_ft3_total = Column(Numeric(10,2), default=0, nullable=False)

    status            = Column(
        Enum(InventoryItemStatus, values_callable=lambda obj: [e.value for e in obj]),
        default=InventoryItemStatus.PENDING, nullable=False
    )

    batch_id          = Column(UUID(as_uuid=True), ForeignKey("route_batches.id"), nullable=True)
    scanned_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    scanned_by_id     = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    company           = relationship("Company",    foreign_keys=[company_id])
    batch             = relationship("RouteBatch", foreign_keys=[batch_id])
    scanned_by        = relationship("User",       foreign_keys=[scanned_by_id])

    __table_args__ = (
        Index("ix_wii_company_id",          "company_id"),
        Index("ix_wii_raw_code",            "raw_code"),
        Index("ix_wii_status",              "status"),
        Index("ix_wii_batch_id",            "batch_id"),
        Index("ix_wii_codigo_cliente",      "codigo_cliente"),
        Index("ix_wii_company_code_status", "company_id", "raw_code", "status"),
    )

# ─── RECEPCIÓN DE MERCANCÍA (INBOUND) ─────────────────────────────────────────

class ReceptionSourceType(str, PyEnum):
    SUPPLIER = "supplier"  # mercancía entrante de un proveedor/cliente del warehouse
    RETURN   = "return"    # devolución de paquetes de una ruta ya despachada


class ReceptionStatus(str, PyEnum):
    EXPECTED    = "expected"     # manifiesto creado, todavía no llegó nada físicamente
    IN_PROGRESS = "in_progress"  # ya se hizo check-in de al menos un ítem
    COMPLETED   = "completed"    # cerrada — los ítems que no llegaron quedan como missing


class ReceptionItemStatus(str, PyEnum):
    PENDING  = "pending"   # esperado, todavía no se hizo check-in
    RECEIVED = "received"  # llegó en buen estado — genera inventario disponible
    DAMAGED  = "damaged"   # llegó pero dañado — queda registrado, no pasa a inventario
    MISSING  = "missing"   # la recepción se cerró y nunca llegó


class Reception(Base):
    """
    Encabezado de una recepción de mercancía entrante al warehouse (inbound).
    Cubre tanto mercancía nueva de proveedores/clientes como devoluciones de
    rutas ya despachadas — mismo flujo: se define un manifiesto esperado
    (ReceptionItem por línea) y luego se hace check-in físico ítem por ítem.
    """
    __tablename__ = "receptions"

    id                = uuid_pk()
    company_id        = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    reception_number  = Column(String(50), nullable=True, unique=True)  # ORL-REC-0001

    source_type       = Column(Enum(ReceptionSourceType, values_callable=lambda o: [e.value for e in o]), nullable=False)
    reference         = Column(String(255), nullable=True)  # nombre del proveedor/cliente, o motivo de la devolución
    origin_route_id   = Column(UUID(as_uuid=True), ForeignKey("route_headers.id"), nullable=True)  # solo si source_type=return

    status            = Column(
        Enum(ReceptionStatus, values_callable=lambda o: [e.value for e in o]),
        default=ReceptionStatus.EXPECTED, nullable=False
    )
    expected_at       = Column(DateTime(timezone=True), nullable=True)
    received_at       = Column(DateTime(timezone=True), nullable=True)  # se completa al cerrar la recepción
    notes             = Column(Text, nullable=True)

    created_by_id     = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at        = Column(DateTime(timezone=True), server_default=func.now())
    updated_at        = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    company           = relationship("Company",     foreign_keys=[company_id])
    origin_route      = relationship("RouteHeader", foreign_keys=[origin_route_id])
    created_by        = relationship("User",        foreign_keys=[created_by_id])
    items             = relationship("ReceptionItem", back_populates="reception", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_receptions_company_id",   "company_id"),
        Index("ix_receptions_status",       "status"),
        Index("ix_receptions_source_type",  "source_type"),
    )


class ReceptionItem(Base):
    """Línea del manifiesto de una recepción — un ítem/paquete esperado."""
    __tablename__ = "reception_items"

    id                 = uuid_pk()
    reception_id       = Column(UUID(as_uuid=True), ForeignKey("receptions.id", ondelete="CASCADE"), nullable=False)

    codigo_cliente     = Column(String(100), nullable=True)
    descripcion        = Column(String(255), nullable=True)
    expected_quantity  = Column(Integer, default=1, nullable=False)
    received_quantity  = Column(Integer, default=0, nullable=False)
    peso_lbs_unit      = Column(Numeric(10,2), default=0, nullable=False)
    volumen_ft3_unit   = Column(Numeric(10,2), default=0, nullable=False)

    status             = Column(
        Enum(ReceptionItemStatus, values_callable=lambda o: [e.value for e in o]),
        default=ReceptionItemStatus.PENDING, nullable=False
    )
    notas              = Column(Text, nullable=True)

    # Ítem de inventario generado al hacer check-in en buen estado (received)
    inventory_item_id  = Column(UUID(as_uuid=True), ForeignKey("warehouse_inventory_items.id"), nullable=True)

    created_at         = Column(DateTime(timezone=True), server_default=func.now())
    updated_at         = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    reception          = relationship("Reception", back_populates="items")
    inventory_item     = relationship("WarehouseInventoryItem", foreign_keys=[inventory_item_id])

    __table_args__ = (
        Index("ix_reception_items_reception_id", "reception_id"),
        Index("ix_reception_items_status",       "status"),
    )

# ─── CATÁLOGO DE MENSAJES ──────────────────────────────────────────────────────

class MessageTemplate(Base):
    """
    Catálogo global de mensajes estándar (código + descripción + macro).
    La macro es una plantilla de texto con variables `{nombre}` que se
    sustituyen en tiempo de uso (ver render_message_template() en main.py) —
    catálogo de propósito general, todavía no atado a un flujo específico.
    """
    __tablename__ = "message_templates"

    id          = uuid_pk()
    code        = Column(String(60),  unique=True, nullable=False)
    description = Column(String(255), nullable=False)
    macro_text  = Column(Text,        nullable=False)
    is_active   = Column(Boolean, default=True, nullable=False)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())
    updated_at  = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_message_templates_code",      "code"),
        Index("ix_message_templates_is_active", "is_active"),
    )

# ─── BATCH CLIENTS ────────────────────────────────────────────────────────────

class BatchClient(Base):
    """
    Contacto externo al que se le notifica sobre el estado de un lote.
    Un cliente pertenece a una compañía del holding y puede estar
    asociado a N lotes. Las notificaciones son por email (push futuro).
    """
    __tablename__ = "batch_clients"

    id                   = uuid_pk()
    company_id           = Column(UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    name                 = Column(String(255), nullable=False)
    email                = Column(String(255), nullable=False)
    phone                = Column(String(30),  nullable=True)
    push_token           = Column(String(255), nullable=True)   # futuro: Expo/FCM token

    # Preferencias de notificación
    codigo_cliente       = Column(String(100), nullable=True)
    direccion            = Column(String(500), nullable=True)
    ciudad               = Column(String(100), nullable=True)
    estado               = Column(String(50),  nullable=True)

    notify_batch_status  = Column(Boolean, default=True,  nullable=False)  # cambios de estado del lote
    notify_stop_status   = Column(Boolean, default=False, nullable=False)  # cambios de estado de parada
    notify_delivery      = Column(Boolean, default=True,  nullable=False)  # entrega confirmada (PoD)
    notify_incident      = Column(Boolean, default=True,  nullable=False)  # incidencia reportada

    is_active            = Column(Boolean, default=True,  nullable=False)
    created_at           = Column(DateTime(timezone=True), server_default=func.now())
    updated_at           = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    company              = relationship("Company",     foreign_keys=[company_id])
    batches              = relationship("RouteBatch",  back_populates="client")

    __table_args__ = (
        Index("ix_batch_clients_company_id", "company_id"),
        Index("ix_batch_clients_email",      "email"),
    )

# ─── ADMIN — MODULES, ACTIONS, PERMISSIONS, PROFILES ─────────────────────────

class Module(Base):
    """Módulo del sistema al que aplica un permiso."""
    __tablename__ = "modules"

    id          = uuid_pk()
    code        = Column(String(60),  unique=True, nullable=False)
    name        = Column(String(120), nullable=False)
    description = Column(Text,        nullable=True)
    sort_order  = Column(Integer,     default=0,   nullable=False)

    permissions = relationship("Permission", back_populates="module")


class Action(Base):
    """Acción posible sobre un módulo."""
    __tablename__ = "actions"

    id          = uuid_pk()
    code        = Column(String(60),  unique=True, nullable=False)
    name        = Column(String(120), nullable=False)
    description = Column(Text,        nullable=True)
    sort_order  = Column(Integer,     default=0,   nullable=False)

    permissions = relationship("Permission", back_populates="action")


class Permission(Base):
    """Combinación de módulo + acción que define un permiso granular."""
    __tablename__ = "permissions"

    id          = uuid_pk()
    code        = Column(String(120), unique=True, nullable=False)
    # código compuesto: module_code.action_code  ej: "routes.approve"
    name        = Column(String(200), nullable=False)
    description = Column(Text,        nullable=True)
    module_id   = Column(UUID(as_uuid=True), ForeignKey("modules.id"), nullable=False)
    action_id   = Column(UUID(as_uuid=True), ForeignKey("actions.id"), nullable=False)
    is_active   = Column(Boolean, default=True, nullable=False)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())

    module              = relationship("Module", back_populates="permissions")
    action              = relationship("Action", back_populates="permissions")
    profile_permissions = relationship("ProfilePermission", back_populates="permission",
                                       cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("module_id", "action_id", name="uq_permission_module_action"),
        Index("ix_permissions_module_id", "module_id"),
        Index("ix_permissions_action_id", "action_id"),
    )


class Profile(Base):
    """Perfil de usuario — agrupa permisos reutilizables."""
    __tablename__ = "profiles"

    id          = uuid_pk()
    code        = Column(String(60),  unique=True, nullable=False)
    name        = Column(String(120), nullable=False)
    description = Column(Text,        nullable=True)
    is_system   = Column(Boolean, default=False, nullable=False)
    # Los perfiles del sistema no se pueden eliminar
    is_active   = Column(Boolean, default=True,  nullable=False)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())
    updated_at  = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    permissions      = relationship("ProfilePermission", back_populates="profile",
                                    cascade="all, delete-orphan")
    user_profiles    = relationship("HoldingUserProfile", back_populates="profile")


class ProfilePermission(Base):
    """Relación perfil ↔ permiso."""
    __tablename__ = "profile_permissions"

    id            = uuid_pk()
    profile_id    = Column(UUID(as_uuid=True), ForeignKey("profiles.id",    ondelete="CASCADE"), nullable=False)
    permission_id = Column(UUID(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    profile    = relationship("Profile",    back_populates="permissions")
    permission = relationship("Permission", back_populates="profile_permissions")

    __table_args__ = (
        UniqueConstraint("profile_id", "permission_id", name="uq_profile_permission"),
        Index("ix_profile_permissions_profile_id",    "profile_id"),
        Index("ix_profile_permissions_permission_id", "permission_id"),
    )


class HoldingUserProfile(Base):
    """
    Asignación de un perfil a un HoldingUser, con alcance opcional
    a una compañía y/o warehouse específicos.

    Alcance:
      company_id = NULL  → aplica a todo el holding
      company_id = X     → aplica a la compañía X
      warehouse_id = Y   → aplica al warehouse Y dentro de la compañía X
    """
    __tablename__ = "holding_user_profiles"

    id              = uuid_pk()
    holding_user_id = Column(UUID(as_uuid=True), ForeignKey("holding_users.id",  ondelete="CASCADE"), nullable=False)
    profile_id      = Column(UUID(as_uuid=True), ForeignKey("profiles.id",       ondelete="CASCADE"), nullable=False)
    company_id      = Column(UUID(as_uuid=True), ForeignKey("companies.id",      ondelete="CASCADE"), nullable=True)
    warehouse_id    = Column(UUID(as_uuid=True), ForeignKey("warehouses.id",     ondelete="CASCADE"), nullable=True)
    granted_by_id   = Column(UUID(as_uuid=True), ForeignKey("users.id"),         nullable=True)
    granted_at      = Column(DateTime(timezone=True), server_default=func.now())

    holding_user = relationship("HoldingUser", foreign_keys=[holding_user_id])
    profile      = relationship("Profile",     back_populates="user_profiles")
    company      = relationship("Company",     foreign_keys=[company_id])
    warehouse    = relationship("Warehouse",   foreign_keys=[warehouse_id])
    granted_by   = relationship("User",        foreign_keys=[granted_by_id])

    __table_args__ = (
        Index("ix_hup_holding_user_id", "holding_user_id"),
        Index("ix_hup_profile_id",      "profile_id"),
        Index("ix_hup_company_id",      "company_id"),
    )

# ─── SOLICITUDES DE REGISTRO ────────────────────────────────────────────────
# Una empresa de transporte pide registrarse desde un formulario público; queda
# pendiente hasta que un admin de Muevo la aprueba (se crean la empresa verificada,
# su usuario administrador y su perfil) o la rechaza con un motivo.

class TransportApplication(Base):
    __tablename__ = "transport_applications"

    id                      = uuid_pk()
    status                  = Column(String(20), default="pending", nullable=False)   # pending | approved | rejected

    # Empresa
    company_name            = Column(String(255), nullable=False)
    legal_name              = Column(String(255), nullable=False)
    tax_id                  = Column(String(50),  nullable=False)     # EIN
    dot_number              = Column(String(30),  nullable=True)
    mc_number               = Column(String(30),  nullable=True)
    insurance_policy_number = Column(String(100), nullable=False)
    insurance_expires       = Column(DateTime(timezone=True), nullable=False)
    service_modes           = Column(ARRAY(String), nullable=False, default=list)
    fleet_size              = Column(Integer, nullable=True)
    contact_name            = Column(String(255), nullable=False)
    contact_email           = Column(String(255), nullable=False)
    contact_phone           = Column(String(30),  nullable=False)
    address_line1           = Column(String(255), nullable=True)
    city                    = Column(String(100), nullable=False)
    state                   = Column(String(50),  nullable=False)
    zip_code                = Column(String(20),  nullable=True)
    country                 = Column(String(2),   nullable=False, default="US", server_default="US")

    # Administrador que se crea al aprobar
    admin_full_name         = Column(String(255), nullable=False)
    admin_email             = Column(String(255), nullable=False)
    admin_password_hash     = Column(String(255), nullable=False)

    # Revisión
    reviewed_by_id          = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reviewed_at             = Column(DateTime(timezone=True), nullable=True)
    rejection_reason        = Column(Text, nullable=True)
    transport_company_id    = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id"), nullable=True)
    created_at              = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_transport_applications_status", "status"),
        Index("ix_transport_applications_admin_email", "admin_email"),
    )

class CompanyApplication(Base):
    """
    Solicitud de registro de un warehouse (compañía cliente). Queda pendiente hasta que
    un admin de Muevo la aprueba: se crean su propio holding, la compañía, su primer
    warehouse y su usuario administrador. Mismo esquema que TransportApplication.
    """
    __tablename__ = "company_applications"

    id                       = uuid_pk()
    status                   = Column(String(20), default="pending", nullable=False)   # pending | approved | rejected

    # Empresa
    company_name             = Column(String(255), nullable=False)
    legal_name               = Column(String(255), nullable=False)
    tax_id                   = Column(String(50),  nullable=False)     # EIN
    industry                 = Column(String(100), nullable=True)
    allowed_modes            = Column(ARRAY(String), nullable=False, default=list)
    estimated_monthly_stops  = Column(Integer, nullable=True)
    contact_name             = Column(String(255), nullable=False)
    contact_email            = Column(String(255), nullable=False)
    contact_phone            = Column(String(30),  nullable=False)
    address_line1            = Column(String(255), nullable=False)
    city                     = Column(String(100), nullable=False)
    state                    = Column(String(50),  nullable=False)
    zip_code                 = Column(String(20),  nullable=True)
    country                  = Column(String(2),   nullable=False, default="US", server_default="US")

    # Primer warehouse (origen de las rutas)
    warehouse_name           = Column(String(255), nullable=False)
    warehouse_address_line1  = Column(String(255), nullable=False)
    warehouse_city           = Column(String(100), nullable=False)
    warehouse_state          = Column(String(50),  nullable=False)
    warehouse_zip_code       = Column(String(20),  nullable=True)
    warehouse_docks_count    = Column(Integer, default=1, nullable=False)

    # Administrador que se crea al aprobar
    admin_full_name          = Column(String(255), nullable=False)
    admin_email              = Column(String(255), nullable=False)
    admin_password_hash      = Column(String(255), nullable=False)

    # Revisión
    reviewed_by_id           = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    reviewed_at              = Column(DateTime(timezone=True), nullable=True)
    rejection_reason         = Column(Text, nullable=True)
    company_id               = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True)
    created_at               = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_company_applications_status", "status"),
        Index("ix_company_applications_admin_email", "admin_email"),
    )


class DriverInvitation(Base):
    """
    Invitación de una empresa de transporte a un conductor. El token viaja solo en el enlace
    del correo; en la base se guarda su hash SHA-256. Es de un solo uso y vence en 7 días.
    Al aceptarla se crean el usuario, el Driver (sin aprobar) y su licencia pendiente.
    """
    __tablename__ = "driver_invitations"

    id                   = uuid_pk()
    transport_company_id = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id", ondelete="CASCADE"), nullable=False)
    invited_by_id        = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    email                = Column(String(255), nullable=False)
    full_name            = Column(String(255), nullable=True)
    token_hash           = Column(String(64), nullable=False, unique=True)
    status               = Column(String(20), default="pending", nullable=False)   # pending | accepted | revoked
    expires_at           = Column(DateTime(timezone=True), nullable=False)
    accepted_at          = Column(DateTime(timezone=True), nullable=True)
    driver_id            = Column(UUID(as_uuid=True), ForeignKey("drivers.id", ondelete="SET NULL"), nullable=True)
    created_at           = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_driver_invitations_company_status", "transport_company_id", "status"),
        Index("ix_driver_invitations_email", "email"),
    )


# ─── GEOGRAFÍA ──────────────────────────────────────────────────────────────
# País > estado > ciudad, para armar rutas por zona. Las paradas y los
# warehouses apuntan a cities (city_id); los textos city/state se conservan.

class Country(Base):
    __tablename__ = "countries"

    id        = uuid_pk()
    iso2      = Column(String(2),   unique=True, nullable=False)
    iso3      = Column(String(3),   unique=True, nullable=False)
    name      = Column(String(120), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    states = relationship("State", back_populates="country", cascade="all, delete-orphan")


class State(Base):
    __tablename__ = "states"

    id         = uuid_pk()
    country_id = Column(UUID(as_uuid=True), ForeignKey("countries.id", ondelete="CASCADE"), nullable=False)
    code       = Column(String(10),  nullable=False)     # ej. "FL"
    name       = Column(String(120), nullable=False)
    is_active  = Column(Boolean, default=True, nullable=False)

    country = relationship("Country", back_populates="states")
    cities  = relationship("City", back_populates="state", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("country_id", "code", name="uq_state_country_code"),
        Index("ix_states_country_id", "country_id"),
    )


class City(Base):
    __tablename__ = "cities"

    id              = uuid_pk()
    state_id        = Column(UUID(as_uuid=True), ForeignKey("states.id", ondelete="CASCADE"), nullable=False)
    name            = Column(String(120), nullable=False)
    name_normalized = Column(String(120), nullable=False)   # minúsculas, sin acentos ni signos
    lat             = Column(Float, nullable=True)
    lng             = Column(Float, nullable=True)
    zip_codes       = Column(ARRAY(String(10)), nullable=False, default=list)
    is_active       = Column(Boolean, default=True, nullable=False)

    state = relationship("State", back_populates="cities")

    __table_args__ = (
        UniqueConstraint("state_id", "name_normalized", name="uq_city_state_name"),
        Index("ix_cities_state_id", "state_id"),
        Index("ix_cities_name_normalized", "name_normalized"),
    )

# ─── NOTIFICACIONES ─────────────────────────────────────────────────────────
# Notificación in-app (+ email) para usuarios del warehouse y del portal
# transportista — separado de notify_batch_client (que es para el contacto
# externo del cliente, no para usuarios internos de la plataforma).

class Notification(Base):
    __tablename__ = "notifications"

    id                    = uuid_pk()
    user_id               = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    type                  = Column(String(60), nullable=False)
    # string libre (no enum de Postgres) — ej. "marketplace_opened",
    # "offer_received", "offer_selected", "offer_not_selected",
    # "holding_approved", "route_offered_direct", "route_accepted",
    # "route_rejected", "pending_holding_approval", "marketplace_reopened"
    title                 = Column(String(200), nullable=False)
    body                  = Column(Text, nullable=True)
    entity_type           = Column(String(50), nullable=True)   # ej. "route_header", "route_batch"
    entity_id             = Column(String(100), nullable=True)  # genérico, igual que audit_logs.record_id
    company_id            = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True)
    transport_company_id  = Column(UUID(as_uuid=True), ForeignKey("transport_companies.id"), nullable=True)
    is_read               = Column(Boolean, default=False, nullable=False)
    created_at            = Column(DateTime(timezone=True), server_default=func.now())
    read_at               = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", foreign_keys=[user_id])

    __table_args__ = (
        Index("ix_notifications_user_unread",  "user_id", "is_read"),
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )

# ─── AUDITORÍA ──────────────────────────────────────────────────────────────
# Captura automática de cualquier insert/update/delete que pase por el ORM,
# vía el listener before_flush al final de este archivo. No requiere que
# ningún endpoint la invoque explícitamente.

class AuditAction(str, PyEnum):
    INSERT = "insert"
    UPDATE = "update"
    DELETE = "delete"


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id                 = uuid_pk()
    table_name         = Column(String(100), nullable=False)
    record_id          = Column(String(100), nullable=False)
    action             = Column(Enum(AuditAction, values_callable=lambda o: [e.value for e in o]), nullable=False)
    changed_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    company_id         = Column(UUID(as_uuid=True), ForeignKey("companies.id"), nullable=True)
    changes            = Column(JSONB, nullable=True)
    created_at         = Column(DateTime(timezone=True), server_default=func.now())

    changed_by = relationship("User", foreign_keys=[changed_by_user_id])

    __table_args__ = (
        Index("ix_audit_table_record", "table_name", "record_id"),
        Index("ix_audit_changed_by",   "changed_by_user_id"),
        Index("ix_audit_created_at",   "created_at"),
    )


class ProfileChangeHistory(Base):
    """
    Historial legible de cambios de perfiles y de los usuarios de esos perfiles
    (migración 033). Una fila por cambio: quién, cuándo, qué cambió, valor anterior
    y valor actual. Lo escribe SOLO el listener _capture_profile_history (al final
    de este archivo); la tabla es de solo lectura (trigger en Postgres).

    Sin llaves foráneas a propósito: el historial sobrevive aunque se borre el
    perfil o el usuario, por eso guarda copias del código, nombre y correo.
    """
    __tablename__ = "profile_change_history"

    id                     = uuid_pk()
    seq                    = Column(BigInteger, Identity(always=True), nullable=False)   # orden dentro de una transacción
    changed_at             = Column(DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False)
    changed_by_user_id     = Column(UUID(as_uuid=True), nullable=True)
    changed_by_name        = Column(String(255), nullable=True)
    changed_by_email       = Column(String(255), nullable=True)
    source                 = Column(String(10), nullable=False, default="api")           # api | sistema
    entity_type            = Column(String(30), nullable=False)
    # profile | profile_permission | user_profile | holding_user | user_company_access
    change_type            = Column(String(40), nullable=False)
    description            = Column(Text, nullable=False)
    field_name             = Column(String(60), nullable=True)
    old_value              = Column(Text, nullable=True)
    new_value              = Column(Text, nullable=True)
    profile_id             = Column(UUID(as_uuid=True), nullable=True)
    profile_code           = Column(String(60), nullable=True)
    target_holding_user_id = Column(UUID(as_uuid=True), nullable=True)
    target_user_id         = Column(UUID(as_uuid=True), nullable=True)
    target_user_email      = Column(String(255), nullable=True)
    company_id             = Column(UUID(as_uuid=True), nullable=True)
    company_name           = Column(String(255), nullable=True)
    record_id              = Column(String(100), nullable=True)
    details                = Column(JSONB, nullable=True)


# Seteado por un middleware en main.py con el usuario autenticado de la
# request actual (decodifica el JWT best-effort, sin bloquear la request
# si falta o es inválido). None cuando el cambio no viene de una request
# HTTP autenticada (ej. un script de seed corrido a mano).
current_audit_user_id: ContextVar[Optional["uuid.UUID"]] = ContextVar(
    "current_audit_user_id", default=None
)

# Tablas de alta frecuencia donde un update de solo estas columnas no amerita
# una fila de auditoría propia (el dato en sí se sigue guardando igual) —
# hoy el único caso real es el ping de GPS del conductor.
_AUDIT_NOISY_COLUMNS = {
    "drivers": {"current_lat", "current_lng", "last_location_at"},
}

# Tablas que el listener de auditoría NO audita: la propia auditoría y el historial
# de perfiles (que ya es un registro de cambios; auditarlo duplicaría cada fila).
_AUDIT_SKIP = (AuditLog, ProfileChangeHistory)

# Columnas cuyo valor no debe quedar en audit_logs (se registra que cambiaron, no el valor).
_AUDIT_REDACT = {"hashed_password", "admin_password_hash", "token_hash"}


def _audit_serialize(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, PyEnum):
        return value.value
    if isinstance(value, Decimal):
        return float(value)
    return value


def _audit_snapshot(obj) -> dict:
    return {
        c.key: "[oculto]" if c.key in _AUDIT_REDACT else _audit_serialize(getattr(obj, c.key))
        for c in obj.__mapper__.column_attrs
    }


@event.listens_for(Session, "before_flush")
def _capture_audit_log(session, flush_context, instances):
    pending = []

    for obj in session.new:
        if isinstance(obj, _AUDIT_SKIP):
            continue
        pending.append((obj, "insert", _audit_snapshot(obj)))

    for obj in session.dirty:
        if isinstance(obj, _AUDIT_SKIP) or obj in session.new or obj in session.deleted:
            continue
        if not session.is_modified(obj, include_collections=False):
            continue
        diff = {}
        for c in obj.__mapper__.column_attrs:
            hist = attributes.get_history(obj, c.key)
            if not hist.has_changes():
                continue
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else getattr(obj, c.key)
            if c.key in _AUDIT_REDACT:
                diff[c.key] = {"old": "[oculto]", "new": "[oculto]"}
            else:
                diff[c.key] = {"old": _audit_serialize(old), "new": _audit_serialize(new)}
        if not diff:
            continue
        noisy = _AUDIT_NOISY_COLUMNS.get(obj.__tablename__)
        if noisy and set(diff.keys()) <= noisy:
            continue
        pending.append((obj, "update", diff))

    for obj in session.deleted:
        if isinstance(obj, _AUDIT_SKIP):
            continue
        pending.append((obj, "delete", _audit_snapshot(obj)))

    if not pending:
        return

    user_id = current_audit_user_id.get()
    for obj, action, changes in pending:
        session.add(AuditLog(
            id=uuid.uuid4(),
            table_name=obj.__tablename__,
            record_id=str(getattr(obj, "id", None)),
            action=action,
            changed_by_user_id=user_id,
            company_id=getattr(obj, "company_id", None),
            changes=changes,
        ))


# ─── HISTORIAL DE CAMBIOS DE PERFIL ─────────────────────────────────────────
# Segundo listener before_flush, independiente del de auditoría: arma filas
# LEGIBLES en profile_change_history (quién, cuándo, qué cambió, valor anterior y
# valor actual) cuando cambian los perfiles o los usuarios de esos perfiles:
#   profiles, profile_permissions, holding_user_profiles,
#   holding_users y holding_user_companies.
# Solo ve lo que pasa por el ORM: un DELETE/UPDATE masivo (sa_delete / sa_update),
# SQL crudo o psql no pasan por aquí — por eso los endpoints de perfiles borran
# objeto por objeto con db.delete().

_PH_WATCH_COLS = {
    "profiles":               ("code", "name", "description", "is_active", "is_system"),
    "holding_user_profiles":  ("profile_id", "company_id", "warehouse_id"),
    "holding_users":          ("role", "is_super_admin", "is_active"),
    "holding_user_companies": ("can_view", "can_operate", "can_invoice", "is_admin"),
}

_PH_LABELS = {
    ("profiles", "code"): "el código", ("profiles", "name"): "el nombre",
    ("profiles", "description"): "la descripción", ("profiles", "is_active"): "el estado activo",
    ("profiles", "is_system"): "la marca de perfil de sistema",
    ("holding_user_profiles", "profile_id"): "el perfil",
    ("holding_user_profiles", "company_id"): "el alcance (empresa)",
    ("holding_user_profiles", "warehouse_id"): "el almacén del alcance",
    ("holding_users", "role"): "el rol", ("holding_users", "is_super_admin"): "la condición de super admin",
    ("holding_users", "is_active"): "el estado activo",
    ("holding_user_companies", "can_view"): "el permiso de ver",
    ("holding_user_companies", "can_operate"): "el permiso de operar",
    ("holding_user_companies", "can_invoice"): "el permiso de facturar",
    ("holding_user_companies", "is_admin"): "el permiso de administrar",
}


def _ph_find(session, cls, pk):
    """Busca por id: primero entre los objetos pendientes de esta misma transacción, luego en la base."""
    if pk is None:
        return None
    for o in session.new:
        if isinstance(o, cls) and getattr(o, "id", None) == pk:
            return o
    return session.get(cls, pk)


def _ph_str(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "sí" if v else "no"
    if isinstance(v, PyEnum):
        return v.value
    return str(v)


def _ph_company_name(session, company_id):
    if company_id is None:
        return "todo el holding"
    c = _ph_find(session, Company, company_id)
    return c.name if c else f"empresa {company_id}"


def _ph_scope(session, company_id, warehouse_id):
    txt = "todo el holding" if company_id is None else f"empresa {_ph_company_name(session, company_id)}"
    if warehouse_id is not None:
        w = _ph_find(session, Warehouse, warehouse_id)
        txt += f" · almacén {w.name if w else warehouse_id}"
    return txt


def _ph_profile_code(session, profile_id):
    p = _ph_find(session, Profile, profile_id)
    return p.code if p else str(profile_id)


def _ph_describe(session, actor, obj, action, changed):
    """Devuelve la lista de filas de historial para un objeto vigilado.
    action: insert | update | delete. changed: {campo: (antes, después)} solo para update."""
    t = obj.__tablename__
    rows = []

    def row(entity_type, change_type, description, *, field=None, old=None, new=None, profile_id=None, profile_code=None,
            hu=None, user=None, company_id=None, company_name=None, details=None):
        rows.append(ProfileChangeHistory(
            id=uuid.uuid4(),
            changed_by_user_id=actor["id"], changed_by_name=actor["name"], changed_by_email=actor["email"],
            source=actor["source"], entity_type=entity_type, change_type=change_type, description=description,
            field_name=field, old_value=_ph_str(old), new_value=_ph_str(new),
            profile_id=profile_id, profile_code=profile_code,
            target_holding_user_id=hu.id if hu else None, target_user_id=user.id if user else None,
            target_user_email=user.email if user else None,
            company_id=company_id, company_name=company_name,
            record_id=str(getattr(obj, "id", None)), details=details,
        ))

    def holding_user_and_user(hu_id):
        hu = _ph_find(session, HoldingUser, hu_id)
        user = _ph_find(session, User, hu.user_id) if hu else None
        return hu, user

    if t == "profiles":
        code = obj.code
        if action == "insert":
            row("profile", "profile_created", f"Se creó el perfil '{code}' ({obj.name})", new=code, profile_id=obj.id, profile_code=code)
        elif action == "delete":
            row("profile", "profile_deleted", f"Se eliminó el perfil '{code}' ({obj.name})", old=code, profile_id=obj.id, profile_code=code)
        else:
            for f, (old, new) in changed.items():
                row("profile", "profile_updated", f"Se cambió {_PH_LABELS[(t, f)]} del perfil '{code}'", field=f, old=old, new=new,
                    profile_id=obj.id, profile_code=code)

    elif t == "profile_permissions":
        perm = _ph_find(session, Permission, obj.permission_id)
        pcode = perm.code if perm else str(obj.permission_id)
        prof_code = _ph_profile_code(session, obj.profile_id)
        if action == "insert":
            row("profile_permission", "permission_added", f"Se agregó el permiso '{pcode}' al perfil '{prof_code}'",
                field="permiso", new=pcode, profile_id=obj.profile_id, profile_code=prof_code, details={"permission_id": str(obj.permission_id)})
        elif action == "delete":
            row("profile_permission", "permission_removed", f"Se quitó el permiso '{pcode}' del perfil '{prof_code}'",
                field="permiso", old=pcode, profile_id=obj.profile_id, profile_code=prof_code, details={"permission_id": str(obj.permission_id)})

    elif t == "holding_user_profiles":
        hu, user = holding_user_and_user(obj.holding_user_id)
        who = user.email if user else str(obj.holding_user_id)
        if action in ("insert", "delete"):
            prof_code = _ph_profile_code(session, obj.profile_id)
            scope = _ph_scope(session, obj.company_id, obj.warehouse_id)
            cname = _ph_company_name(session, obj.company_id) if obj.company_id else None
            if action == "insert":
                row("user_profile", "profile_assigned", f"Se asignó el perfil '{prof_code}' a {who} (alcance: {scope})",
                    field="perfil", new=f"{prof_code} · {scope}", profile_id=obj.profile_id, profile_code=prof_code, hu=hu, user=user,
                    company_id=obj.company_id, company_name=cname)
            else:
                row("user_profile", "profile_unassigned", f"Se quitó el perfil '{prof_code}' a {who} (alcance: {scope})",
                    field="perfil", old=f"{prof_code} · {scope}", profile_id=obj.profile_id, profile_code=prof_code, hu=hu, user=user,
                    company_id=obj.company_id, company_name=cname)
        else:
            for f, (old, new) in changed.items():
                if f == "profile_id":
                    o, n = (_ph_profile_code(session, old) if old else None), _ph_profile_code(session, new)
                elif f == "company_id":
                    o, n = _ph_company_name(session, old), _ph_company_name(session, new)
                else:
                    wo, wn = _ph_find(session, Warehouse, old), _ph_find(session, Warehouse, new)
                    o, n = (wo.name if wo else None), (wn.name if wn else None)
                row("user_profile", "profile_assignment_changed", f"Se cambió {_PH_LABELS[(t, f)]} de {who}: {o or '—'} → {n or '—'}",
                    field=f, old=o, new=n, profile_id=obj.profile_id, profile_code=_ph_profile_code(session, obj.profile_id), hu=hu, user=user,
                    company_id=obj.company_id, company_name=_ph_company_name(session, obj.company_id) if obj.company_id else None)

    elif t == "holding_users":
        user = _ph_find(session, User, obj.user_id)
        who = user.email if user else str(obj.user_id)
        if action == "insert":
            sa_txt = ", super admin" if obj.is_super_admin else ""
            row("holding_user", "holding_user_created", f"Se dio de alta a {who} en el holding (rol: {obj.role}{sa_txt})",
                field="rol", new=obj.role, hu=obj, user=user)
        elif action == "delete":
            row("holding_user", "holding_user_deleted", f"Se eliminó a {who} del holding", field="rol", old=obj.role, hu=obj, user=user)
        else:
            for f, (old, new) in changed.items():
                row("holding_user", "holding_user_updated", f"Se cambió {_PH_LABELS[(t, f)]} de {who}", field=f, old=old, new=new, hu=obj, user=user)

    elif t == "holding_user_companies":
        hu, user = holding_user_and_user(obj.holding_user_id)
        who = user.email if user else str(obj.holding_user_id)
        cname = _ph_company_name(session, obj.company_id)
        if action in ("insert", "delete"):
            flags = (f"ver: {_ph_str(obj.can_view)}, operar: {_ph_str(obj.can_operate)}, "
                     f"facturar: {_ph_str(obj.can_invoice)}, administrar: {_ph_str(obj.is_admin)}")
            if action == "insert":
                row("user_company_access", "company_access_granted", f"Se otorgó a {who} acceso a la empresa '{cname}' ({flags})",
                    field="acceso", new=flags, hu=hu, user=user, company_id=obj.company_id, company_name=cname)
            else:
                row("user_company_access", "company_access_revoked", f"Se quitó a {who} el acceso a la empresa '{cname}'",
                    field="acceso", old=flags, hu=hu, user=user, company_id=obj.company_id, company_name=cname)
        else:
            for f, (old, new) in changed.items():
                row("user_company_access", "company_access_changed", f"Se cambió {_PH_LABELS[(t, f)]} de {who} en la empresa '{cname}'",
                    field=f, old=old, new=new, hu=hu, user=user, company_id=obj.company_id, company_name=cname)
    return rows


@event.listens_for(Session, "before_flush")
def _capture_profile_history(session, flush_context, instances):
    watched = (Profile, ProfilePermission, HoldingUserProfile, HoldingUser, HoldingUserCompany)

    new_objs = [o for o in session.new if isinstance(o, watched)]
    del_objs = [o for o in session.deleted if isinstance(o, watched)]
    dirty_objs = [o for o in session.dirty
                  if isinstance(o, watched) and o not in session.new and o not in session.deleted
                  and session.is_modified(o, include_collections=False)]
    if not (new_objs or del_objs or dirty_objs):
        return

    with session.no_autoflush:
        uid = current_audit_user_id.get()
        actor = {"id": uid, "name": None, "email": None, "source": "api" if uid else "sistema"}
        if uid:
            u = session.get(User, uid)
            if u:
                actor["name"], actor["email"] = u.full_name, u.email

        rows = []
        for o in new_objs:
            rows += _ph_describe(session, actor, o, "insert", None)
        for o in dirty_objs:
            cols = _PH_WATCH_COLS.get(o.__tablename__)
            if not cols:
                continue
            changed = {}
            for c in cols:
                h = attributes.get_history(o, c)
                if not h.has_changes():
                    continue
                old = h.deleted[0] if h.deleted else None
                new = h.added[0] if h.added else getattr(o, c)
                if old != new:
                    changed[c] = (old, new)
            if changed:
                rows += _ph_describe(session, actor, o, "update", changed)
        for o in del_objs:
            rows += _ph_describe(session, actor, o, "delete", None)

    for r in rows:
        session.add(r)
