-- Paso 6b: estado "por_monto" (Depende del monto) en el diccionario de jerga.
-- Cuando la IA elige para un concepto una categoría que depende del monto (Gastos Hormiga),
-- la palabra sola no alcanza: el concepto queda marcado y va siempre a la IA.
-- Solo amplía los valores permitidos; no cambia ninguna fila.

begin;
alter table jerga drop constraint jerga_estado_check;
alter table jerga add constraint jerga_estado_check
    check (estado in ('candidata', 'activa', 'en_conflicto', 'bloqueada', 'por_monto'));
commit;
