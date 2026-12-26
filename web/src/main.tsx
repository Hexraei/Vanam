import '@fontsource/inter/latin-400.css'
import '@fontsource/inter/latin-500.css'
import '@fontsource/geist/latin-500.css'
import './styles/tokens.css'
import './styles/base.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
import { App } from './App'
import { createQueryClient } from './queryClient'

const queryClient = createQueryClient()

function render() {
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </StrictMode>,
  )
}

async function start() {
  // Hosted demo only: the flag is a build-time constant, so the real build drops this branch and the mock API.
  if (import.meta.env.VITE_DEMO === '1') (await import('./hostdemo/mockApi')).installMockApi()
  render()
}

void start()
