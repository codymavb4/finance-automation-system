/**
 * EconoTotal — Alta automática de clientes (Apps Script publicado como app web).
 *
 * POR QUÉ EXISTE
 * La Service Account del bot no puede crear archivos en Drive (Google les sacó
 * la cuota a las cuentas creadas después del 15/04/2025). Este script corre
 * CON TU CUENTA: la copia de la plantilla queda en tu Drive y usa tu cuota.
 *
 * QUÉ HACE (cuando el panel de admin le manda {token, nombre, email}):
 *   1. Verifica el token secreto.
 *   2. Verifica que el email no esté ya en el Registro de Clientes.
 *   3. Verifica que la plantilla esté vacía.
 *   4. Copia la plantilla ("EconoTotal - <nombre>"), con su Apps Script incluido.
 *   5. La comparte como Editor con el cliente y con el bot.
 *   6. Agrega al cliente al Registro de Clientes (estado "activo").
 *
 * INSTALACIÓN: ver README, sección "Alta automática de clientes".
 * Propiedades del script (Configuración del proyecto > Propiedades del script):
 *   ALTA_TOKEN   -> lo genera la función generarToken()
 *   TEMPLATE_ID  -> ID de la PLANTILLA MAESTRA
 *   REGISTRY_ID  -> ID de la hoja "Registro de Clientes"
 *   BOT_EMAIL    -> email de la Service Account
 */

function doPost(e) {
  try {
    var body = JSON.parse(e.postData.contents);
    var props = PropertiesService.getScriptProperties();

    if (!body.token || body.token !== props.getProperty('ALTA_TOKEN')) {
      return json_({ success: false, error: 'Token inválido.' });
    }

    var nombre = String(body.nombre || '').trim();
    var email = String(body.email || '').trim().toLowerCase();
    if (!nombre || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      return json_({ success: false, error: 'Nombre o email inválido.' });
    }

    var lock = LockService.getScriptLock();
    lock.waitLock(30000); // evita dos altas simultáneas del mismo email
    try {
      var registro = SpreadsheetApp.openById(props.getProperty('REGISTRY_ID')).getSheetByName('Clientes');
      var filas = registro.getDataRange().getValues();
      for (var i = 1; i < filas.length; i++) {
        if (String(filas[i][0]).trim().toLowerCase() === email) {
          return json_({ success: false, error: email + ' ya está en el Registro de Clientes.' });
        }
      }

      var templateId = props.getProperty('TEMPLATE_ID');
      var plantilla = SpreadsheetApp.openById(templateId);
      var tabs = ['Base_Datos_Historica', 'Borrador_Finanzas'];
      for (var t = 0; t < tabs.length; t++) {
        var hoja = plantilla.getSheetByName(tabs[t]);
        if (hoja && hoja.getLastRow() > 1) {
          return json_({ success: false, error: 'La plantilla tiene datos en ' + tabs[t] + ': no se clona.' });
        }
      }

      var copia = DriveApp.getFileById(templateId).makeCopy('EconoTotal - ' + nombre);
      copia.addEditor(email);
      copia.addEditor(props.getProperty('BOT_EMAIL'));

      var fecha = Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd HH:mm');
      registro.appendRow([email, nombre, copia.getId(), 'activo', fecha]);

      return json_({ success: true, sheet_id: copia.getId(), sheet_name: copia.getName(), url: copia.getUrl() });
    } finally {
      lock.releaseLock();
    }
  } catch (err) {
    return json_({ success: false, error: String(err) });
  }
}

/** Ejecutala UNA vez desde el editor: crea el token secreto y lo muestra en el registro. */
function generarToken() {
  var token = Utilities.getUuid() + Utilities.getUuid();
  PropertiesService.getScriptProperties().setProperty('ALTA_TOKEN', token);
  Logger.log('ALTA_TOKEN = ' + token);
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
