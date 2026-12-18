-- =====================================================================
-- EconoTotal · Fase 3 · Paso 1 — Tablas en Supabase (PostgreSQL 17)
-- =====================================================================
-- Reemplaza a las hojas de Google Sheets:
--   Registro de Clientes  -> usuarios
--   Base_Datos_Historica  -> movimientos
--   App_Config            -> metas
--   private/ y secrets    -> config_privada
--   (nuevo)               -> claves_api   (clientes externos de /parse)
--
-- Seguridad: dos formas de conectarse a la base.
--   1. Usuario `postgres` (bot, migración, panel de admin): ve todo.
--   2. Rol `econo_app` (la API, en nombre de un usuario): con RLS solo ve
--      las filas del usuario indicado en la variable de sesión
--      `app.usuario_id`. Ejemplo, dentro de una transacción:
--          set local role econo_app;
--          select set_config('app.usuario_id', '42', true);
--          select * from movimientos;   -- solo los del usuario 42
--
-- La Data API de Supabase está apagada y además se les quitan los permisos
-- a `anon` y `authenticated`: nadie entra a las tablas desde afuera.
--
-- Todo corre en una sola transacción: o se crea todo o no se crea nada.
-- =====================================================================

begin;

-- ---------------------------------------------------------------------
-- Rol de la API y función que dice "qué usuario está pidiendo"
-- ---------------------------------------------------------------------
do $$
begin
    if not exists (select 1 from pg_roles where rolname = 'econo_app') then
        create role econo_app nologin;  -- sin contraseña: no se puede entrar con él desde afuera
    end if;
end
$$;

-- `postgres` puede "ponerse" el rol econo_app con SET ROLE
grant econo_app to postgres;

create schema if not exists app;
comment on schema app is 'Funciones internas de EconoTotal (no son tablas de datos).';

create or replace function app.usuario_actual() returns bigint
language sql
stable
as $$
    select nullif(current_setting('app.usuario_id', true), '')::bigint
$$;
comment on function app.usuario_actual() is
    'Usuario en nombre del cual opera la API (variable de sesión app.usuario_id). NULL si no se indicó.';

grant usage on schema public, app to econo_app;
grant execute on function app.usuario_actual() to econo_app;


-- ---------------------------------------------------------------------
-- usuarios  (reemplaza al Registro de Clientes)
-- ---------------------------------------------------------------------
create table usuarios (
    id            bigint generated always as identity primary key,
    email         text not null unique
                  check (email = lower(btrim(email)) and email like '%_@_%'),
    nombre        text not null default '',
    firebase_uid  text unique,          -- se completa la primera vez que entra con Firebase
    estado        text not null default 'pendiente'
                  check (estado in ('pendiente', 'activo', 'pausado')),
    fecha_alta    timestamptz not null default now(),
    sheet_id      text                  -- su hoja de Google: solo durante la transición (se borra en el Paso 9)
);
comment on table usuarios is 'Clientes de EconoTotal. Reemplaza a la hoja "Registro de Clientes".';
comment on column usuarios.estado is 'pendiente = se registró y espera activación; activo; pausado.';


-- ---------------------------------------------------------------------
-- movimientos  (reemplaza a Base_Datos_Historica)
-- ---------------------------------------------------------------------
create table movimientos (
    id                bigint generated always as identity primary key,
    usuario_id        bigint not null references usuarios (id) on delete cascade,
    cargado_en        timestamptz not null,   -- cuándo lo escribió el usuario
    fecha_movimiento  date not null,          -- día del movimiento (hora de Argentina)
    descripcion       text not null,
    categoria         text not null,
    monto             numeric(16, 2) not null, -- en pesos: negativo = gasto, positivo = ingreso
    tipo_activo       text,                    -- 'Dolar Blue', 'Dolar MEP', 'CEDEAR', 'Crypto'... (NULL si no es inversión)
    simbolo           text,                    -- 'AAPL', 'KO', 'BTC'... solo CEDEAR y Crypto (NULL si no aplica o no se sabe)
    cantidad          numeric(24, 8),          -- unidades del activo (8 decimales para cripto); negativa = venta
    cotizacion        numeric(16, 4),          -- precio por unidad en pesos al momento de la operación
    texto_original    text,                    -- lo que escribió el usuario ("súper 15 lucas")
    origen            text not null
                      check (origen in ('migracion', 'bot', 'app', 'api')),
    creado_en         timestamptz not null default now(),  -- cuándo se guardó la fila

    check (cantidad is null or tipo_activo is not null),
    check (simbolo is null or tipo_activo is not null)
);
create index movimientos_usuario_fecha on movimientos (usuario_id, fecha_movimiento desc);

comment on table movimientos is 'Movimientos de cada usuario. Reemplaza a la pestaña Base_Datos_Historica.';
comment on column movimientos.monto is 'Siempre en pesos. Negativo = gasto, positivo = ingreso (igual que en la hoja).';
comment on column movimientos.origen is
    'migracion = copiado de la hoja (Paso 3); bot = bot nocturno; app = carga en el momento; api = sistema externo.';


-- ---------------------------------------------------------------------
-- metas  (reemplaza a App_Config)
-- ---------------------------------------------------------------------
create table metas (
    id              bigint generated always as identity primary key,
    usuario_id      bigint not null references usuarios (id) on delete cascade,
    nombre          text not null,
    monto_objetivo  numeric(16, 2) not null check (monto_objetivo > 0),
    fecha_objetivo  date,                   -- puede no tener fecha
    activa          boolean not null default true,
    creada_en       timestamptz not null default now()
);
-- Igual que hoy: una sola meta vigente por usuario. Las anteriores quedan como historial (activa = false).
create unique index metas_una_activa_por_usuario on metas (usuario_id) where activa;

comment on table metas is 'Metas de ahorro. Reemplaza a App_Config. Una sola activa por usuario; las viejas quedan de historial.';


-- ---------------------------------------------------------------------
-- config_privada  (reemplaza a private/ y a los secrets PARSER_RULES / KEYWORDS_JSON)
-- ---------------------------------------------------------------------
create table config_privada (
    clave           text primary key,       -- 'parser_rules', 'keywords'
    valor           text not null,
    actualizado_en  timestamptz not null default now()
);
comment on table config_privada is
    'Contenido privado del parser (reglas con jerga y palabras clave). Nunca copiar su contenido al repo.';


-- ---------------------------------------------------------------------
-- claves_api  (clientes externos de POST /parse; se usa cuando se decida)
-- ---------------------------------------------------------------------
create table claves_api (
    id             bigint generated always as identity primary key,
    nombre         text not null,           -- a quién se le dio la clave
    prefijo        text not null,           -- primeros caracteres, para reconocerla sin mostrarla entera
    hash           text not null unique,    -- SHA-256 de la clave: la clave completa NUNCA se guarda
    activa         boolean not null default true,
    creada_en      timestamptz not null default now(),
    ultimo_uso_en  timestamptz
);
comment on table claves_api is 'Claves de sistemas externos para POST /parse. Se guarda solo el hash.';


-- ---------------------------------------------------------------------
-- llamadas_ia  (medición de cada intento de llamada a un modelo; Paso 4b)
-- ---------------------------------------------------------------------
create table llamadas_ia (
    id            bigint generated always as identity primary key,
    creada_en     timestamptz not null default now(),
    proveedor     text not null,               -- gemini, groq, openrouter, cerebras
    modelo        text not null,
    modo          text not null check (modo in ('app', 'bot')),
    tarea         text not null,               -- movimientos, metas
    intento       smallint not null default 1, -- 2 = reintento
    duracion_ms   integer not null,
    ok            boolean not null,            -- respondió a tiempo y con JSON válido
    json_valido   boolean,                     -- NULL si no llegó respuesta
    error         text,                        -- causa corta (sin datos del usuario)
    conexion_ms   integer check (conexion_ms  >= 0),  -- DNS + TCP + TLS; NULL: no se midió
    respuesta_ms  integer check (respuesta_ms >= 0)   -- desde conectado hasta el último byte
);
comment on table llamadas_ia is
    'Una fila por intento de llamada a un modelo de IA. Sin textos del usuario: solo tiempos y resultados.';
create index llamadas_ia_modelo_fecha on llamadas_ia (proveedor, modelo, creada_en);


-- ---------------------------------------------------------------------
-- Permisos y RLS (seguridad por fila)
-- ---------------------------------------------------------------------
-- Supabase da por defecto todos los permisos a anon/authenticated en tablas nuevas: se quitan.
revoke all on usuarios, movimientos, metas, config_privada, claves_api, llamadas_ia from anon, authenticated;

alter table usuarios       enable row level security;
alter table movimientos    enable row level security;
alter table metas          enable row level security;
alter table config_privada enable row level security;
alter table claves_api     enable row level security;
alter table llamadas_ia    enable row level security;  -- econo_app sin permisos: solo la conexión de admin

-- Qué puede hacer la API cuando opera en nombre de un usuario
grant select                         on usuarios       to econo_app;
grant select, insert, update, delete on movimientos    to econo_app;
grant select, insert, update, delete on metas          to econo_app;
grant select                         on config_privada to econo_app;
-- claves_api: econo_app no tiene permisos (se valida por la conexión de admin).

create policy usuarios_solo_el_propio on usuarios
    for select to econo_app
    using (id = app.usuario_actual());

create policy movimientos_solo_los_propios on movimientos
    for all to econo_app
    using (usuario_id = app.usuario_actual())
    with check (usuario_id = app.usuario_actual());

create policy metas_solo_las_propias on metas
    for all to econo_app
    using (usuario_id = app.usuario_actual())
    with check (usuario_id = app.usuario_actual());

create policy config_privada_lectura on config_privada
    for select to econo_app
    using (true);

commit;


-- ============================================================
-- Paso 7: último precio conocido por símbolo (compartida, sin datos de usuarios)
-- ============================================================
create table if not exists precios (
    clase        text        not null check (clase in ('CEDEAR', 'Crypto')),
    simbolo      text        not null check (simbolo ~ '^[A-Z0-9][A-Z0-9.\-]{0,11}$'),
    precio       numeric(20, 8) not null check (precio > 0),   -- pesos por unidad
    fuente       text        not null,                         -- data912, BYMA, CriptoYa, CoinGecko
    punta        text        not null check (punta in ('compra', 'último operado', 'promedio')),
    cotizado_en  timestamptz not null,                         -- hora del precio en la fuente
    guardado_en  timestamptz not null default now(),
    primary key (clase, simbolo)
);
comment on table precios is
    'Último precio conocido por símbolo (Paso 7). Compartida; se usa hasta 3 días si las fuentes no responden.';

-- Solo el backend (rol postgres) la lee y escribe: nada para los roles de la API pública
revoke all on precios from anon, authenticated;
alter table precios enable row level security;


-- ============================================================
-- Paso 6: diccionario de jerga que aprende
-- ============================================================
create table if not exists jerga (
    id              bigint generated always as identity primary key,
    usuario_id      bigint references usuarios (id) on delete cascade,   -- null = compartida
    concepto        text        not null check (concepto ~ '^[a-z0-9ñ]+( [a-z0-9ñ]+){0,3}$' and length(concepto) <= 40),
    categoria       text        not null,
    tipo            text        not null check (tipo in ('Gasto', 'Ingreso')),
    descripcion     text        not null,
    estado          text        not null default 'candidata'
                                check (estado in ('candidata', 'activa', 'en_conflicto', 'bloqueada', 'por_monto')),
    observaciones   integer     not null default 1 check (observaciones >= 0),  -- cargas en que la IA dio lo mismo
    ultima_carga    text,                       -- marca de la última carga que contó (no cuenta dos veces la misma)
    conflicto       text,                       -- lo distinto que respondió la IA ("Salidas · Gasto"), para el admin
    usos            integer     not null default 0 check (usos >= 0),           -- veces que el atajo la usó
    ultimo_uso      timestamptz,
    creada_en       timestamptz not null default now(),
    actualizada_en  timestamptz not null default now(),
    unique nulls not distinct (usuario_id, concepto)
);
comment on table jerga is
    'Paso 6: concepto -> categoría y tipo, aprendido de la IA. Por usuario; usuario_id null = compartida (la aprueba el admin).';
create index if not exists jerga_concepto on jerga (concepto);

create table if not exists jerga_diaria (
    fecha              date    not null,          -- día en Argentina
    modo               text    not null check (modo in ('sombra', 'activo')),
    movimientos        integer not null default 0,  -- movimientos procesados (sin metas)
    resueltos_sin_ia   integer not null default 0,  -- modo activo: resueltos por el atajo
    llamadas_evitadas  integer not null default 0,  -- modo activo: cargas que no llamaron a la IA
    sombra_aciertos    integer not null default 0,  -- modo sombra: el diccionario daba lo mismo que la IA
    sombra_fallos      integer not null default 0,  -- modo sombra: el diccionario daba otra cosa
    primary key (fecha, modo)
);
comment on table jerga_diaria is 'Paso 6: contadores del diccionario de jerga por día. Sin datos de usuarios.';

-- Solo el backend (rol postgres) las lee y escribe, como llamadas_ia y precios
revoke all on jerga, jerga_diaria from anon, authenticated;
alter table jerga        enable row level security;
alter table jerga_diaria enable row level security;
