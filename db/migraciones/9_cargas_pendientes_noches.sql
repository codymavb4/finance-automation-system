-- IA que se repara sola, parte 4b: noches que el bot intentó procesar cada carga pendiente.
-- intentos cuenta TODOS los intentos (app y bot); noches, solo los del bot nocturno.
--   - Reintentos desde la app (5 min, 30 min, 2 h): los de la app son intentos - noches.
--   - A las 3 noches sin poder procesarla, pasa a 'fallida' (Reintentar o Descartar).
-- Se aplica una sola vez en Supabase > SQL Editor. Se puede volver a correr sin romper nada.

begin;

alter table cargas_pendientes
    add column if not exists noches integer not null default 0 check (noches >= 0);

comment on column cargas_pendientes.noches is
    'Noches en que el bot intentó procesarla. A las 3 pasa a fallida. intentos - noches = intentos desde la app.';

commit;
