import { useEffect } from 'react'
import { fmtQty, fmtMoney as fmt, fmtDate, fmtUnitCost } from '../utils/format'

function variation(item) {
  const prev = item.previous_unit_cost
  if (!prev || prev <= 0) return null
  const pct = (item.unit_cost / prev - 1) * 100
  if (Math.abs(pct) < 0.5) return { text: '=', color: 'var(--muted)' }
  return pct > 0
    ? { text: `▲ ${pct.toFixed(0)}%`, color: '#c0392b' }
    : { text: `▼ ${Math.abs(pct).toFixed(0)}%`, color: '#27ae60' }
}

// Detalhe de uma compra (itens, custo por unidade, variação, totais).
// `compra` pode ser null enquanto carrega; `destaqueId` realça o item de um ingrediente.
export default function CompraDetalheModal({ compra, loading = false, error = '', destaqueId = null, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,.45)', overflow: 'auto',
        display: 'flex', alignItems: 'flex-start', justifyContent: 'center', zIndex: 1000,
      }}
    >
      <div className="form-card" style={{ maxWidth: '760px', width: '100%', margin: '2rem 1rem' }} onClick={e => e.stopPropagation()}>
        {loading && <div className="loading">Carregando compra…</div>}
        {error && <div className="alert alert-error">{error}</div>}

        {compra && (
          <>
            <h2 style={{ marginBottom: '.25rem', fontSize: '1.15rem' }}>🧾 Compra de {fmtDate(compra.date)}</h2>
            <p style={{ margin: '0 0 1rem', fontSize: '.88rem', color: 'var(--muted)' }}>
              {[compra.supplier, compra.document && `Nota ${compra.document}`, compra.location].filter(Boolean).join(' · ') || 'Sem fornecedor informado'}
            </p>

            <div className="card" style={{ padding: 0, overflow: 'auto', marginBottom: '1rem' }}>
              <table className="ing-table" style={{ margin: 0 }}>
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>Quantidade</th>
                    <th>Valor</th>
                    <th>Custo por unidade</th>
                    <th>Variação</th>
                  </tr>
                </thead>
                <tbody>
                  {compra.items.map(it => {
                    const v = variation(it)
                    return (
                      <tr key={it.id} style={it.ingredient_id === destaqueId ? { background: 'var(--surface, #fff7ed)' } : undefined}>
                        <td style={{ fontWeight: 600 }}>
                          {it.ingredient_name}
                          {it.notes && (
                            <div style={{ fontWeight: 400, fontSize: '.74rem', color: 'var(--muted)' }}>{it.notes}</div>
                          )}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>{fmtQty(it.quantity)} {it.unit}</td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {fmt(it.total_price)}
                          {it.allocated_extra > 0 && (
                            <div style={{ fontSize: '.72rem', color: 'var(--muted)' }}>+ {fmt(it.allocated_extra)} rateio</div>
                          )}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          {fmtUnitCost(it.unit_cost, it.unit, { suffix: true })}
                          {it.previous_unit_cost > 0 && (
                            <div style={{ fontSize: '.72rem', color: 'var(--muted)' }}>
                              antes {fmtUnitCost(it.previous_unit_cost, it.unit, { suffix: true })}
                            </div>
                          )}
                        </td>
                        <td style={{ fontWeight: 700, whiteSpace: 'nowrap', color: v?.color }}>{v ? v.text : '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '.3rem', alignItems: 'flex-end', marginBottom: '1rem' }}>
              <span style={{ color: 'var(--muted)' }}>Subtotal: <strong style={{ color: 'inherit' }}>{fmt(compra.subtotal)}</strong></span>
              {compra.freight > 0 && <span style={{ color: 'var(--muted)' }}>Frete: <strong style={{ color: 'inherit' }}>{fmt(compra.freight)}</strong></span>}
              {compra.tax > 0 && <span style={{ color: 'var(--muted)' }}>Impostos: <strong style={{ color: 'inherit' }}>{fmt(compra.tax)}</strong></span>}
              <span style={{ fontSize: '1.1rem' }}>Total: <strong style={{ color: 'var(--orange)' }}>{fmt(compra.total)}</strong></span>
            </div>

            {compra.notes && (
              <p style={{ margin: '0 0 1rem', fontSize: '.84rem', color: 'var(--muted)' }}>
                <strong>Obs.:</strong> {compra.notes}
              </p>
            )}
          </>
        )}

        <div className="form-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Fechar</button>
        </div>
      </div>
    </div>
  )
}
