-- IA que se repara sola, parte 3: panel de la cadena de modelos (cambios a mano y volver atrás).
begin;

-- Un cambio a mano o un "volver atrás" fija los modelos que tocó: el chequeo no los mueve por UNA falla
-- hasta esta fecha (7 días). Si fallan dos noches seguidas, el chequeo los vuelve a acomodar igual.
alter table modelos_ia add column if not exists fijo_hasta timestamptz;
comment on column modelos_ia.fijo_hasta is
    'Fijado a mano (panel) hasta esta fecha: una falla no lo mueve; dos seguidas, sí.';

-- Quién hizo el cambio, y la cadena completa antes y después (para volver atrás sin perder
-- quién está fallando ni a quién reemplaza cada suplente).
alter table cambios_modelos_ia
    add column if not exists autor text not null default 'chequeo' check (autor in ('chequeo', 'panel')),
    add column if not exists cadena_antes jsonb check (cadena_antes is null or jsonb_typeof(cadena_antes) = 'array'),
    add column if not exists cadena_despues jsonb check (cadena_despues is null or jsonb_typeof(cadena_despues) = 'array');

alter table cambios_modelos_ia drop constraint if exists cambios_modelos_ia_revertido_completo;
alter table cambios_modelos_ia add constraint cambios_modelos_ia_revertido_completo
    check ((revertido_en is null) = (revertido_por is null));

-- La cadena nunca queda vacía: un modo con filas tiene que tener al menos un modelo activo.
-- Se controla al confirmar la transacción (deferred): en el medio de un cambio puede no haber.
create or replace function app.cadena_con_activo() returns trigger
language plpgsql as $$
declare
    m text;
begin
    for m in select distinct modo from modelos_ia loop
        if not exists (select 1 from modelos_ia where modo = m and estado = 'activo') then
            raise exception 'La cadena % quedaría sin ningún modelo activo: no se guarda el cambio.', m
                using errcode = 'check_violation';
        end if;
    end loop;
    return null;
end;
$$;

drop trigger if exists modelos_ia_nunca_vacia on modelos_ia;
create constraint trigger modelos_ia_nunca_vacia
    after insert or update or delete on modelos_ia
    deferrable initially deferred
    for each row execute function app.cadena_con_activo();

commit;
