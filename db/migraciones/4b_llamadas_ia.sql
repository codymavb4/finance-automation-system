-- Fase 3, Paso 4b: medición de cada llamada a un modelo de IA.
--
-- Para el proyecto de Supabase que ya tiene las tablas del Paso 1.
-- En una base nueva no hace falta: db/schema.sql ya trae la tabla.
--
-- Cómo aplicarlo: Supabase -> SQL Editor -> New query -> pegar todo -> Run.
-- Se puede correr más de una vez sin problema.

create table if not exists llamadas_ia (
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
    error         text                         -- causa corta (sin datos del usuario)
);
comment on table llamadas_ia is
    'Una fila por intento de llamada a un modelo de IA. Sin textos del usuario: solo tiempos y resultados.';

create index if not exists llamadas_ia_modelo_fecha on llamadas_ia (proveedor, modelo, creada_en);

-- Solo la conexión de admin (bot, dashboard): ni anon, ni authenticated, ni econo_app.
revoke all on llamadas_ia from anon, authenticated;
alter table llamadas_ia enable row level security;
