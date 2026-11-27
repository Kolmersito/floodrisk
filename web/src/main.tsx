import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles.css';
import './mobile.css';
import './sidebar.css';
import './history-detail.css';
import './readability.css';
createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
