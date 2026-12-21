import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import { createQueryClient } from './api/queries'
import { App } from './App'
import { UpdatePrompt } from './components/UpdatePrompt'
import './i18n'
import './index.css'

const root = document.getElementById('root')
if (!root) throw new Error('missing #root')

// By default React writes caught errors to the browser's console. They could hold patient data.
const quiet = import.meta.env.PROD ? { onCaughtError: () => undefined } : {}

createRoot(root, quiet).render(
  <StrictMode>
    <QueryClientProvider client={createQueryClient()}>
      <BrowserRouter>
        <App />
        <UpdatePrompt />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
