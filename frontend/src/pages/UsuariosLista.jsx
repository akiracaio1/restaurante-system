import { useState, useEffect } from 'react'
import { usuariosAPI, chavesAPI } from '../api'
import { useAuth } from '../context/AuthContext'

const ROLE_LABEL = { master: 'Master', operacao: 'Operação' }

export default function UsuariosLista() {
  const { email: myEmail } = useAuth()
  const [items, setItems]     = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError]     = useState('')
  const [success, setSuccess] = useState('')
  const [saving, setSaving]   = useState(false)
  const [form, setForm]       = useState({ email: '', password: '', role: 'operacao' })
  const [keys, setKeys]       = useState([])
  const [keyName, setKeyName] = useState('Assistente de compras')
  const [keyScope, setKeyScope] = useState('propostas')
  const [newKey, setNewKey]   = useState(null)
  const [copied, setCopied]   = useState(false)

  async function load() {
    try {
      setLoading(true)
      const { data } = await usuariosAPI.listar()
      setItems(data)
    } catch {
      setError('Erro ao carregar usuários.')
    } finally {
      setLoading(false)
    }
  }

  async function loadKeys() {
    try {
      const { data } = await chavesAPI.listar()
      setKeys(data)
    } catch {
      setError('Erro ao carregar as chaves de acesso.')
    }
  }

  useEffect(() => { load(); loadKeys() }, [])

  async function createKey(e) {
    e.preventDefault()
    setError('')
    if (!keyName.trim()) return setError('Dê um nome para a chave.')
    try {
      const { data } = await chavesAPI.criar({ name: keyName.trim(), scope: keyScope })
      setNewKey(data)
      setCopied(false)
      await loadKeys()
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao gerar a chave.')
    }
  }

  async function revokeKey(k) {
    if (!window.confirm(`Revogar a chave "${k.name}"? Quem usa essa chave perde o acesso na hora.`)) return
    try {
      await chavesAPI.revogar(k.id)
      if (newKey?.id === k.id) setNewKey(null)
      flash(setSuccess, 'Chave revogada.')
      await loadKeys()
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao revogar a chave.')
    }
  }

  async function copyKey() {
    try {
      await navigator.clipboard.writeText(newKey.key)
      setCopied(true)
    } catch {
      setError('Não consegui copiar automaticamente. Selecione a chave e copie com Ctrl+C.')
    }
  }

  function flash(setter, msg) {
    setter(msg)
    setTimeout(() => setter(''), 4000)
  }

  const handle = (e) => setForm(prev => ({ ...prev, [e.target.name]: e.target.value }))

  async function create(e) {
    e.preventDefault()
    setError('')
    if (!form.email.trim()) return setError('Informe o e-mail.')
    if (form.password.length < 6) return setError('A senha deve ter pelo menos 6 caracteres.')
    try {
      setSaving(true)
      await usuariosAPI.criar({ email: form.email.trim(), password: form.password, role: form.role })
      setForm({ email: '', password: '', role: 'operacao' })
      flash(setSuccess, 'Usuário criado.')
      await load()
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao criar usuário.')
    } finally {
      setSaving(false)
    }
  }

  async function update(user, patch, okMsg) {
    setError('')
    try {
      await usuariosAPI.atualizar(user.id, patch)
      flash(setSuccess, okMsg)
      await load()
    } catch (err) {
      setError(err.response?.data?.detail || 'Erro ao atualizar usuário.')
    }
  }

  function changeRole(user, role) {
    if (role === user.role) return
    const label = ROLE_LABEL[role]
    if (!window.confirm(`Alterar o perfil de ${user.email} para ${label}?`)) return
    update(user, { role }, `Perfil de ${user.email} alterado para ${label}.`)
  }

  function toggleActive(user) {
    const verb = user.is_active ? 'Desativar' : 'Reativar'
    if (!window.confirm(`${verb} ${user.email}?`)) return
    update(user, { is_active: !user.is_active }, `${user.email} ${user.is_active ? 'desativado' : 'reativado'}.`)
  }

  function resetPassword(user) {
    const pwd = window.prompt(`Nova senha para ${user.email} (mínimo 6 caracteres):`)
    if (pwd == null) return
    if (pwd.length < 6) return setError('A senha deve ter pelo menos 6 caracteres.')
    update(user, { password: pwd }, `Senha de ${user.email} redefinida.`)
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">👥 Usuários</h1>
          <p className="page-subtitle">
            Master tem acesso completo. Operação consulta receitas e usa a calculadora, sem ver valores financeiros.
          </p>
        </div>
      </div>

      {error   && <div className="alert alert-error">{error}</div>}
      {success && <div className="alert alert-success">{success}</div>}

      <div className="form-card" style={{ maxWidth: '860px', marginBottom: '1.5rem' }}>
        <p className="section-title">Novo usuário</p>
        <form onSubmit={create}>
          <div className="form-grid">
            <div className="form-group">
              <label htmlFor="email">E-mail *</label>
              <input id="email" name="email" type="email" value={form.email} onChange={handle} placeholder="funcionaria@email.com" />
            </div>
            <div className="form-group">
              <label htmlFor="password">Senha inicial *</label>
              <input id="password" name="password" type="text" value={form.password} onChange={handle} placeholder="mínimo 6 caracteres" autoComplete="off" />
            </div>
            <div className="form-group">
              <label htmlFor="role">Perfil *</label>
              <select id="role" name="role" value={form.role} onChange={handle}>
                <option value="operacao">Operação (sem valores financeiros)</option>
                <option value="master">Master (acesso completo)</option>
              </select>
            </div>
          </div>
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? '⏳ Salvando…' : '+ Criar usuário'}
            </button>
          </div>
        </form>
      </div>

      <div className="form-card" style={{ maxWidth: '860px', marginBottom: '1.5rem' }}>
        <p className="section-title">🤖 Assistente de compras</p>
        <p style={{ fontSize: '.85rem', color: 'var(--muted)', margin: '0 0 .75rem' }}>
          A chave de acesso permite que o assistente (Claude) lance compras a partir de fotos de notas.
          Ela só consegue <strong>ler os ingredientes (nome, unidade e custo atual), cadastrar ingredientes novos e fornecedores, e lançar compras e vínculos de itens</strong>.
          Não vê usuários, receitas nem preços de venda, não apaga nada e pode ser revogada a qualquer momento.
          A chave <strong>só propostas</strong> não lança nada: ela envia a nota e a proposta, e você aprova em Compras.
          A chave <strong>só consulta de custos</strong> é a exceção: ela lê ingredientes com custo, fichas técnicas, preços de venda e CMV, não grava nada e só vale no conector de custos.
        </p>

        {newKey && (
          <div className="alert alert-success" style={{ wordBreak: 'break-all' }}>
            <strong>Chave gerada. Copie agora: ela não será mostrada de novo.</strong>
            <div style={{ fontFamily: 'monospace', margin: '.5rem 0' }}>{newKey.key}</div>
            <button type="button" className="btn btn-sm btn-outline" onClick={copyKey}>
              {copied ? '✓ Copiada' : 'Copiar'}
            </button>
          </div>
        )}

        <form onSubmit={createKey} style={{ display: 'flex', gap: '.6rem', flexWrap: 'wrap', alignItems: 'flex-end' }}>
          <div className="form-group" style={{ flex: 1, minWidth: '220px', margin: 0 }}>
            <label htmlFor="keyName">Nome da chave</label>
            <input id="keyName" value={keyName} onChange={e => setKeyName(e.target.value)} />
          </div>
          <div className="form-group" style={{ margin: 0 }}>
            <label htmlFor="keyScope">Permissão</label>
            <select id="keyScope" value={keyScope} onChange={e => setKeyScope(e.target.value)}>
              <option value="propostas">Só propostas (você aprova)</option>
              <option value="total">Lança direto</option>
              <option value="custos">Só consulta de custos</option>
            </select>
          </div>
          <button type="submit" className="btn btn-secondary">+ Gerar chave</button>
        </form>

        {keys.length > 0 && (
          <table className="ing-table" style={{ marginTop: '1rem' }}>
            <thead>
              <tr><th>Nome</th><th>Chave</th><th>Criada em</th><th>Último uso</th><th>Status</th><th></th></tr>
            </thead>
            <tbody>
              {keys.map(k => (
                <tr key={k.id} style={k.active ? undefined : { opacity: .55 }}>
                  <td style={{ fontWeight: 600 }}>{k.name}{k.scope === 'propostas' && <span className="badge badge-unit"> só propostas</span>}{k.scope === 'custos' && <span className="badge badge-unit"> só custos</span>}</td>
                  <td style={{ fontFamily: 'monospace' }}>{k.key_prefix}…</td>
                  <td>{k.created_at ? new Date(k.created_at + 'Z').toLocaleDateString('pt-BR') : '—'}</td>
                  <td>{k.last_used_at ? new Date(k.last_used_at + 'Z').toLocaleString('pt-BR') : 'nunca'}</td>
                  <td>{k.active ? 'Ativa' : 'Revogada'}</td>
                  <td>
                    {k.active && (
                      <button type="button" className="btn btn-sm btn-danger" onClick={() => revokeKey(k)}>Revogar</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {loading ? (
        <div className="loading">Carregando usuários…</div>
      ) : (
        <div className="card" style={{ padding: 0, overflow: 'auto' }}>
          <table className="ing-table" style={{ margin: 0 }}>
            <thead>
              <tr>
                <th>E-mail</th>
                <th>Perfil</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {items.map(u => {
                const isMe = u.email === myEmail
                return (
                  <tr key={u.id} style={u.is_active ? undefined : { opacity: .55 }}>
                    <td style={{ fontWeight: 600 }}>{u.email}{isMe ? ' (você)' : ''}</td>
                    <td>
                      <select
                        value={u.role}
                        disabled={isMe}
                        onChange={e => changeRole(u, e.target.value)}
                      >
                        <option value="master">Master</option>
                        <option value="operacao">Operação</option>
                      </select>
                    </td>
                    <td>{u.is_active ? 'Ativo' : 'Desativado'}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <button type="button" className="btn btn-sm btn-outline" onClick={() => resetPassword(u)}>
                        Redefinir senha
                      </button>{' '}
                      {!isMe && (
                        <button type="button" className="btn btn-sm btn-danger" onClick={() => toggleActive(u)}>
                          {u.is_active ? 'Desativar' : 'Reativar'}
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
