(() => {
  const legalBase = `PRIMERO.- El Texto Único Ordenado de la Ley N.° 27444, aprobado por Decreto Supremo N.° 004-2019-JUS, reconoce en el artículo 255, numeral 3, el derecho a formular descargos dentro del procedimiento sancionador.
SEGUNDO.- El artículo 248 del TUO de la Ley N.° 27444 establece los principios de la potestad sancionadora, que deben observarse según las circunstancias acreditadas del caso.
TERCERO.- Los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444 regulan el requisito de motivación y su contenido en los actos administrativos.
CUARTO.- El artículo 10 del TUO de la Ley N.° 27444 contempla las causales de nulidad. Solicito contrastar los hechos con el CUIS y la ordenanza municipal aplicable [identificar ordenanza y código], sin perjuicio de la evaluación que corresponda a la autoridad.`;

  const templates = {
    'Escrito de Descargo de Multa': {
      variants: [
        {
          value: 'primerizo',
          label: 'Primera infracción / primer descargo',
          suggestion: 'Hechos breves: indica cuándo recibiste la notificación, qué ocurrió y cualquier antecedente relevante que puedas acreditar.',
          asunto: 'Formulo descargo contra la Papeleta/Resolución N.° [N.° de expediente]',
          hechos: `PRIMERO.- Con fecha [fecha de notificación] recibí la Papeleta/Resolución N.° [N.° de expediente], que atribuye [descripción de la imputación].
SEGUNDO.- Sobre lo ocurrido, preciso lo siguiente: [Describe los hechos, el lugar, la fecha y las circunstancias]. Solicito que se valoren estos hechos y los documentos que adjunto. La Papeleta/Resolución no explica de manera suficiente la relación entre los hechos y la infracción atribuida; solicito que se revise su motivación y el respeto de mi derecho de defensa.
TERCERO.- De corresponder y si resulta pertinente para la evaluación, solicito que se considere que esta es mi primera presentación respecto de estos hechos, conforme a los antecedentes que obran en el expediente.`,
          derecho: legalBase,
          pedido: `Solicito que se admita este descargo, se evalúen integralmente los hechos y medios probatorios y, de verificarse que la imputación no se encuentra acreditada o presenta un vicio relevante, se deje sin efecto la Papeleta/Resolución N.° [N.° de expediente] y se disponga el archivo del procedimiento.`
        },
        {
          value: 'error_material',
          label: 'Error material en la papeleta o resolución',
          suggestion: 'Hechos breves: identifica el dato equivocado, el dato correcto y el documento que permite comprobarlo.',
          asunto: 'Formulo descargo por error material en la Papeleta/Resolución N.° [N.° de expediente]',
          hechos: `PRIMERO.- La Papeleta/Resolución N.° [N.° de expediente], notificada el [fecha], contiene el siguiente dato que considero incorrecto: [indicar dato].
SEGUNDO.- El dato correcto es [indicar dato correcto], como se acredita con [documento o medio probatorio]. [Describe cómo el error se relaciona con los hechos imputados].
TERCERO.- La Papeleta/Resolución no explica de manera suficiente la relación entre los hechos y la infracción atribuida. Solicito que se revise su motivación, el efecto del error y el respeto de mi derecho de defensa.`,
          derecho: legalBase,
          pedido: `Solicito que se admita este descargo y se verifique el error material descrito. Si la revisión confirma que afecta la validez o sustento de la imputación, solicito que se deje sin efecto la Papeleta/Resolución N.° [N.° de expediente] y se archive el procedimiento.`
        },
        {
          value: 'pago_efectuado',
          label: 'Multa pagada / pago ya efectuado',
          suggestion: 'Hechos breves: precisa fecha, monto, medio de pago y número de operación; adjunta el comprobante.',
          asunto: 'Solicito revisar la Papeleta/Resolución N.° [N.° de expediente] por pago efectuado',
          hechos: `PRIMERO.- Con fecha [fecha de pago] realicé el pago de [monto] correspondiente a [concepto], mediante [medio de pago], operación N.° [número de operación].
SEGUNDO.- Adjunto el comprobante y solicito que se contraste con los registros municipales, pues la Papeleta/Resolución N.° [N.° de expediente] aún figura como pendiente o genera un cobro que considero duplicado.
TERCERO.- [Describe cualquier comunicación previa o respuesta recibida]. La Papeleta/Resolución no explica de manera suficiente la relación entre los hechos y el cobro que se mantiene; solicito que se revise su motivación y el estado de mi obligación.`,
          derecho: legalBase,
          pedido: `Solicito que se admita esta presentación, se verifique el pago con el comprobante y los registros correspondientes y, de confirmarse, se actualice el estado de la obligación y se deje sin efecto cualquier cobranza duplicada vinculada al expediente.`
        }
      ]
    },
    'Recurso de Reconsideración': {
      variants: [
        {
          value: 'nueva_prueba',
          label: 'Presento nueva prueba',
          suggestion: 'Hechos breves: identifica cada nueva prueba, qué acredita y por qué no fue valorada anteriormente.',
          asunto: 'Interpongo recurso de reconsideración contra la Resolución N.° [N.° de expediente]',
          hechos: `PRIMERO.- Fui notificado(a) con la Resolución N.° [N.° de expediente] el [fecha de notificación], que resolvió [resumen de lo decidido].
SEGUNDO.- Presento como nueva prueba [identificar documento o medio probatorio], que no fue valorada al emitirse la resolución y que acredita [hecho que sustenta].
TERCERO.- La nueva prueba se relaciona directamente con [punto controvertido]. Solicito que sea incorporada y evaluada junto con los demás antecedentes.`,
          derecho: `PRIMERO.- El artículo 219 del TUO de la Ley N.° 27444 regula el recurso de reconsideración y la presentación de nueva prueba, salvo los supuestos legalmente exceptuados.
SEGUNDO.- Los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444 exigen que la decisión administrativa se encuentre motivada.
TERCERO.- El artículo 248 del TUO de la Ley N.° 27444 establece principios aplicables a la potestad sancionadora, cuando corresponda.
CUARTO.- Solicito que la evaluación considere el expediente, la nueva prueba ofrecida y las disposiciones del CUIS y la ordenanza municipal aplicable [identificar].`,
          pedido: `Solicito que se admita el recurso por cumplir los requisitos aplicables, se incorpore y valore la nueva prueba y, luego de su evaluación, se revoque o modifique la Resolución N.° [N.° de expediente] en el extremo impugnado.`
        },
        {
          value: 'error_material',
          label: 'Error en los hechos o en la valoración',
          suggestion: 'Hechos breves: señala el extremo de la resolución que cuestionas y contrástalo con la evidencia del expediente.',
          asunto: 'Interpongo recurso de reconsideración contra la Resolución N.° [N.° de expediente]',
          hechos: `PRIMERO.- Fui notificado(a) con la Resolución N.° [N.° de expediente] el [fecha], que concluyó [resumen de lo decidido].
SEGUNDO.- Cuestiono la valoración de [hecho o documento], porque [explicar de forma concreta la omisión o el error].
TERCERO.- Ofrezco como sustento [identificar nueva prueba o documento] y explico su relación con el punto controvertido: [describir].`,
          derecho: `PRIMERO.- El artículo 219 del TUO de la Ley N.° 27444 regula el recurso de reconsideración y la presentación de nueva prueba, salvo los supuestos legalmente exceptuados.
SEGUNDO.- Los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444 exigen que la decisión administrativa se encuentre motivada.
TERCERO.- El artículo 248 del TUO de la Ley N.° 27444 establece principios aplicables a la potestad sancionadora, cuando corresponda.
CUARTO.- Solicito que la evaluación considere el expediente, la nueva prueba ofrecida y las disposiciones del CUIS y la ordenanza municipal aplicable [identificar].`,
          pedido: `Solicito que se admita el recurso, se evalúe el error expuesto y la prueba que acompaño y, de corresponder, se revoque o modifique la Resolución N.° [N.° de expediente] en el extremo impugnado.`
        }
      ]
    },
    'Solicitud de Licencia - FUT': {
      variants: [
        {
          value: 'primera_vez',
          label: 'Solicitud inicial',
          suggestion: 'Hechos breves: describe el giro, la ubicación del establecimiento y los documentos que acompañas.',
          asunto: 'Solicito licencia de funcionamiento para [giro del establecimiento]',
          hechos: `PRIMERO.- Solicito la evaluación de mi solicitud de licencia de funcionamiento para el establecimiento ubicado en [dirección completa], destinado al giro de [giro].
SEGUNDO.- El establecimiento cuenta con [describir condiciones y documentación presentada]. Adjunto el Formulario Único de Trámite y los requisitos que corresponden según el procedimiento vigente.
TERCERO.- [Añade cualquier dato relevante sobre el local, titularidad o fecha prevista de inicio].`,
          derecho: `PRIMERO.- La solicitud debe evaluarse conforme al TUO de la Ley N.° 27444, aprobado por Decreto Supremo N.° 004-2019-JUS, y al procedimiento vigente aplicable.
SEGUNDO.- Solicito que se verifique el cumplimiento de los requisitos publicados en el TUPA municipal vigente para el giro y nivel de riesgo que correspondan.
TERCERO.- La decisión debe expresar sus fundamentos y las normas aplicadas, conforme a los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444.
CUARTO.- Identifico como documentos adjuntos: [enumerar documentos presentados].`,
          pedido: `Solicito que se admita y evalúe el Formulario Único de Trámite y sus anexos y, de cumplirse los requisitos del procedimiento aplicable, se otorgue la licencia de funcionamiento solicitada.`
        },
        {
          value: 'subsanacion',
          label: 'Subsanación de observaciones',
          suggestion: 'Hechos breves: transcribe cada observación, explica cómo la subsanas y enumera el documento adjunto.',
          asunto: 'Subsanación de observaciones del expediente N.° [N.° de expediente]',
          hechos: `PRIMERO.- En el expediente N.° [N.° de expediente] solicité una licencia de funcionamiento para el giro [giro], en el establecimiento ubicado en [dirección].
SEGUNDO.- Mediante comunicación de fecha [fecha], se formularon estas observaciones: [transcribir o resumir].
TERCERO.- Por este escrito subsano las observaciones de la siguiente manera: [explicar cada subsanación] y acompaño [enumerar documentos].`,
          derecho: `PRIMERO.- La solicitud debe evaluarse conforme al TUO de la Ley N.° 27444, aprobado por Decreto Supremo N.° 004-2019-JUS, y al procedimiento vigente aplicable.
SEGUNDO.- Solicito que se verifique el cumplimiento de los requisitos publicados en el TUPA municipal vigente para el giro y nivel de riesgo que correspondan.
TERCERO.- La decisión debe expresar sus fundamentos y las normas aplicadas, conforme a los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444.
CUARTO.- Identifico como documentos adjuntos: [enumerar documentos presentados].`,
          pedido: `Solicito que se tengan por subsanadas las observaciones indicadas, se incorporen los documentos adjuntos al expediente N.° [N.° de expediente] y continúe la evaluación de mi solicitud.`
        }
      ]
    },
    'Reclamo por Cobro Indebido': {
      variants: [
        {
          value: 'pago_efectuado',
          label: 'Pago ya efectuado',
          suggestion: 'Hechos breves: indica el concepto, monto y fecha del pago; adjunta el recibo o constancia.',
          asunto: 'Reclamo por cobro indebido de [concepto / expediente]',
          hechos: `PRIMERO.- En fecha [fecha] se me requirió el pago de [concepto], por el monto de [monto], relacionado con el expediente N.° [N.° de expediente].
SEGUNDO.- Ya realicé el pago el [fecha de pago], mediante [medio de pago], operación o recibo N.° [número]. Adjunto la constancia correspondiente.
TERCERO.- Solicito que se contraste el comprobante con los registros municipales y se me informe el resultado de la verificación.`,
          derecho: legalBase,
          pedido: `Solicito que se admita el reclamo, se verifique el pago y los registros del expediente y, si se confirma el cobro duplicado o indebido, se actualice la obligación y se disponga la devolución o compensación que corresponda conforme al procedimiento aplicable.`
        },
        {
          value: 'error_material',
          label: 'Error en el monto o concepto',
          suggestion: 'Hechos breves: compara el monto o concepto cobrado con el documento municipal que sustenta el cálculo.',
          asunto: 'Reclamo por cobro indebido en el expediente N.° [N.° de expediente]',
          hechos: `PRIMERO.- Se me requiere el pago de [monto cobrado] por el concepto [concepto], vinculado al expediente N.° [N.° de expediente].
SEGUNDO.- Considero que existe un error en [monto, concepto o periodo], porque [explicar la diferencia y el cálculo que corresponda].
TERCERO.- Acompaño [recibos, resolución, estado de cuenta u otros documentos] para que se contraste el cobro con sus antecedentes.`,
          derecho: legalBase,
          pedido: `Solicito que se admita el reclamo y se revise el cálculo y sustento del cobro. Si se verifica un error, solicito que se rectifique el monto o concepto y se informe el resultado de la revisión.`
        },
        {
          value: 'duplicado',
          label: 'Cobro duplicado',
          suggestion: 'Hechos breves: identifica los dos cargos o recibos y explica por qué corresponden a una misma obligación.',
          asunto: 'Reclamo por cobro duplicado del expediente N.° [N.° de expediente]',
          hechos: `PRIMERO.- He recibido dos cobros vinculados a [concepto u obligación], identificados como [primer recibo o cargo] y [segundo recibo o cargo].
SEGUNDO.- Ambos aparentan corresponder a la misma obligación porque [explicar coincidencia de concepto, periodo o expediente].
TERCERO.- Adjunto los documentos disponibles para que se verifique si existe duplicidad y se determine el estado correcto de la obligación.`,
          derecho: legalBase,
          pedido: `Solicito que se admita el reclamo, se contrasten ambos cargos con los registros municipales y, de comprobarse la duplicidad, se anule el cargo repetido y se actualice el estado de cuenta.`
        }
      ]
    },
    'Solicitud de Fraccionamiento de Multa': {
      variants: [
        {
          value: 'cuotas',
          label: 'Pago en cuotas',
          suggestion: 'Hechos breves: señala el monto pendiente y una propuesta de cuotas que puedas cumplir.',
          asunto: 'Solicito fraccionamiento de la multa del expediente N.° [N.° de expediente]',
          hechos: `PRIMERO.- Mantengo una obligación pendiente asociada al expediente N.° [N.° de expediente], por el monto que figura en [resolución o estado de cuenta].
SEGUNDO.- Solicito evaluar su fraccionamiento en [número] cuotas de [monto propuesto], con vencimientos a partir de [fecha propuesta].
TERCERO.- Adjunto [documentos de sustento] y solicito que se me informe el cronograma y las condiciones aplicables antes de efectuar pagos bajo una propuesta no aprobada.`,
          derecho: `PRIMERO.- La solicitud se sujeta al TUO de la Ley N.° 27444, aprobado por Decreto Supremo N.° 004-2019-JUS, y a las reglas municipales vigentes sobre fraccionamiento.
SEGUNDO.- Solicito que se verifiquen los requisitos, límites, cuotas y conceptos comprendidos en el TUPA y la ordenanza municipal aplicable [identificar].
TERCERO.- La decisión que resuelva la solicitud debe indicar los fundamentos y condiciones aplicables, conforme a los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444.
CUARTO.- Acompaño los documentos disponibles para sustentar mi solicitud: [enumerar].`,
          pedido: `Solicito que se admita y evalúe el fraccionamiento de la obligación del expediente N.° [N.° de expediente] y, de cumplir los requisitos municipales vigentes, se apruebe un cronograma de pago en cuotas.`
        },
        {
          value: 'dificultad_economica',
          label: 'Dificultad para pagar al contado',
          suggestion: 'Hechos breves: explica brevemente tu situación y adjunta documentos pertinentes, evitando datos sensibles innecesarios.',
          asunto: 'Solicito fraccionamiento de la multa del expediente N.° [N.° de expediente]',
          hechos: `PRIMERO.- La obligación vinculada al expediente N.° [N.° de expediente] asciende, según [documento], a [monto].
SEGUNDO.- Actualmente no me es posible cancelarla al contado debido a [describir brevemente la circunstancia relevante].
TERCERO.- Propongo pagar en [número] cuotas de [monto] y acompaño [documentos de sustento, si corresponde].`,
          derecho: `PRIMERO.- La solicitud se sujeta al TUO de la Ley N.° 27444, aprobado por Decreto Supremo N.° 004-2019-JUS, y a las reglas municipales vigentes sobre fraccionamiento.
SEGUNDO.- Solicito que se verifiquen los requisitos, límites, cuotas y conceptos comprendidos en el TUPA y la ordenanza municipal aplicable [identificar].
TERCERO.- La decisión que resuelva la solicitud debe indicar los fundamentos y condiciones aplicables, conforme a los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444.
CUARTO.- Acompaño los documentos disponibles para sustentar mi solicitud: [enumerar].`,
          pedido: `Solicito que se evalúe mi situación y se autorice, si corresponde conforme a la normativa municipal vigente, el pago fraccionado de la obligación del expediente N.° [N.° de expediente].`
        },
        {
          value: 'pago_parcial',
          label: 'Ya realicé un pago parcial',
          suggestion: 'Hechos breves: registra fecha, monto y comprobante del abono; pide que el saldo se calcule descontándolo.',
          asunto: 'Solicito fraccionamiento del saldo de la multa del expediente N.° [N.° de expediente]',
          hechos: `PRIMERO.- La obligación del expediente N.° [N.° de expediente] figura por [monto total o saldo indicado].
SEGUNDO.- El [fecha] aboné [monto pagado], según comprobante N.° [número], por lo que solicito que se verifique y descuente del saldo pendiente.
TERCERO.- Respecto del saldo que resulte, propongo [número] cuotas de [monto propuesto], sujeto a la evaluación y aprobación municipal.`,
          derecho: `PRIMERO.- La solicitud se sujeta al TUO de la Ley N.° 27444, aprobado por Decreto Supremo N.° 004-2019-JUS, y a las reglas municipales vigentes sobre fraccionamiento.
SEGUNDO.- Solicito que se verifiquen los requisitos, límites, cuotas y conceptos comprendidos en el TUPA y la ordenanza municipal aplicable [identificar].
TERCERO.- La decisión que resuelva la solicitud debe indicar los fundamentos y condiciones aplicables, conforme a los artículos 3, numeral 4, y 6 del TUO de la Ley N.° 27444.
CUARTO.- Acompaño el comprobante del abono y los demás documentos disponibles: [enumerar].`,
          pedido: `Solicito que se verifique el abono efectuado, se determine el saldo pendiente y se evalúe su fraccionamiento en cuotas conforme a los requisitos municipales vigentes.`
        }
      ]
    }
  };

  function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, char => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
  }

  function formatText(value) {
    return escapeHtml(value)
      .replace(/(\[[^\]\n]{1,100}\])/g, '<mark data-pending>$1</mark>')
      .replace(/\n/g, '<br>');
  }

  function field(value, label) {
    const text = String(value ?? '').trim();
    return text ? formatText(text) : `<mark data-pending>[${escapeHtml(label)}]</mark>`;
  }

  function dateText(value) {
    if (!value) return '<mark data-pending>[Fecha]</mark>';
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
    if (!match) return formatText(value);
    const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
    return new Intl.DateTimeFormat('es-PE', {
      day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC'
    }).format(date);
  }

  function render(values, design) {
    const authority = String(values.autoridad ?? '').trim() || '[Autoridad]';
    const entity = String(values.entidad ?? '').trim() || '[Entidad]';
    const destination = `${authority} DE LA ${entity}`.toUpperCase();
    const location = [
      values.provincia ? `provincia de ${formatText(values.provincia)}` : 'provincia de <mark data-pending>[Provincia]</mark>',
      values.departamento ? `departamento de ${formatText(values.departamento)}` : 'departamento de <mark data-pending>[Departamento]</mark>'
    ].join(', ');
    const assunto = values.asunto || '[Sumilla del escrito]';
    const intro = `Yo, ${field(values.nombre, 'Nombre completo')}, identificado(a) con DNI N.° ${field(values.dni, 'DNI')}, con domicilio en ${field(values.domicilio, 'Domicilio')}, ${location}, ante usted respetuosamente me presento y digo:`;
    const sections = [
      ['I. FUNDAMENTOS DE HECHO', values.hechos || '[Describe los hechos]'],
      ['II. FUNDAMENTOS DE DERECHO', values.derecho || '[Sustento jurídico aplicable]'],
      ['III. PETITORIO', values.pedido || '[Indica lo que solicitas]']
    ];
    const date = dateText(values.fecha);

    return `<div class="document-sheet">
      <div class="document-sumilla"><strong>SUMILLA:</strong> ${formatText(assunto)}</div>
      <h1>${formatText(values.tipo || 'Escrito administrativo')}</h1>
      <div class="document-destination">${formatText(destination)}</div>
      <p class="document-intro">${intro}</p>
      ${sections.map(([title, body]) => `<section class="document-section"><h2>${escapeHtml(title)}</h2><p>${formatText(body)}</p></section>`).join('')}
      <p class="document-request"><strong>POR TANTO:</strong> Solicito que se admita y evalúe lo expuesto y se resuelva conforme a los hechos acreditados y las normas aplicables.</p>
      <p class="document-date">Chincha Alta, ${date}.</p>
      <div class="document-signature"><div class="signature-line"></div><strong>${field(values.nombre, 'Nombre completo')}</strong><span>DNI N.° ${field(values.dni, 'DNI')}</span></div>
    </div>`;
  }

  window.JurisDocumentos = { templates, render };
})();
