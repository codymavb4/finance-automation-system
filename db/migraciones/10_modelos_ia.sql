-- IA que se repara sola, parte 2: cadena de modelos en la base (la cambia el chequeo diario).
-- La leen el bot y la app; MODELOS_IA queda de respaldo si la base no responde.
begin;

-- Una fila por modelo y por modo (bot y app tienen cadenas distintas).
-- Orden efectivo: los 'activo' por posicion, después los 'fallando' por posicion.
-- Un suplente (activo con reemplaza) ocupa la posicion del que está fallando.
create table if not exists modelos_ia (
    modo             text not null check (modo in ('bot', 'app')),
    modelo           text not null check (modelo ~ '^(gemini|groq|cerebras|openrouter)/\S+$'),
    estado           text not null default 'activo'
                     check (estado in ('activo', 'fallando', 'candidato', 'fuera')),
    posicion         integer check (posicion >= 1),
    reemplaza        text,
    origen           text not null default 'manual' check (origen in ('semilla', 'manual', 'candidato')),
    fallas_seguidas  integer not null default 0 check (fallas_seguidas >= 0),
    ultimo_chequeo   timestamptz,
    ultimo_resultado text check (char_length(ultimo_resultado) <= 200),
    creado_en        timestamptz not null default now(),
    actualizada_en   timestamptz not null default now(),
    primary key (modo, modelo),
    -- en la cadena (activo o fallando) tiene lugar; candidato o fuera, no
    check ((estado in ('activo', 'fallando')) = (posicion is not null)),
    -- solo un activo puede ser suplente, y nunca de sí mismo
    check (reemplaza is null or (estado = 'activo' and reemplaza <> modelo)),
    -- un candidato de OpenRouter tiene que ser gratuito
    check (origen <> 'candidato' or modelo not like 'openrouter/%' or modelo like '%:free')
);
comment on table modelos_ia is
    'Cadena de modelos de IA por modo. La cambia scripts/chequeo_ia.py; la leen el bot y la app.';

-- Dos activos no pueden ocupar el mismo lugar (el suplente comparte el suyo con el que falla)
create unique index if not exists modelos_ia_lugar on modelos_ia (modo, posicion) where estado = 'activo';

drop trigger if exists modelos_ia_actualizada on modelos_ia;
create trigger modelos_ia_actualizada before update on modelos_ia
    for each row execute function app.marcar_actualizada();

-- Resultado de cada modelo en cada corrida del chequeo (con el reintento ya aplicado)
create table if not exists chequeos_ia (
    id          bigint generated always as identity primary key,
    creado_en   timestamptz not null default now(),
    corrida     text,                     -- id de la corrida de GitHub Actions
    modo        text not null check (modo in ('bot', 'app')),
    modelo      text not null,
    aprobado    boolean not null,
    aciertos    integer not null check (aciertos >= 0),
    total       integer not null check (total >= aciertos),
    mediana_ms  integer check (mediana_ms >= 0),
    causa       text check (char_length(causa) <= 120),   -- vocabulario fijo: "HTTP 429", "demora", "respuesta incorrecta"
    reintentado boolean not null default false
);
create index if not exists chequeos_ia_modelo on chequeos_ia (modo, modelo, creado_en desc);

-- Cada cambio de la cadena, para el panel (parte 3) y para volver atrás
create table if not exists cambios_modelos_ia (
    id            bigint generated always as identity primary key,
    creado_en     timestamptz not null default now(),
    corrida       text,
    modo          text not null check (modo in ('bot', 'app')),
    modelo        text not null,
    accion        text not null check (accion in
                  ('semilla', 'al_final', 'vuelve', 'entra', 'sale', 'manual', 'volver_atras')),
    reemplaza     text,
    motivo        text not null check (char_length(motivo) between 1 and 200),
    lista_antes   text not null,
    lista_despues text not null,
    revertido_en  timestamptz,
    revertido_por bigint references cambios_modelos_ia (id)
);
create index if not exists cambios_modelos_ia_fecha on cambios_modelos_ia (creado_en desc);

-- Igual que las demás: solo el usuario postgres (bot, chequeo, app); nada para la Data API
alter table modelos_ia enable row level security;
alter table chequeos_ia enable row level security;
alter table cambios_modelos_ia enable row level security;
revoke all on modelos_ia, chequeos_ia, cambios_modelos_ia from anon, authenticated;

commit;
