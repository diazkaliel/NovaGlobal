import JsBarcode from 'jsbarcode'

export function getChecklistTemplate(deviceType) {
  const isMugOrBottle = ['tazon', 'tazón', 'botella', 'taza', 'mug', 'termo'].includes(
    String(deviceType || '').toLowerCase()
  )

  if (isMugOrBottle) {
    return {
      sin_burbujas: {
        label: 'Sin burbujas ni pliegues',
        desc: 'Sublimación uniforme sin burbujas de aire ni pliegues.',
      },
      centrado_correcto: {
        label: 'Centrado del diseño',
        desc: 'Diseño alineado según las especificaciones aprobadas.',
      },
      brillo_esmalte: {
        label: 'Brillo y esmalte',
        desc: 'Superficie brillante, colores nítidos y sin opacidades.',
      },
      empaque_protector: {
        label: 'Empaque de protección',
        desc: 'Empacado en caja individual con protección contra golpes.',
      },
    }
  }

  return {
    hilos_cortados: {
      label: 'Limpieza de hilos',
      desc: 'Hilos sobrantes y costuras auxiliares removidos por completo.',
    },
    sin_manchas: {
      label: 'Inspección de superficie',
      desc: 'Prenda limpia, libre de manchas de tinta o marcas de plancha.',
    },
    curado_temperatura: {
      label: 'Curado y fijación',
      desc: 'Fijación térmica completa sin desprendimientos al tacto.',
    },
    empaque_correcto: {
      label: 'Empaque y rotulado',
      desc: 'Doblado y empaquetado en bolsa protectora con etiqueta legible.',
    },
  }
}

export function printRepairSticker(repair, client, isBravo = true) {
  if (!repair) return

  const clientName = client?.name || repair.client?.name || 'Cliente'
  const brand = repair.brand || ''
  const model = repair.model || ''
  const orderNumber = repair.order_number || ''
  const title = isBravo ? 'BRAVO' : 'GlobalCel'

  const iframe = document.createElement('iframe')
  iframe.style.position = 'fixed'
  iframe.style.right = '0'
  iframe.style.bottom = '0'
  iframe.style.width = '0'
  iframe.style.height = '0'
  iframe.style.border = '0'
  document.body.appendChild(iframe)

  const doc = iframe.contentDocument || iframe.contentWindow.document
  doc.open()
  doc.write(`
    <html>
      <head>
        <title>Imprimir Sticker</title>
        <style>
          @page { size: auto; margin: 0; }
          * { box-sizing: border-box; }
          body {
            margin: 0;
            padding: 3mm 4mm;
            font-family: 'Inter', system-ui, sans-serif;
            background: white;
            color: black;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: space-between;
            text-align: center;
            width: 62mm;
            height: 29mm;
            overflow: hidden;
          }
          .header-title {
            font-size: 7.5px;
            font-weight: 900;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: #000000;
            margin-bottom: 1px;
          }
          .order-id {
            font-size: 14px;
            font-weight: 900;
            letter-spacing: -0.01em;
            line-height: 1.1;
            margin-bottom: 1px;
          }
          .meta-text {
            font-size: 9px;
            font-weight: 700;
            line-height: 1.1;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            width: 100%;
          }
          .device-text {
            font-size: 8px;
            font-weight: 500;
            color: #374151;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            width: 100%;
            margin-bottom: 2px;
          }
          .barcode-box {
            display: flex;
            justify-content: center;
            align-items: center;
            width: 100%;
            height: 25px;
          }
          #barcode { max-width: 100%; height: 25px; }
        </style>
      </head>
      <body>
        <div class="header-title">${title}</div>
        <div class="order-id">${orderNumber}</div>
        <div class="meta-text">${clientName}</div>
        <div class="device-text">${brand} ${model}</div>
        <div class="barcode-box"><svg id="barcode"></svg></div>
      </body>
    </html>
  `)
  doc.close()

  const svgEl = doc.getElementById('barcode')
  if (svgEl) {
    try {
      JsBarcode(svgEl, orderNumber, {
        format: 'CODE128',
        width: 1.3,
        height: 25,
        displayValue: false,
        margin: 0,
      })
    } catch (e) {
      console.error('Error generando el código de barras en el sticker:', e)
    }
  }

  setTimeout(() => {
    try {
      iframe.contentWindow.focus()
      iframe.contentWindow.print()
    } catch (e) {
      console.error('Error disparando la impresión:', e)
    } finally {
      setTimeout(() => {
        if (iframe && iframe.parentNode) {
          document.body.removeChild(iframe)
        }
      }, 1500)
    }
  }, 350)
}
