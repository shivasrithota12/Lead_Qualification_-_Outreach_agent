import { useMemo } from 'react'

function App() {
  const stats = useMemo(
    () => [
      { label: 'Qualified Leads', value: '24' },
      { label: 'Draft Outreach', value: '12' },
      { label: 'Reply Rate', value: '18%' },
    ],
    [],
  )

  return (
    <div style={{ minHeight: '100vh', background: '#0f172a', color: '#f8fafc', fontFamily: 'Inter, sans-serif' }}>
      <main style={{ maxWidth: 1100, margin: '0 auto', padding: '4rem 1.5rem' }}>
        <h1 style={{ fontSize: '2.5rem', fontWeight: 700, marginBottom: '1rem' }}>Lead Qualification & Outreach Agent</h1>
        <p style={{ fontSize: '1.1rem', lineHeight: 1.7, color: '#cbd5e1', maxWidth: 700 }}>
          The dashboard is running locally. The backend API and frontend shell are now available for testing.
        </p>

        <section style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1rem', marginTop: '2rem' }}>
          {stats.map((item) => (
            <div key={item.label} style={{ background: '#111827', border: '1px solid #334155', borderRadius: 16, padding: '1.25rem' }}>
              <div style={{ fontSize: '2rem', fontWeight: 700 }}>{item.value}</div>
              <div style={{ color: '#94a3b8', marginTop: '0.25rem' }}>{item.label}</div>
            </div>
          ))}
        </section>
      </main>
    </div>
  )
}

export default App
