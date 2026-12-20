import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { App, Report } from './App'
import './style.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode><BrowserRouter><Routes>
    <Route path="/" element={<App />} />
    <Route path="/report/:roomName" element={<Report />} />
    <Route path="*" element={<App />} />
  </Routes></BrowserRouter></StrictMode>,
)
