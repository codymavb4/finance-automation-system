-- IA que se repara sola, parte 4: cargas pendientes.
-- Si al cargar no responde ningún modelo de IA (o no hay cotización), el texto queda acá con la
-- hora original y se procesa después (la app al abrirse, el bot nocturno). Pensada para reemplazar
-- en el paso 5 al borrador de Google Sheets: no depende de dónde vino la carga (columna origen).
-- Se aplica una sola vez en Supabase > SQL Editor. Se puede volver a correr sin romper nada.

begin;

create table if not exists cargas_pendientes (
    id               bigint generated always as identity primary key,
    usuario_id       bigint      not null references usuarios (id) on delete cascade,
    clave_envio      uuid        not null unique,  -- la genera la app una vez por envío: un doble clic o un reintento no duplica
    origen           text        not null check (origen in ('app', 'api', 'bot')),
    texto            text        not null check (length(btrim(texto)) between 1 and 5000),  -- lo que escribió, tal cual
    cargado_en       timestamptz not null,   -- cuándo lo escribió el usuario: fecha y cotización del movimiento
    estado           text        not null default 'pendiente'
                                 check (estado in ('pendiente', 'procesando', 'procesada', 'fallida', 'descartada')),
    intentos         integer     not null default 0 check (intentos >= 0),
    proximo_intento  timestamptz not null default now(),
    tomada_en        timestamptz,            -- cuándo pasó a 'procesando' (si queda trabada, vuelve a pendiente)
    ultimo_error     text        check (length(ultimo_error) <= 300),  -- solo el motivo: nunca el texto ni montos
    procesada_en     timestamptz,
    movimientos      integer     check (movimientos >= 0),             -- cuántos movimientos generó
    avisada          boolean     not null default false,               -- ya se le mostró al usuario que se procesó
    creada_en        timestamptz not null default now(),
    actualizada_en   timestamptz not null default now(),

    check (estado <> 'procesando' or tomada_en is not null),
    check (estado <> 'procesada' or procesada_en is not null)
);

comment on table cargas_pendientes is
    'Cargas que no se pudieron procesar en el momento (IA o cotización caídas). Se procesan después con la hora original.';
comment on column cargas_pendientes.origen is
    'app = carga en el momento; api = sistema externo; bot = borrador u otra entrada del bot. Mismos valores que movimientos.origen.';

-- Lo que procesa el bot y la app: las pendientes cuyo turno llegó, de la más vieja a la más nueva
create index if not exists cargas_pendientes_turno on cargas_pendientes (estado, proximo_intento, cargado_en);
-- El recuadro de pendientes y los avisos de cada usuario
create index if not exists cargas_pendientes_usuario on cargas_pendientes (usuario_id, estado, cargado_en);
-- Sin índice por texto a propósito: dos cargas iguales pueden ser dos gastos reales (dos cafés).
-- Los duplicados por doble clic o reintento los frena clave_envio; si el texto es igual a una
-- pendiente, la app le pregunta al usuario si es otra.

-- actualizada_en se pone sola en cada update (app, bot o API futura: nadie se la puede olvidar)
create or replace function app.marcar_actualizada() returns trigger
    language plpgsql as $$
begin
    new.actualizada_en := now();
    return new;
end;
$$;

drop trigger if exists cargas_pendientes_actualizada on cargas_pendientes;
create trigger cargas_pendientes_actualizada
    before update on cargas_pendientes
    for each row execute function app.marcar_actualizada();

-- Seguridad igual que movimientos: el backend (postgres) ve todo; la API futura (econo_app) solo las propias
revoke all on cargas_pendientes from anon, authenticated;
alter table cargas_pendientes enable row level security;
grant select, insert, update on cargas_pendientes to econo_app;

drop policy if exists cargas_pendientes_solo_las_propias on cargas_pendientes;
create policy cargas_pendientes_solo_las_propias on cargas_pendientes
    for all to econo_app
    using (usuario_id = app.usuario_actual())
    with check (usuario_id = app.usuario_actual());

commit;
