import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import { estoqueAPI } from '../api'
import { fmtQty, fmtDate, fmtUnitCost } from '../utils/format'

export const fmtBRL = (v) => Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })

function Total({ label, value, strong }) {
  return (
    <div className="card" style={{ flex: '1 1 200px', margin: 0, padding: '1rem 1.25rem' }}>
      <div style={{ color: 'var(--muted)', fontSize: '.85rem' }}>{label}</div>
      <div style={{ fontSize: strong ? '1.8rem' : '1.3rem', fontWeight: 800 }}>{fmtBRL(value)}</div>
    </div>
  )
}

export default function EstoqueValor() {
  const [data, setData]     = useState(null)
  const [error, setError]   = useState('')
  const [search, setSearch] = useState('')

  useEffect(() => {
    estoqueAPI.valor().then(r => setData(r.data)).catch(() => setError('Erro ao calcular o valor do estoque.'))
  }, [])

  const items = (data?.items || []).filter(i => !search || i.name.toLowerCase().includes(search.toLowerCase()))
  const estimated = (data?.items || []).filter(i => i.estimated_quantity > 0).length

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">💰 Valor do estoque</h1>
          <p className="page-subtitle">
            {data?.last_count_date ? `Última contagem em ${fmtDate(data.last_count_date)}` : 'Nenhuma contagem registrada ainda'}
            {' · '}o que sobrou é avaliado pelo preço das compras mais novas
          </p>
        </div>
        <Link to="/estoque" className="btn btn-ghost">← Voltar ao Estoque</Link>
      </div>

      {error && <div className="alert alert-error">{error}</div>}
      {!data && !error && <div className="loading">Calculando…</div>}

      {data && (
        <>
          {data.never_counted > 0 && (
            <div className="alert alert-error">
              ⚠️ <strong>{data.never_counted}</strong> de {data.items.length} item(ns) ainda não foram contados. Neles o
              sistema soma as compras sem descontar o consumo, então o valor está <strong>acima do real</strong>.{' '}
              <Link to="/estoque/inventario">Fazer a contagem</Link>
            </div>
          )}

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '.75rem', marginBottom: '1rem' }}>
            <Total label="Estoque total" value={data.total} strong />
            <Total label="Ingredientes (compras)" value={data.ingredients_total} />
            <Total label="Produção própria (ficha técnica)" value={data.recipes_total} />
          </div>

          <div className="toolbar">
            <div className="search-wrapper">
              <span className="search-icon">🔍</span>
              <input className="search-input" type="search" placeholder="Buscar item..." value={search}
                onChange={e => setSearch(e.target.value)} />
            </div>
          </div>

          {items.length === 0 ? (
            <div className="card"><div className="empty-state"><p className="empty-text">Nada em estoque para mostrar</p></div></div>
          ) : (
            <div className="card" style={{ padding: 0, overflow: 'auto' }}>
              <table className="ing-table" style={{ margin: 0 }}>
                <thead>
                  <tr>
                    <th>Item</th><th>Valor</th><th>Quantidade</th><th>Custo médio</th><th>Compra mais antiga</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map(i => (
                    <tr key={`${i.type}-${i.id}`}>
                      <td style={{ fontWeight: 600 }}>{i.type === 'receita' ? '🍳' : '🥬'} {i.name}</td>
                      <td style={{ fontWeight: 700 }}>{fmtBRL(i.value)}{i.estimated_quantity > 0 && ' *'}</td>
                      <td>{fmtQty(i.quantity)} {i.unit}</td>
                      <td style={{ color: 'var(--muted)' }}>{fmtUnitCost(i.unit_value, i.unit, { suffix: true })}</td>
                      <td style={{ color: 'var(--muted)' }}>{i.oldest_date ? fmtDate(i.oldest_date) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {estimated > 0 && (
            <p style={{ color: 'var(--muted)', fontSize: '.85rem', marginTop: '.5rem' }}>
              * {estimated} item(ns) têm quantidade maior que as compras registradas; a sobra foi estimada pelo preço
              mais antigo ou pelo custo do cadastro.
            </p>
          )}
        </>
      )}
    </div>
  )
}
