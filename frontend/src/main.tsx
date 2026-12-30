import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/figtree'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './prefs' // puts the theme on the page before anything is drawn
import './styles/base.css'
import './styles/ui.css'
import './styles/shell.css'
import './styles/board.css'
import './styles/panels.css'
import App from './App'
import { AppProvider } from './state'
import { Gate } from './ui/Gate'
import { fitScreen } from './ui/screen'

fitScreen() // before anything is drawn: the app is as tall as what's really showing

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Gate>
      <AppProvider>
        <App />
      </AppProvider>
    </Gate>
  </StrictMode>,
)
