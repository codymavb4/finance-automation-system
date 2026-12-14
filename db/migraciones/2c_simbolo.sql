-- Fase 3, Paso 2c: símbolo de cada activo (AAPL, BTC...) y ventas.
--
-- Para el proyecto de Supabase que ya tiene las tablas del Paso 1.
-- En una base nueva no hace falta: db/schema.sql ya trae la columna.
--
-- Cómo aplicarlo: Supabase -> SQL Editor -> New query -> pegar todo -> Run.
-- Se puede correr más de una vez sin problema.

alter table movimientos add column if not exists simbolo text;

alter table movimientos drop constraint if exists movimientos_simbolo_requiere_activo;
alter table movimientos add constraint movimientos_simbolo_requiere_activo
    check (simbolo is null or tipo_activo is not null);

comment on column movimientos.simbolo is
    'Símbolo del activo (AAPL, KO, BTC...). Solo CEDEAR y Crypto. NULL si no aplica o el usuario no lo dijo.';
comment on column movimientos.cantidad is
    'Unidades del activo. Negativa = venta. NULL si el usuario no dijo cuántas.';
