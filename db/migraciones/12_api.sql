-- =====================================================================
-- EconoTotal · Migración 12 — API con FastAPI (Fase 2). Aplicada el 26/12/2026.
-- =====================================================================
-- 1. movimientos: de dónde salió el precio cuando el monto lo calculó la app
--    ("compré 0.01 BTC" sin monto) y cuándo se editó a mano.
-- 2. jerga: la API (rol econo_app) lee las palabras propias y las compartidas,
--    y solo escribe las propias.
-- No cambia nada para el bot ni para la app de Streamlit: entran como
-- `postgres`, que es dueño de las tablas y no pasa por la seguridad por fila.
-- Todo en una sola transacción: o se aplica todo o nada.
-- =====================================================================

begin;

-- 1. movimientos ------------------------------------------------------
alter table movimientos
    add column if not exists precio_fuente      text,          -- CriptoYa, data912...: null = el monto lo dijo el usuario
    add column if not exists precio_cotizado_en timestamptz,   -- hora del precio en la fuente
    add column if not exists editado_en         timestamptz;   -- última edición a mano (null = como lo cargó la IA)

alter table movimientos drop constraint if exists movimientos_precio_completo;
alter table movimientos add constraint movimientos_precio_completo
    check ((precio_fuente is null) = (precio_cotizado_en is null));

comment on column movimientos.precio_fuente is
    'Si el monto lo calculó la app con el precio del momento (compra sin monto): la fuente del precio. Null = monto del usuario.';
comment on column movimientos.editado_en is 'Última vez que el usuario editó el movimiento a mano. Null = sin editar.';

-- 2. jerga para la API ------------------------------------------------
grant select, insert, update on jerga to econo_app;

drop policy if exists jerga_lectura_propia_y_compartida on jerga;
create policy jerga_lectura_propia_y_compartida on jerga
    for select to econo_app
    using (usuario_id = app.usuario_actual() or usuario_id is null);

drop policy if exists jerga_alta_propia on jerga;
create policy jerga_alta_propia on jerga
    for insert to econo_app
    with check (usuario_id = app.usuario_actual());

drop policy if exists jerga_cambio_propio on jerga;
create policy jerga_cambio_propio on jerga
    for update to econo_app
    using (usuario_id = app.usuario_actual())
    with check (usuario_id = app.usuario_actual());

commit;
