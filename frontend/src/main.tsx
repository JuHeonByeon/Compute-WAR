import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './CityApp'
import './shell.css'
import './city.css'

const root = document.getElementById('root')
if (!root) throw new Error('Missing root')
createRoot(root).render(<StrictMode><App /></StrictMode>)
