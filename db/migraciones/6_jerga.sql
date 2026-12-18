-- Paso 6: diccionario de jerga que aprende.
-- jerga: lo que la IA respondió para un concepto ("birra" -> Comida, Gasto). Por usuario; las
--   compartidas (usuario_id null) las crea solo el admin, cuando 3 usuarios tienen la misma entrada.
--   Nunca guarda montos ni el texto completo: solo el concepto normalizado (hasta 4 palabras).
-- jerga_diaria: contadores por día, sin datos de usuarios (Panel de Admin).

create table if not exists jerga (
    id              bigint generated always as identity primary key,
    usuario_id      bigint references usuarios (id) on delete cascade,   -- null = compartida
    concepto        text        not null check (concepto ~ '^[a-z0-9ñ]+( [a-z0-9ñ]+){0,3}$' and length(concepto) <= 40),
    categoria       text        not null,
    tipo            text        not null check (tipo in ('Gasto', 'Ingreso')),
    descripcion     text        not null,
    estado          text        not null default 'candidata'
                                check (estado in ('candidata', 'activa', 'en_conflicto', 'bloqueada')),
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
