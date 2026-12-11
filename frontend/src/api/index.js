import axios from 'axios'

const api = axios.create({ baseURL: 'https://restaurante-system-api.onrender.com/api' })

api.interceptors.request.use(config => {
  const token = localStorage.getItem('token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  response => response,
  error => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      window.location.href = '/login'
    }
    return Promise.reject(error)
  }
)

export const authAPI = {
  login: (data) => api.post('/auth/login', data),
  me:    ()     => api.get('/auth/me'),
}

export const notasAPI = {
  listar:  (status)     => api.get('/notas', { params: { status } }),
  arquivo: (id)         => api.get(`/notas/${id}/arquivo`, { responseType: 'blob' }),
  previa:  (data)       => api.post('/notas/previa', data),
  aprovar: (id, data)   => api.post(`/notas/${id}/aprovar`, data),
  recusar: (id, reason) => api.post(`/notas/${id}/recusar`, { reason }),
  reabrir: (id)         => api.post(`/notas/${id}/reabrir`),
}

export const chavesAPI = {
  listar:  ()     => api.get('/chaves/'),
  criar:   (data) => api.post('/chaves/', data),
  revogar: (id)   => api.delete(`/chaves/${id}`),
}

export const usuariosAPI = {
  listar:    ()         => api.get('/usuarios/'),
  criar:     (data)     => api.post('/usuarios/', data),
  atualizar: (id, data) => api.put(`/usuarios/${id}`, data),
}

export const ingredientesAPI = {
  listar:    ()         => api.get('/ingredientes/'),
  buscar:    (id)       => api.get(`/ingredientes/${id}`),
  criar:     (data)     => api.post('/ingredientes/', data),
  atualizar: (id, data) => api.put(`/ingredientes/${id}`, data),
  excluir:   (id)       => api.delete(`/ingredientes/${id}`),
  receitas:  (id)       => api.get(`/ingredientes/${id}/receitas`),
}

export const receitasAPI = {
  listar:             ()              => api.get('/receitas/'),
  buscar:             (id)            => api.get(`/receitas/${id}`),
  criar:              (data)          => api.post('/receitas/', data),
  atualizar:          (id, data)      => api.put(`/receitas/${id}`, data),
  excluir:            (id)            => api.delete(`/receitas/${id}`),
  adicionarSubReceita:(id, data)      => api.post(`/receitas/${id}/sub-receitas`, data),
  removerSubReceita:  (id, entryId)   => api.delete(`/receitas/${id}/sub-receitas/${entryId}`),
  definirPrecoCanal:  (id, channelId, data) => api.put(`/receitas/${id}/canais/${channelId}`, data),
  removerPrecoCanal:  (id, channelId)       => api.delete(`/receitas/${id}/canais/${channelId}`),
  atualizarUnidadeEstoque: (id, stockUnit)  => api.put(`/receitas/${id}/unidade-estoque`, { stock_unit: stockUnit }),
  atualizarEstoqueMinimo:  (id, minStock)   => api.put(`/receitas/${id}/estoque-minimo`, { min_stock: minStock }),
  calcularProporcao:  (id, baseQuantity)    => api.post(`/receitas/${id}/calcular-proporcao`, { base_quantity: baseQuantity }),
}

export const canaisAPI = {
  listar:    ()         => api.get('/canais/'),
  criar:     (data)     => api.post('/canais/', data),
  atualizar: (id, data) => api.put(`/canais/${id}`, data),
  excluir:   (id)       => api.delete(`/canais/${id}`),
}

export const categoriasAPI = {
  listar:    ()         => api.get('/categorias/'),
  criar:     (data)     => api.post('/categorias/', data),
  atualizar: (id, data) => api.put(`/categorias/${id}`, data),
  excluir:   (id)       => api.delete(`/categorias/${id}`),
}

export const fornecedoresAPI = {
  listar:    ()         => api.get('/fornecedores/'),
  buscar:    (id)       => api.get(`/fornecedores/${id}`),
  criar:     (data)     => api.post('/fornecedores/', data),
  atualizar: (id, data) => api.put(`/fornecedores/${id}`, data),
  excluir:   (id)       => api.delete(`/fornecedores/${id}`),
  compras:   (id)       => api.get(`/fornecedores/${id}/compras`),
}

export const comprasAPI = {
  listar:    ()              => api.get('/compras/'),
  buscar:    (id)            => api.get(`/compras/${id}`),
  criar:     (data)          => api.post('/compras/', data),
  excluir:   (id)            => api.delete(`/compras/${id}`),
  historico: (ingredientId)  => api.get(`/compras/historico/${ingredientId}`),
}

export const estoqueAPI = {
  listar:        ()                   => api.get('/estoque/'),
  valor:         ()                   => api.get('/estoque/valor'),
  ajustar:       (ingredientId, data) => api.put(`/estoque/${ingredientId}`, data),
  movimentacoes: (ingredientId)       => api.get(`/estoque/movimentacoes/${ingredientId}`),
  inventario:            (data)            => api.post('/estoque/inventario', data),
  listarReceitas:        ()                => api.get('/estoque/receitas/'),
  ajustarReceita:        (recipeId, data)  => api.put(`/estoque/receitas/${recipeId}`, data),
  movimentacoesReceita:  (recipeId)        => api.get(`/estoque/receitas/movimentacoes/${recipeId}`),
}
