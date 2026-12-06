/**
 * EconoTotal — Marca de hora automática en el borrador.
 *
 * Cada vez que alguien escribe un movimiento en la columna A de la pestaña
 * "Borrador_Finanzas", este script anota en la columna B la fecha y hora
 * exactas (zona horaria de la hoja). El bot nocturno usa esa marca para
 * registrar el movimiento con su fecha real y la cotización de ese día.
 *
 * INSTALACIÓN (una sola vez, en la PLANTILLA MAESTRA):
 *   1. Abrí la hoja > Extensiones > Apps Script.
 *   2. Pegá este archivo completo y guardá.
 *   Listo: onEdit es un activador simple, no pide permisos.
 *   Las hojas que se clonen desde la plantilla llevan el script incluido.
 *   Para hojas de clientes ya creadas, repetí los pasos 1 y 2 en cada una.
 *
 * Nota: los activadores simples solo corren con ediciones de personas
 * (web o app), no con escrituras hechas por la API.
 */

var SHEET_NAME = 'Borrador_Finanzas';
var TEXT_COL = 1;   // A: texto del movimiento
var STAMP_COL = 2;  // B: marca de hora
var FIRST_DATA_ROW = 2; // la fila 1 es el encabezado

function onEdit(e) {
  if (!e || !e.range) return;
  var sheet = e.range.getSheet();
  if (sheet.getName() !== SHEET_NAME) return;

  var startRow = e.range.getRow();
  var startCol = e.range.getColumn();
  var lastCol = e.range.getLastColumn();
  if (startCol > TEXT_COL || lastCol < TEXT_COL) return; // no tocó la columna A

  var numRows = e.range.getNumRows();
  var tz = e.source.getSpreadsheetTimeZone();
  var stamp = Utilities.formatDate(new Date(), tz, 'yyyy-MM-dd HH:mm:ss');

  for (var i = 0; i < numRows; i++) {
    var row = startRow + i;
    if (row < FIRST_DATA_ROW) continue;

    var text = String(sheet.getRange(row, TEXT_COL).getValue()).trim();
    var stampCell = sheet.getRange(row, STAMP_COL);

    if (text === '') {
      stampCell.clearContent();          // borró el movimiento -> borro la marca
    } else if (stampCell.getValue() === '') {
      stampCell.setNumberFormat('@');    // texto plano: que Sheets no lo convierta a fecha
      stampCell.setValue(stamp);         // solo la primera vez: editar el texto no cambia la hora
    }
  }
}
