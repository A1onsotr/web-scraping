"""Esquema:

supermercado ─┬─< categoria_super >─ categoria_canonica
              │         │
              └─< producto ─< precio >─┘      (precio = observación de un producto, en una categoría, en una fecha)
"""
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Supermercado(Base):
    __tablename__ = "supermercado"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True)
    nombre: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(200))


class CategoriaCanonica(Base):
    """Categoría común entre supermercados (ej. 'botilleria')."""
    __tablename__ = "categoria_canonica"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    nombre: Mapped[str] = mapped_column(String(150))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categoria_canonica.id"))


class CategoriaSuper(Base):
    """Categoría tal como la llama cada supermercado, y a qué canónica corresponde (NULL = sin clasificar)."""
    __tablename__ = "categoria_super"
    __table_args__ = (UniqueConstraint("supermercado_id", "slug_origen"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    supermercado_id: Mapped[int] = mapped_column(ForeignKey("supermercado.id"))
    slug_origen: Mapped[str] = mapped_column(String(150))
    categoria_canonica_id: Mapped[int | None] = mapped_column(ForeignKey("categoria_canonica.id"), index=True)


class Producto(Base):
    __tablename__ = "producto"
    __table_args__ = (UniqueConstraint("supermercado_id", "sku"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    supermercado_id: Mapped[int] = mapped_column(ForeignKey("supermercado.id"))
    sku: Mapped[str] = mapped_column(String(500))          # refId; si falta, url o nombre
    nombre: Mapped[str | None] = mapped_column(Text)
    marca: Mapped[str | None] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Precio(Base):
    __tablename__ = "precio"
    __table_args__ = (
        UniqueConstraint("producto_id", "categoria_super_id", "fecha"),
        Index("ix_precio_catsuper_fecha", "categoria_super_id", "fecha"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    producto_id: Mapped[int] = mapped_column(ForeignKey("producto.id"))
    categoria_super_id: Mapped[int] = mapped_column(ForeignKey("categoria_super.id"))
    fecha: Mapped[date] = mapped_column(Date, index=True)
    precio: Mapped[int | None] = mapped_column(Integer)
    precio_antes: Mapped[int | None] = mapped_column(Integer)
    cantidad: Mapped[str | None] = mapped_column(String(100))
    precio_x_kg: Mapped[int | None] = mapped_column(Integer)
    categoria_ruta: Mapped[str | None] = mapped_column(Text)   # ruta de subcategorías (campo 'category' del sitio)
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
