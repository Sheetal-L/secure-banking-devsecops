
import { useState } from 'react'
import axios from 'axios'

const API = 'http://127.0.0.1:5000/api'

export default function App() {
  const [mode, setMode] = useState('login')
  const [token, setToken] = useState(sessionStorage.getItem('access_token'))
  const [user, setUser] = useState(null)
  const [form, setForm] = useState({
    full_name: '', email: '', password: '', confirm_password: ''
  })
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)
  const [balance, setBalance] = useState('0.00')
  const [transactions, setTransactions] = useState([])
  const [action, setAction] = useState('deposit')
  const [amount, setAmount] = useState('')
  const [recipient, setRecipient] = useState('')

  const update = e =>
    setForm({ ...form, [e.target.name]: e.target.value })

  async function loadDashboard(accessToken) {
    const authHeaders = {
      Authorization: `Bearer ${accessToken}`
    }

    try {
      const [me, account, history] = await Promise.all([
        axios.get(`${API}/users/me`, { headers: authHeaders }),
        axios.get(`${API}/accounts/me`, { headers: authHeaders }),
        axios.get(`${API}/transactions`, { headers: authHeaders })
      ])

      setUser(me.data)
      setBalance(account.data.balance ?? '0.00')
      setTransactions(history.data.items || [])
      setMessage('')
    } catch (error) {
      console.error('Dashboard error:', error)
      setMessage(
        error.response?.data?.message ||
        error.response?.data?.error ||
        error.message
      )
    }
  }

  async function submit(e) {
    e.preventDefault()
    setLoading(true)
    setMessage('')

    try {
      if (mode === 'login') {
        const response = await axios.post(`${API}/auth/login`, form)
        const accessToken = response.data.access_token

        sessionStorage.setItem('access_token', accessToken)
        setToken(accessToken)
        await loadDashboard(accessToken)
      } else {
        await axios.post(`${API}/auth/register`, form)
        setMessage('Registration successful! Please log in.')
        setMode('login')
        setForm({
          full_name: '', email: '', password: '', confirm_password: ''
        })
      }
    } catch (error) {
      setMessage(
        error.response?.data?.message ||
        error.response?.data?.error ||
        error.message
      )
    } finally {
      setLoading(false)
    }
  }

  async function performTransaction(e) {
    e.preventDefault()
    setMessage('')

    try {
      const endpoints = {
        deposit: '/transactions/deposit',
        withdraw: '/transactions/withdraw',
        transfer: '/transactions/transfer'
      }

      const payload = { amount: Number(amount) }

      if (action === 'transfer') {
        payload.to_account = recipient
      }

      await axios.post(API + endpoints[action], payload, {
        headers: {
          Authorization: `Bearer ${token}`
        }
      })

      setMessage('Transaction successful!')
      setAmount('')
      setRecipient('')
      await loadDashboard(token)
    } catch (error) {
      setMessage(
        error.response?.data?.message ||
        error.response?.data?.error ||
        error.message
      )
    }
  }

  function logout() {
    sessionStorage.removeItem('access_token')
    setToken(null)
    setUser(null)
    setBalance('0.00')
    setTransactions([])
    setMessage('')
  }

  if (token) {
    return (
      <div className="min-h-screen bg-slate-100 p-6">
        <div className="mx-auto max-w-5xl">
          <header className="mb-8 flex items-center justify-between">
            <div>
              <h1 className="text-3xl font-bold text-slate-900">SecureBank</h1>
              <p className="text-slate-500">Banking Simulation Dashboard</p>
            </div>
            <button onClick={logout}
              className="rounded-lg bg-red-600 px-5 py-2 text-white">
              Logout
            </button>
          </header>

          <div className="mb-6 rounded-2xl bg-blue-800 p-8 text-white">
            <p className="text-blue-200">Available balance</p>
            <h2 className="mt-2 text-4xl font-bold">₹ {balance}</h2>
            <p className="mt-4">Welcome, {user?.full_name || 'User'}!</p>
            <p className="mt-2 text-sm text-blue-200">
              Account: {user?.account?.account_number || 'SecureBank'}
            </p>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <section className="rounded-xl bg-white p-6 shadow">
              <h2 className="mb-4 text-xl font-bold">Make a transaction</h2>

              <div className="mb-4 grid grid-cols-3 gap-2">
                {['deposit', 'withdraw', 'transfer'].map(item => (
                  <button key={item}
                    onClick={() => setAction(item)}
                    className={`rounded-lg p-2 capitalize ${
                      action === item
                        ? 'bg-blue-700 text-white'
                        : 'bg-slate-100'
                    }`}>
                    {item}
                  </button>
                ))}
              </div>

              <form onSubmit={performTransaction} className="space-y-3">
                <input type="number" min="0.01" step="0.01" required
                  value={amount}
                  onChange={e => setAmount(e.target.value)}
                  placeholder="Amount (₹)"
                  className="w-full rounded-lg border p-3" />

                {action === 'transfer' && (
                  <input required value={recipient}
                    onChange={e => setRecipient(e.target.value)}
                    placeholder="Recipient account number"
                    className="w-full rounded-lg border p-3" />
                )}

                <button
                  className="w-full rounded-lg bg-blue-700 p-3 font-semibold text-white">
                  Confirm {action}
                </button>
              </form>
            </section>

            <section className="rounded-xl bg-white p-6 shadow">
              <h2 className="mb-4 text-xl font-bold">Transaction history</h2>

              {transactions.length === 0 ? (
                <p className="text-slate-500">No transactions yet.</p>
              ) : (
                <div className="space-y-3">
                  {transactions.map((item, index) => (
                    <div key={item.id || index} className="border-b pb-3">
                      <p className="font-semibold">
                        {item.type || 'Transaction'}
                      </p>
                      <p className="text-sm text-slate-500">
                        ₹ {item.amount} · {item.status || 'Completed'}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {message && (
            <p className="mt-5 text-center text-blue-700">{message}</p>
          )}

          <p className="mt-8 text-center text-xs text-slate-400">
            Academic project · Simulated transactions only
          </p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 p-6">
      <div className="w-full max-w-md rounded-2xl bg-white p-8 shadow-2xl">
        <h1 className="text-center text-3xl font-bold text-slate-900">
          SecureBank
        </h1>
        <p className="mb-8 mt-2 text-center text-slate-500">
          Secure Banking Simulation Platform
        </p>

        <div className="mb-6 grid grid-cols-2 rounded-lg bg-slate-100 p-1">
          {['login', 'register'].map(item => (
            <button key={item} type="button"
              onClick={() => {
                setMode(item)
                setMessage('')
              }}
              className={`rounded-md p-2 capitalize ${
                mode === item
                  ? 'bg-white shadow font-semibold'
                  : ''
              }`}>
              {item}
            </button>
          ))}
        </div>

        <h2 className="mb-5 text-xl font-semibold">
          {mode === 'login' ? 'Welcome back' : 'Create your account'}
        </h2>

        <form onSubmit={submit} className="space-y-4">
          {mode === 'register' && (
            <input name="full_name" required
              value={form.full_name} onChange={update}
              placeholder="Full name"
              className="w-full rounded-lg border p-3" />
          )}

          <input name="email" type="email" required
            value={form.email} onChange={update}
            placeholder="Email address"
            className="w-full rounded-lg border p-3" />

          <input name="password" type="password" required
            value={form.password} onChange={update}
            placeholder="Password"
            className="w-full rounded-lg border p-3" />

          {mode === 'register' && (
            <input name="confirm_password" type="password" required
              value={form.confirm_password} onChange={update}
              placeholder="Confirm password"
              className="w-full rounded-lg border p-3" />
          )}

          <button disabled={loading}
            className="w-full rounded-lg bg-blue-700 p-3 font-semibold text-white disabled:opacity-50">
            {loading
              ? 'Please wait...'
              : mode === 'login'
                ? 'Sign In'
                : 'Create Account'}
          </button>
        </form>

        {message && (
          <p className="mt-4 text-center text-sm text-blue-700">
            {message}
          </p>
        )}

        <p className="mt-6 text-center text-xs text-slate-400">
          Academic project · Simulated transactions only
        </p>
      </div>
    </div>
  )
}
