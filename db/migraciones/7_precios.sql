-- Paso 7: último precio conocido de cada CEDEAR y cripto (tabla compartida, no por usuario).
-- Una fila por (clase, símbolo), que se pisa con cada precio nuevo. La app la lee solo si las
-- fuentes no responden, y solo si el precio tiene 3 días o menos (lo filtra la consulta).
-- Sin datos de usuarios: solo símbolos y precios públicos.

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
