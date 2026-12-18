-- Paso 4b (ajuste): duración de la conexión y de la respuesta por separado en llamadas_ia.
-- Las filas viejas quedan con las dos columnas vacías (NULL): no hay valor por defecto.
-- NULL también en las nuevas cuando no se llegó a medir (llamada cortada antes de conectarse)
-- o cuando el proveedor no las da (Gemini usa otra librería).

alter table llamadas_ia
    add column if not exists conexion_ms  integer check (conexion_ms  >= 0),  -- DNS + TCP + TLS
    add column if not exists respuesta_ms integer check (respuesta_ms >= 0);  -- desde conectado hasta el último byte

comment on column llamadas_ia.conexion_ms  is 'Milisegundos para conectarse (DNS + TCP + TLS). NULL: no se midió.';
comment on column llamadas_ia.respuesta_ms is 'Milisegundos desde conectado hasta el último byte. NULL: no se midió o se cortó antes.';
